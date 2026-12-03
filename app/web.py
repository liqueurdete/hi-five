"""Shared template rendering + current_user helper (used by main and all routers)."""
from fastapi import Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select

from .auth import COOKIE, serializer
from .db import MYT, Request as Req
from .db import SessionLocal, User, get_db
from .i18n import lang_for, translator

templates = Jinja2Templates(directory="app/templates")
templates.env.filters["dmy"] = lambda dt: dt.astimezone(MYT).strftime("%d/%m/%Y") if dt else ""
templates.env.filters["hm"] = lambda dt: dt.astimezone(MYT).strftime("%H:%M") if dt else ""


def current_user(request: Request, db: SessionLocal = Depends(get_db)):
    raw = request.cookies.get(COOKIE)
    if not raw:
        return None
    try:
        uid = serializer.loads(raw).get("uid")
    except Exception:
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
