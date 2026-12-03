import os
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, Response
from itsdangerous import URLSafeTimedSerializer
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from .db import User

DATABASE_URL_SET = bool(os.environ.get("DATABASE_URL"))

_secret = os.environ.get("SECRET_KEY")
if not _secret:
    if DATABASE_URL_SET:
        raise RuntimeError("SECRET_KEY environment variable is required in production "
                           "(set it when DATABASE_URL is configured).")
    _secret = secrets.token_hex(32)

pwd = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
serializer = URLSafeTimedSerializer(_secret, salt="hifive-session")
COOKIE = "session"
LOCK_SECONDS = 60
MAX_FAILED = 5


def hash_secret(s: str) -> str:
    return pwd.hash(s)


def verify_secret(s: str, h: str) -> bool:
    return pwd.verify(s, h)


def create_session(response: Response, user_id: int):
    response.set_cookie(COOKIE, serializer.dumps({"uid": user_id}),
                        max_age=8 * 3600, httponly=True, samesite="lax", secure=DATABASE_URL_SET)


def destroy_session(response: Response):
    response.delete_cookie(COOKIE)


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
