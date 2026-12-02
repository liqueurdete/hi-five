"""Admin: approve/reject waiting organisers."""
from fastapi import APIRouter, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import User, get_db
from ..guards import require_admin

router = APIRouter()


def waiting_organisers(db: Session):
    return db.scalars(select(User).where(User.role == "organiser", User.approved.is_(False))
                      .order_by(User.created_at)).all()


@router.post("/admin/organisers/{user_id}/approve")
def approve(user_id: int, _admin=Depends(require_admin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u and u.role == "organiser":
        u.approved = True
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/organisers/{user_id}/reject")
def reject(user_id: int, _admin=Depends(require_admin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if u and u.role == "organiser" and not u.approved:
        db.delete(u)
        db.commit()
    return RedirectResponse("/admin", status_code=303)
