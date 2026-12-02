from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from .db import get_db, User
from .web import current_user


def require_role(*roles):
    def dep(user: User | None = Depends(current_user)) -> User:
        if not user or user.role not in roles:
            loc = {"parent": "/login", "child": "/login/child", "organiser": "/login",
                   "admin": "/login/admin"}
            raise HTTPException(status_code=303, headers={
                "Location": loc.get(roles[0], "/login") if len(roles) == 1 else "/login"})
        return user
    return dep


require_parent = require_role("parent")
require_child = require_role("child")
require_organiser = require_role("organiser")
require_admin = require_role("admin")
