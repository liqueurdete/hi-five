"""Parent: requests inbox with approve/decline -> Letter to child."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import Award, Event, Letter, Request as Req, User, get_db
from ..guards import require_parent
from ..web import render

router = APIRouter()


def parent_requests(db: Session, parent_id: int, status: str | None = None):
    stmt = (select(Req, User, Event).join(User, Req.child_id == User.id)
            .join(Event, Req.event_id == Event.id)
            .where(User.parent_id == parent_id))
    if status:
        stmt = stmt.where(Req.status == status)
    return db.execute(stmt.order_by(Req.created_at.desc())).all()


@router.get("/parent/requests")
def requests_page(request: Request, user=Depends(require_parent),
                  db: Session = Depends(get_db)):
    rows = parent_requests(db, user.id)
    return render(request, "requests.html", {"rows": rows})


def decide(db: Session, user, req_id: int, decision: str):
    row = db.get(Req, req_id)
    child = db.get(User, row.child_id) if row else None
    if not row or not child or child.parent_id != user.id or row.status != "pending":
        return
    row.status = decision
    row.decided_at = datetime.now(timezone.utc)
    event = db.get(Event, row.event_id)
    if decision == "approved":
        title = f"Approved: {event.title[:80]}"
        body = (f"Hi {child.nickname}! Your parent approved '{event.title}'. "
                f"Have fun — see it in My Home!")
    else:
        title = f"Not approved: {event.title[:80]}"
        body = (f"Hi {child.nickname}! Your parent declined '{event.title}' this time. "
                f"You can ask about another event!")
    db.add(Letter(to_user_id=child.id, title=title, body=body))
    db.commit()


@router.get("/parent/children/{child_id}/passport")
def passport(child_id: int, request: Request, user=Depends(require_parent),
             db: Session = Depends(get_db)):
    child = db.get(User, child_id)
    if not child or child.parent_id != user.id or child.role != "child":
        raise HTTPException(status_code=404)
    awards = db.scalars(select(Award).where(Award.child_id == child.id)
                        .order_by(Award.created_at.desc())).all()
    return render(request, "passport.html", {"child": child, "awards": awards})


@router.post("/parent/requests/{req_id}/approve")
def approve(req_id: int, user=Depends(require_parent), db: Session = Depends(get_db)):
    decide(db, user, req_id, "approved")
    return RedirectResponse("/parent/requests", status_code=303)


@router.post("/parent/requests/{req_id}/decline")
def decline(req_id: int, user=Depends(require_parent), db: Session = Depends(get_db)):
    decide(db, user, req_id, "declined")
    return RedirectResponse("/parent/requests", status_code=303)
