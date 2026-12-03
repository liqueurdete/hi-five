"""Admin: totals, approve organisers, hide/show reviews, keyword filters, feedback inbox."""
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import (Event, Feedback, KeywordFilter, Request as Req, Review, User, get_db)
from ..guards import require_admin
from ..web import render

router = APIRouter()


def waiting_organisers(db: Session):
    return db.scalars(select(User).where(User.role == "organiser", User.approved.is_(False))
                      .order_by(User.created_at)).all()


def event_haystack(e: Event) -> str:
    return " ".join([e.title or "", e.description or "", e.venue_name or ""]).lower()


def event_matches_filters(db: Session, e: Event) -> bool:
    words = [w.word.lower() for w in db.scalars(select(KeywordFilter)).all()]
    return any(w in event_haystack(e) for w in words)


def flag_events_matching(db: Session, word: str):
    """Set published events containing the word (title/description/venue) to flagged."""
    word = word.lower()
    for e in db.scalars(select(Event).where(Event.status == "published")).all():
        if word in event_haystack(e):
            e.status = "flagged"


def recheck_events(db: Session):
    """Re-check flagged events against all filters; unflag if no word matches."""
    words = [w.word.lower() for w in db.scalars(select(KeywordFilter)).all()]
    for e in db.scalars(select(Event).where(Event.status == "flagged")).all():
        if not any(w in event_haystack(e) for w in words):
            e.status = "published"


@router.get("/admin")
def admin_dashboard(request: Request, admin=Depends(require_admin),
                    db: Session = Depends(get_db)):
    ctx = {
        "totals": {
            "parents": db.scalar(select(func.count(User.id)).where(User.role == "parent")),
            "children": db.scalar(select(func.count(User.id)).where(User.role == "child")),
            "organisers": db.scalar(select(func.count(User.id)).where(User.role == "organiser")),
            "events": db.scalar(select(func.count(Event.id))),
            "requests": db.scalar(select(func.count(Req.id))),
            "feedback": db.scalar(select(func.count(Feedback.id))),
        },
        "waiting": waiting_organisers(db),
        "reviews": db.execute(select(Review, Event, User)
                              .join(Event, Review.event_id == Event.id)
                              .join(User, Review.parent_id == User.id)
                              .order_by(Review.created_at.desc())).all(),
        "filters": db.scalars(select(KeywordFilter).order_by(KeywordFilter.word)).all(),
        "feedback": db.scalars(select(Feedback).order_by(Feedback.created_at.desc())).all(),
        "kw_error": None,
    }
    return render(request, "admin.html", ctx)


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


@router.post("/admin/reviews/{review_id}/hide")
def hide_review(review_id: int, _admin=Depends(require_admin), db: Session = Depends(get_db)):
    r = db.get(Review, review_id)
    if r:
        r.status = "hidden"
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/reviews/{review_id}/show")
def show_review(review_id: int, _admin=Depends(require_admin), db: Session = Depends(get_db)):
    r = db.get(Review, review_id)
    if r:
        r.status = "visible"
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/filters/add")
def add_filter(request: Request, _admin=Depends(require_admin), db: Session = Depends(get_db),
               word: str = Form(...)):
    word = word.strip().lower()[:100]
    if not word:
        raise HTTPException(status_code=303, headers={"Location": "/admin"})
    if not db.scalar(select(KeywordFilter).where(KeywordFilter.word == word)):
        db.add(KeywordFilter(word=word))
        flag_events_matching(db, word)
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/filters/{filter_id}/remove")
def remove_filter(filter_id: int, _admin=Depends(require_admin), db: Session = Depends(get_db)):
    w = db.get(KeywordFilter, filter_id)
    if w:
        db.delete(w)
        recheck_events(db)
        db.commit()
    return RedirectResponse("/admin", status_code=303)


@router.post("/admin/feedback/{feedback_id}/delete")
def delete_feedback(feedback_id: int, _admin=Depends(require_admin),
                    db: Session = Depends(get_db)):
    f = db.get(Feedback, feedback_id)
    if f:
        db.delete(f)
        db.commit()
    return RedirectResponse("/admin", status_code=303)
