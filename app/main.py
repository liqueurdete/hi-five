import os
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .auth import (COOKIE, create_session, destroy_session, hash_secret,
                   register_login_attempt, serializer, verify_secret)
from .db import SessionLocal, User, get_db, init_db, load_states
from .i18n import LANG_COOKIE, lang_for, translator

app = FastAPI(title="Hi-Five Malaysia")
templates = Jinja2Templates(directory="app/templates")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
init_db()
if os.environ.get("SEED_ON_START", "1") == "1":
    with SessionLocal() as _db:
        if _db.scalar(select(func.count(User.id))) == 0:
            from .seed import run as seed_run
            seed_run()

CONSENT_VERSION = "v1.0-2026-12"


def render(request: Request, name: str, ctx: dict, status_code: int = 200):
    ctx.update({"request": request, "t": translator(request), "lang": lang_for(request)})
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


def current_user(request: Request, db: Session = Depends(get_db)):
    raw = request.cookies.get(COOKIE)
    if not raw:
        return None
    try:
        uid = serializer.loads(raw).get("uid")
    except Exception:
        return None
    return db.get(User, uid)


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
def home(request: Request):
    return render(request, "home.html", {})


@app.get("/privacy")
def privacy(request: Request):
    return render(request, "privacy.html", {})


@app.get("/terms")
def terms(request: Request):
    return render(request, "terms.html", {})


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
    user = db.scalar(select(User).where(func.lower(User.email) == email.lower().strip()))
    try:
        user = login_check(db, user, email, password, ("parent", "organiser"))
        if user.role == "organiser" and not user.approved:
            raise LoginError("error_pending_approval")
    except LoginError as e:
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
    user = db.scalar(select(User).where(User.nickname == nickname.strip()))
    try:
        user = login_check(db, user, nickname, pin, ("child",))
    except LoginError as e:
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
    user = db.scalar(select(User).where(func.lower(User.email) == email.lower().strip()))
    try:
        user = login_check(db, user, email, password, ("admin",))
    except LoginError as e:
        return render(request, "login_admin.html", {"error": e.detail}, 403)
    resp = RedirectResponse("/admin", status_code=303)
    create_session(resp, user.id)
    return resp


@app.get("/logout")
def logout():
    resp = RedirectResponse("/", status_code=303)
    destroy_session(resp)
    return resp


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
    try:
        user = signup_user(db, "parent", email, password, display_name, state)
        db.add(user)
        db.commit()
    except HTTPException as e:
        return render(request, "signup_parent.html",
                      {"states": load_states(), "error": e.detail}, 403)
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
    try:
        user = signup_user(db, "organiser", email, password, display_name, state)
        user.approved = False
        db.add(user)
        db.commit()
    except HTTPException as e:
        return render(request, "signup_organiser.html",
                      {"states": load_states(), "error": e.detail}, 403)
    return render(request, "login.html", {"error": None, "just_signed_up": "organiser_pending"})


# --- Parent ---

def require_parent(user=Depends(current_user)) -> User:
    if not user or user.role != "parent":
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return user


@app.get("/parent")
def parent_dashboard(request: Request, user: User = Depends(require_parent),
                     db: Session = Depends(get_db)):
    children = db.scalars(select(User).where(User.parent_id == user.id)).all()
    return render(request, "dashboard.html", {"role": "parent", "children": children})
@app.post("/parent/children")
def add_child(request: Request, user: User = Depends(require_parent),
              db: Session = Depends(get_db), nickname: str = Form(...), pin: str = Form(...),
              age_band: str = Form(...)):
    nickname = nickname.strip()
    error = None
    if not pin.isdigit() or len(pin) != 4:
        error = "error_pin"
    elif db.scalar(select(User).where(User.nickname == nickname)):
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


# --- Child ---

def require_child(user=Depends(current_user)) -> User:
    if not user or user.role != "child":
        raise HTTPException(status_code=303, headers={"Location": "/login/child"})
    return user


@app.get("/child")
def child_dashboard(request: Request, user: User = Depends(require_child)):
    return render(request, "dashboard.html", {"role": "child"})


# --- Organiser ---

def require_organiser(user=Depends(current_user)) -> User:
    if not user or user.role != "organiser":
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return user


@app.get("/organiser")
def organiser_dashboard(request: Request, user: User = Depends(require_organiser)):
    return render(request, "dashboard.html", {"role": "organiser"})


# --- Admin ---

def require_admin(user=Depends(current_user)) -> User:
    if not user or user.role != "admin":
        raise HTTPException(status_code=303, headers={"Location": "/login/admin"})
    return user


@app.get("/admin")
def admin_dashboard(request: Request, user: User = Depends(require_admin)):
    return render(request, "dashboard.html", {"role": "admin"})
