import os
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeSerializer
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from .db import SessionLocal, User, get_db

pwd = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
serializer = URLSafeSerializer(os.environ.get("SECRET_KEY", "dev-secret"), salt="hifive-session")
COOKIE = "session"
LOCK_SECONDS = 60
MAX_FAILED = 5


def hash_secret(s: str) -> str:
    return pwd.hash(s)


def verify_secret(s: str, h: str) -> bool:
    return pwd.verify(s, h)


def create_session(response: Response, user_id: int):
    response.set_cookie(COOKIE, serializer.dumps({"uid": user_id}),
                        max_age=8 * 3600, httponly=True, samesite="lax")


def destroy_session(response: Response):
    response.delete_cookie(COOKIE)


def current_user(request: Request, db: Session = Depends(SessionLocal)) -> User | None:
    raw = request.cookies.get(COOKIE)
    if not raw:
        return None
    try:
        uid = serializer.loads(raw).get("uid")
    except BadSignature:
        return None
    return db.get(User, uid)


def require_role(*roles):
    def guard(user: User | None = Depends(current_user)):
        if not user or user.role not in roles:
            raise HTTPException(status_code=303, headers={"Location": "/login"},
                                detail="login required")
        return user
    return guard


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def register_login_attempt(user: User, password: str, db: Session) -> User:
    now = datetime.now(timezone.utc)
    locked_until = _aware(user.locked_until)
    if locked_until and locked_until > now:
        raise HTTPException(status_code=403, detail="locked")
    if verify_secret(password, user.password_hash):
        user.failed_logins = 0
        user.locked_until = None
        db.commit()
        return user
    user.failed_logins += 1
    if user.failed_logins >= MAX_FAILED:
        user.locked_until = now + timedelta(seconds=LOCK_SECONDS)
        user.failed_logins = 0
    db.commit()
    raise HTTPException(status_code=403, detail="bad_credentials")
