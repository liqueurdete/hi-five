import logging
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

logger = logging.getLogger("hifive")

from .auth import (COOKIE, create_session, destroy_session, hash_secret,
                   register_login_attempt, serializer, verify_secret)
from .db import Event, Feedback, GameQuestion, Photo, SessionLocal, User, get_db, init_db, load_states
from .guards import require_admin, require_child, require_organiser, require_parent
from .i18n import LANG_COOKIE, lang_for, translator
from .routes import admin as admin_routes
from .routes import child as child_routes
from .routes import events as events_routes
from .routes import organiser as organiser_routes
from .routes import parent as parent_routes
from .web import current_user, render

app = FastAPI(title="Hi-Five Malaysia")
app.include_router(child_routes.router)
app.include_router(events_routes.router)
app.include_router(organiser_routes.router)
app.include_router(parent_routes.router)
app.include_router(admin_routes.router)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
init_db()
if os.environ.get("SEED_ON_START", "1") == "1":
    with SessionLocal() as _db:
        if _db.scalar(select(func.count(User.id))) == 0:
            from .seed import run as seed_run
            seed_run()
            try:
                from .seed import roll_demo_events, sync_real_events
                sync_real_events(_db)
                roll_demo_events(_db)
            except Exception as ex:
                _db.rollback()
                logger.exception("sync_real_events failed: %s", ex)
        else:
            # Existing DB (users present): sync only the game questions —
            # update matched rows, insert missing, delete stale. No other table is touched.
            from .seed import add_game_questions, roll_demo_events, sync_demo_photos, sync_real_events
            add_game_questions(_db)
            sync_demo_photos(_db)
            try:
                sync_real_events(_db)
                roll_demo_events(_db)
            except Exception as ex:
                _db.rollback()
                logger.exception("sync_real_events failed: %s", ex)

CONSENT_VERSION = "v1.0-2026-12"

_last_roll_check = time.monotonic()
_roll_lock = threading.Lock()

@app.middleware("http")
async def roll_demo_events_hourly(request, call_next):
    global _last_roll_check
    if not request.url.path.startswith("/static/"):
        now_mono = time.monotonic()
        if now_mono - _last_roll_check >= 3600:
            if _roll_lock.acquire(blocking=False):
                try:
                    if time.monotonic() - _last_roll_check >= 3600:
                        _last_roll_check = time.monotonic()
                        with SessionLocal() as db:
                            from .seed import roll_demo_events
                            roll_demo_events(db)
                except Exception as ex:
                    logger.exception("roll_demo_events failed: %s", ex)
                finally:
                    _roll_lock.release()
    return await call_next(request)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/lang/{code}")
def set_lang(code: str):
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie(LANG_COOKIE, "ms" if code == "ms" else "en", max_age=365 * 86400,
                    samesite="lax")
    return resp


@app.get("/")
def home(request: Request, db: Session = Depends(get_db)):
    from .routes.events import first_photos
    from .i18n import lang_for
    now = datetime.now(timezone.utc)
    upcoming = db.scalars(
        select(Event).where(Event.status == "published", Event.end_at >= now)
        .order_by(Event.start_at).limit(3)).all()
    first_photo = first_photos(db, [e.id for e in upcoming])
    meta_count = db.scalar(
        select(func.count(Event.id)).where(Event.status == "published", Event.end_at >= now))
    meta_states = db.scalars(
        select(Event.state).where(Event.status == "published", Event.end_at >= now)
        .distinct()).all() if meta_count else []
    return render(request, "home.html", {
        "upcoming": upcoming, "first_photo": first_photo,
        "meta_count": meta_count or 0, "meta_states": len(meta_states)})


@app.get("/privacy")
def privacy(request: Request):
    return render(request, "privacy.html", {})


@app.get("/terms")
def terms(request: Request):
    return render(request, "terms.html", {})


# --- Feedback (any logged-in role) ---

@app.get("/feedback")
def feedback_page(request: Request, user: User = Depends(current_user)):
    if not user:
        return RedirectResponse("/login", status_code=303)
    return render(request, "feedback.html", {"error": None})


@app.post("/feedback")
def feedback_submit(request: Request, user: User = Depends(current_user),
                    db: Session = Depends(get_db), text: str = Form(...)):
    text = text.strip()
    if not user:
        return RedirectResponse("/login", status_code=303)
    if not text or len(text) > 2000:
        return render(request, "feedback.html", {"error": "error_feedback"}, 400)
    db.add(Feedback(user_id=user.id, role=user.role, text=text[:2000]))
    db.commit()
    return render(request, "feedback.html", {"error": None, "sent": True})


# --- Friendly 404 / 500 ---

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    if exc.status_code in (303, 307) or "Location" in (exc.headers or {}):
        return RedirectResponse(exc.headers["Location"], status_code=exc.status_code)
    if request.url.path.startswith("/photo/") or request.url.path.startswith("/static/"):
        from fastapi.responses import PlainTextResponse
        return PlainTextResponse("Not Found", status_code=exc.status_code)
    return render(request, "error.html",
                  {"code": exc.status_code,
                   "message": exc.detail if isinstance(exc.detail, str) else None},
                  exc.status_code)


@app.exception_handler(Exception)
async def server_error_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return render(request, "error.html", {"code": 500, "message": None}, 500)


# --- Per-IP failed-login rate limit (in memory, no new dependencies) ---

LOGIN_LIMIT_MAX = 10
LOGIN_LIMIT_WINDOW = timedelta(minutes=5)
_failed_logins: dict[str, list[datetime]] = {}


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def login_rate_limited(request: Request) -> bool:
    """True once an IP has too many failed login attempts in the window."""
    ip = _client_ip(request)
    now = datetime.now(timezone.utc)
    recent = [t for t in _failed_logins.get(ip, [])
              if now - t < LOGIN_LIMIT_WINDOW]
    return len(recent) >= LOGIN_LIMIT_MAX


def record_failed_login(request: Request):
    ip = _client_ip(request)
    now = datetime.now(timezone.utc)
    recent = [t for t in _failed_logins.get(ip, [])
              if now - t < LOGIN_LIMIT_WINDOW]
    recent.append(now)
    _failed_logins[ip] = recent


def login_check(db: Session, user: User | None, email_or_nick: str, password: str,
                expect_roles: tuple) -> User:
    if not user or user.role not in expect_roles:
        raise LoginError("error_bad_credentials")
    try:
        register_login_attempt(user, password, db)
    except HTTPException as e:
        raise LoginError("error_locked" if e.detail == "locked" else "error_bad_credentials")
    return user


class LoginError(HTTPException):
    def __init__(self, key: str):
        super().__init__(status_code=403, detail=key)


@app.get("/login")
def login_page(request: Request):
    return render(request, "login.html", {})


@app.post("/login")
def login(request: Request, db: Session = Depends(get_db), email: str = Form(...),
          password: str = Form(...)):
    if login_rate_limited(request):
        return render(request, "login.html", {"error": "error_locked"}, 403)
    user = db.scalar(select(User).where(func.lower(User.email) == email.lower().strip()))
    try:
        user = login_check(db, user, email, password, ("parent", "organiser"))
        if user.role == "organiser" and not user.approved:
            raise LoginError("error_pending_approval")
    except LoginError as e:
        record_failed_login(request)
        return render(request, "login.html", {"error": e.detail}, 403)
    resp = RedirectResponse(f"/{user.role}", status_code=303)
    create_session(resp, user.id)
    return resp


@app.get("/login/child")
def child_login_page(request: Request):
    return render(request, "login_child.html", {})


@app.post("/login/child")
def child_login(request: Request, db: Session = Depends(get_db), nickname: str = Form(...),
                pin: str = Form(...)):
    if login_rate_limited(request):
        return render(request, "login_child.html", {"error": "error_locked"}, 403)
    user = db.scalar(select(User).where(User.nickname == nickname.strip()))
    try:
        user = login_check(db, user, nickname, pin, ("child",))
    except LoginError as e:
        record_failed_login(request)
        return render(request, "login_child.html", {"error": e.detail}, 403)
    resp = RedirectResponse("/child", status_code=303)
    create_session(resp, user.id)
    return resp


@app.get("/login/admin")
def admin_login_page(request: Request):
    return render(request, "login_admin.html", {})


@app.post("/login/admin")
def admin_login(request: Request, db: Session = Depends(get_db), email: str = Form(...),
                password: str = Form(...)):
    if login_rate_limited(request):
        return render(request, "login_admin.html", {"error": "error_locked"}, 403)
    user = db.scalar(select(User).where(func.lower(User.email) == email.lower().strip()))
    try:
        user = login_check(db, user, email, password, ("admin",))
    except LoginError as e:
        record_failed_login(request)
        return render(request, "login_admin.html", {"error": e.detail}, 403)
    resp = RedirectResponse("/admin", status_code=303)
    create_session(resp, user.id)
    return resp


@app.post("/logout")
def logout():
    resp = RedirectResponse("/", status_code=303)
    destroy_session(resp)
    return resp


def validate_signup(db: Session, email: str, password: str, display_name: str,
                    state: str) -> str | None:
    if len(password) < 8:
        return "error_password_short"
    if not 1 <= len(display_name.strip()) <= 100:
        return "error_display_name"
    if len(email.strip()) > 255 or "@" not in email:
        return "error_email_bad"
    if state not in load_states():
        return "error_state"
    return None


def signup_user(db: Session, role: str, email: str, password: str, display_name: str,
                state: str) -> User:
    email = email.lower().strip()
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(status_code=403, detail="error_email_taken")
    return User(role=role, email=email, password_hash=hash_secret(password),
                display_name=display_name.strip(), state=state, approved=role != "organiser",
                consent_version=CONSENT_VERSION, consent_at=datetime.now(timezone.utc))


@app.get("/signup/parent")
def parent_signup_page(request: Request):
    return render(request, "signup_parent.html", {"states": load_states()})


@app.post("/signup/parent")
def parent_signup(request: Request, db: Session = Depends(get_db), email: str = Form(...),
                  password: str = Form(...), display_name: str = Form(...),
                  state: str = Form(...), consent: str | None = Form(None)):
    if not consent:
        return render(request, "signup_parent.html",
                      {"states": load_states(), "error": "error_consent"}, 403)
    error = validate_signup(db, email, password, display_name, state)
    if not error:
        try:
            user = signup_user(db, "parent", email, password, display_name, state)
            db.add(user)
            db.commit()
        except HTTPException as e:
            error = e.detail
    if error:
        return render(request, "signup_parent.html",
                      {"states": load_states(), "error": error}, 403)
    resp = RedirectResponse("/parent", status_code=303)
    create_session(resp, user.id)
    return resp


@app.get("/signup/organiser")
def organiser_signup_page(request: Request):
    return render(request, "signup_organiser.html", {"states": load_states()})


@app.post("/signup/organiser")
def organiser_signup(request: Request, db: Session = Depends(get_db), email: str = Form(...),
                     password: str = Form(...), display_name: str = Form(...),
                     state: str = Form(...), consent: str | None = Form(None)):
    if not consent:
        return render(request, "signup_organiser.html",
                      {"states": load_states(), "error": "error_consent"}, 403)
    error = validate_signup(db, email, password, display_name, state)
    if not error:
        try:
            user = signup_user(db, "organiser", email, password, display_name, state)
            user.approved = False
            db.add(user)
            db.commit()
        except HTTPException as e:
            error = e.detail
    if error:
        return render(request, "signup_organiser.html",
                      {"states": load_states(), "error": error}, 403)
    return render(request, "login.html", {"error": None, "just_signed_up": "organiser_pending"})


# --- Parent ---


@app.get("/parent")
def parent_dashboard(request: Request, user: User = Depends(require_parent),
                     db: Session = Depends(get_db)):
    children = db.scalars(select(User).where(User.parent_id == user.id)).all()
    from .routes.parent import parent_requests
    pending_rows = parent_requests(db, user.id, "pending")
    return render(request, "dashboard.html", {"role": "parent", "children": children,
                                              "pending_rows": pending_rows})
@app.post("/parent/children")
def add_child(request: Request, user: User = Depends(require_parent),
              db: Session = Depends(get_db), nickname: str = Form(...), pin: str = Form(...),
              age_band: str = Form(...)):
    nickname = nickname.strip()
    error = None
    if not re.fullmatch(r"[A-Za-z0-9_]{2,20}", nickname):
        error = "error_nickname_bad"
    elif not pin.isdigit() or len(pin) != 4:
        error = "error_pin"
    elif age_band not in ("6-9", "10-12", "13-17"):
        error = "error_age_band"
    elif db.scalar(select(User).where(func.lower(User.nickname) == func.lower(nickname))):
        error = "error_nickname_taken"
    if error:
        children = db.scalars(select(User).where(User.parent_id == user.id)).all()
        return render(request, "dashboard.html",
                      {"role": "parent", "children": children, "error": error}, 403)
    child = User(role="child", nickname=nickname, password_hash=hash_secret(pin),
                 display_name=nickname, age_band=age_band, parent_id=user.id, approved=True)
    db.add(child)
    db.commit()
    return RedirectResponse("/parent", status_code=303)


# --- Child: routes live in routes/child.py (/child = pixel town) ---


# --- Organiser ---


@app.get("/organiser")
def organiser_dashboard(request: Request, user: User = Depends(require_organiser),
                        db: Session = Depends(get_db)):
    from .routes.organiser import own_events
    from .db import Event
    events = own_events(db, user)
    photos_count = {}
    for e in events:
        photos_count[e.id] = db.scalar(select(func.count(Photo.id)).where(Photo.event_id == e.id))
    return render(request, "dashboard.html", {"role": "organiser", "events": events,
                                              "photos_count": photos_count})


# --- Admin: /admin lives in routes/admin.py ---
