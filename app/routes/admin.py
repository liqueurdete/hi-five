"""Admin: totals, approve organisers, hide/show reviews, keyword filters, feedback inbox,
import a real event from a link."""
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..auth import hash_secret
from ..constants import AGE_BANDS, MODES, TOPICS
from ..db import (Event, Feedback, KeywordFilter, MYT, Photo, Request as Req, Review,
                  User, get_db, load_states)
from ..guards import require_admin
from ..importer import ImportError_, fetch_event
from ..seed import make_event_image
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


def picks_organiser(db: Session) -> User:
    u = db.scalar(select(User).where(User.email == "picks@hifive.invalid"))
    if not u:
        u = User(role="organiser", email="picks@hifive.invalid",
                 password_hash=hash_secret(secrets.token_hex(32)),
                 display_name="Hi-Five Picks", approved=True)
        db.add(u)
        db.flush()
    return u


def _import_ctx(request: Request, **extra):
    ctx = {"states": load_states(), "topics": TOPICS, "age_bands": AGE_BANDS,
           "modes": MODES, "warnings": [], "error": None, "dup_url": None,
           "event": None, "url": ""}
    ctx.update(extra)
    return render(request, "admin_import.html", ctx)


@router.get("/admin/import")
def import_form(request: Request, _admin=Depends(require_admin)):
    return _import_ctx(request)


@router.post("/admin/import")
def import_read(request: Request, _admin=Depends(require_admin),
                db: Session = Depends(get_db), url: str = Form(...)):
    url = url.strip()
    try:
        d = fetch_event(url)
    except ImportError_ as ex:
        return _import_ctx(request, error=str(ex), url=url)
    dup = db.scalar(select(Event).where(Event.source_url == d["source_url"]))
    start = d["start_at"].strftime("%Y-%m-%dT%H:%M") if d["start_at"] else ""
    end = d["end_at"].strftime("%Y-%m-%dT%H:%M") if d["end_at"] else ""
    return _import_ctx(request, url=url, dup_url=d["source_url"],
                       dup_event_id=dup.id if dup else None,
                       event=d, warnings=d["warnings"], start_val=start, end_val=end)


@router.post("/admin/import/save")
def import_save(request: Request, _admin=Depends(require_admin),
                db: Session = Depends(get_db),
                title: str = Form(...), summary: str = Form(...),
                topic: str = Form(...), age_band: str = Form(...),
                price_rm: str = Form("0"), start_at: str = Form(...),
                end_at: str = Form(...), venue_name: str = Form(""),
                state: str = Form(...), district: str = Form(""),
                lat: str = Form(""), lng: str = Form(""),
                mode: str = Form("onsite"), source_url: str = Form(...),
                source_name: str = Form(...)):
    title = title.strip()
    summary = summary.strip()
    error = None
    if not (3 <= len(title) <= 200):
        error = "import_error_title"
    elif not (10 <= len(summary) <= 300):
        error = "import_error_summary"
    elif topic not in TOPICS or age_band not in AGE_BANDS or mode not in MODES \
            or not source_url.strip().lower().startswith(("http://", "https://")):
        error = "import_error_bad_data"
    elif state not in load_states():
        error = "import_error_bad_state"
    else:
        try:
            s = datetime.strptime(start_at, "%Y-%m-%dT%H:%M")
            e = datetime.strptime(end_at, "%Y-%m-%dT%H:%M")
        except ValueError:
            error = "import_error_bad_datetime"
        else:
            if e <= s:
                error = "import_error_end_before_start"
    if error:
        return _import_ctx(request, error=error, event={
            "title": title, "summary": summary, "topic": topic, "age_band": age_band,
            "price_rm": price_rm, "venue_name": venue_name, "state": state,
            "district": district, "lat": lat, "lng": lng, "mode": mode,
            "source_url": source_url, "source_name": source_name,
            "start_at": start_at, "end_at": end_at, "warnings": []},
            start_val=start_at, end_val=end_at)
    if db.scalar(select(Event).where(Event.source_url == source_url)):
        return _import_ctx(request, error="import_error_duplicate", event={
            "title": title, "summary": summary, "topic": topic, "age_band": age_band,
            "price_rm": price_rm, "venue_name": venue_name, "state": state,
            "district": district, "lat": lat, "lng": lng, "mode": mode,
            "source_url": source_url, "source_name": source_name,
            "start_at": start_at, "end_at": end_at, "warnings": []},
            start_val=start_at, end_val=end_at)
    try:
        lat_f = float(lat) if lat.strip() else None
        lng_f = float(lng) if lng.strip() else None
    except ValueError:
        lat_f = lng_f = None
    ev = Event(organiser_id=picks_organiser(db).id, title=title, description=summary,
               topic=topic, age_band=age_band,
               price_rm=max(0, int(price_rm) if price_rm.isdigit() else 0),
               start_at=s.replace(tzinfo=MYT).astimezone(timezone.utc),
               end_at=e.replace(tzinfo=MYT).astimezone(timezone.utc),
               venue_name=venue_name, state=state, district=district,
               lat=lat_f, lng=lng_f,
               mode=mode, status="published", source_url=source_url[:500],
               source_name=source_name[:50])
    db.add(ev)
    db.flush()
    db.add(Photo(event_id=ev.id, data=make_event_image(topic), mime="image/jpeg"))
    if event_matches_filters(db, ev):
        ev.status = "flagged"
    db.commit()
    return RedirectResponse(f"/events/{ev.id}", status_code=303)
