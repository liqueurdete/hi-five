"""Shared template rendering + current_user helper (used by main and all routers)."""
import os
from datetime import timezone

from fastapi import Depends, Request
from fastapi.templating import Jinja2Templates
from itsdangerous import BadSignature, SignatureExpired
from sqlalchemy import func, select

from .auth import COOKIE, serializer
from .db import MYT, Request as Req
from .db import SessionLocal, User, get_db
from .i18n import lang_for, translator

SESSION_MAX_AGE = 8 * 3600


def _utc(dt):
    """SQLite drops tzinfo; a naive datetime from the DB is always UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


templates = Jinja2Templates(directory="app/templates")
templates.env.globals["css_v"] = int(os.path.getmtime("app/static/css/style.css"))
templates.env.globals["adventure_js_v"] = int(os.path.getmtime("app/static/js/adventure.js"))
templates.env.filters["dmy"] = lambda dt: _utc(dt).astimezone(MYT).strftime("%d/%m/%Y") if dt else ""
templates.env.filters["hm"] = lambda dt: _utc(dt).astimezone(MYT).strftime("%H:%M") if dt else ""

_NICE_DAYS_EN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_NICE_DAYS_MS = ["Isn", "Sel", "Rab", "Kha", "Jum", "Sab", "Ahd"]
_NICE_MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                   "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
_NICE_MONTHS_MS = ["Jan", "Feb", "Mac", "Apr", "Mei", "Jun",
                   "Jul", "Ogo", "Sep", "Okt", "Nov", "Dis"]


def nicedate(dt, lang="en"):
    """Human date in MYT, e.g. "Sat 12 Dec, 10:00am" / "Sab 12 Dis, 10:00 pagi"."""
    if dt is None:
        return ""
    d = _utc(dt).astimezone(MYT)
    days = _NICE_DAYS_MS if lang == "ms" else _NICE_DAYS_EN
    months = _NICE_MONTHS_MS if lang == "ms" else _NICE_MONTHS_EN
    h = d.hour % 12 or 12
    if lang == "ms":
        ampm = "pagi" if d.hour < 12 else "ptg"
        time_part = f"{h}:{d.minute:02d} {ampm}"
    else:
        time_part = f"{h}:{d.minute:02d}{'am' if d.hour < 12 else 'pm'}"
    return f"{days[d.weekday()]} {d.day} {months[d.month - 1]}, {time_part}"


templates.env.filters["nicedate"] = nicedate


def current_user(request: Request, db: SessionLocal = Depends(get_db)):
    raw = request.cookies.get(COOKIE)
    if not raw:
        return None
    try:
        uid = serializer.loads(raw, max_age=SESSION_MAX_AGE).get("uid")
    except (SignatureExpired, BadSignature):
        return None
    return db.get(User, uid)


def pending_request_count(db, user) -> int:
    return db.scalar(select(func.count(Req.id)).join(User, Req.child_id == User.id)
                     .where(User.parent_id == user.id, Req.status == "pending")) or 0


def render(request: Request, name: str, ctx: dict, status_code: int = 200):
    user = None
    pending = 0
    db = SessionLocal()
    try:
        user = current_user(request, db)
        if user and user.role == "parent":
            pending = pending_request_count(db, user)
    finally:
        db.close()
    ctx.update({"request": request, "t": translator(request), "lang": lang_for(request),
                "user": user, "pending_requests": pending})
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)
