"""Organiser: create/edit events, photo upload, publish rules."""
import math
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..constants import AGE_BANDS, MODES, TOPICS
from ..db import MYT, Award, Event, Letter, Photo, Request as Req, User, get_db, load_states
from ..guards import require_organiser
from ..photos import process_photo
from ..routes.admin import event_matches_filters
from ..web import render

router = APIRouter()


def own_events(db: Session, user):
    return db.scalars(select(Event).where(Event.organiser_id == user.id)
                      .order_by(Event.created_at.desc())).all()


def own_event_or_404(db: Session, user, event_id: int) -> Event:
    e = db.get(Event, event_id)
    if not e or e.organiser_id != user.id:
        raise HTTPException(status_code=404)
    return e


def _parse_dt(val: str) -> datetime:
    for fmt in ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(val.strip(), fmt).replace(tzinfo=MYT).astimezone(timezone.utc)
        except ValueError:
            pass
    raise HTTPException(status_code=400, detail="error_bad_datetime")


def _event_from_form(db: Session, user, event: Event | None, form: dict,
                     files: list[UploadFile]) -> Event:
    e = event or Event(organiser_id=user.id, status="draft")
    e.title = form["title"].strip()[:200]
    e.description = form.get("description", "").strip()[:8000]
    e.topic = form["topic"] if form["topic"] in TOPICS else "other"
    e.age_band = form["age_band"] if form["age_band"] in AGE_BANDS else "6-9"
    try:
        e.price_rm = max(0, int(form.get("price_rm", "0") or 0))
    except ValueError:
        e.price_rm = 0
    e.start_at = _parse_dt(form["start_at"])
    e.end_at = _parse_dt(form["end_at"])
    if e.end_at <= e.start_at:
        raise HTTPException(status_code=400, detail="error_end_before_start")
    e.venue_name = form.get("venue_name", "").strip()[:200]
    e.state = form["state"]
    e.district = form.get("district", "").strip()[:100]
    e.mode = form["mode"] if form["mode"] in MODES else "onsite"
    try:
        e.lat = float(form["lat"]) if form.get("lat", "").strip() else None
        e.lng = float(form["lng"]) if form.get("lng", "").strip() else None
        if not (math.isfinite(e.lat) and math.isfinite(e.lng)
                and -90 <= e.lat <= 90 and -180 <= e.lng <= 180):
            e.lat = e.lng = None
    except ValueError:
        e.lat = e.lng = None
    new_photos = []
    for f in files:
        if getattr(f, "filename", "") and (getattr(f, "content_type", "") or "").startswith("image/"):
            raw = f.file.read(8 * 1024 * 1024)
            if raw:
                new_photos.append(Photo(event_id=0, data=process_photo(raw)))
    if not event:
        db.add(e)
    db.flush()
    for p in new_photos:
        p.event_id = e.id
        db.add(p)
    return e


@router.get("/organiser/events/new")
def new_event(request: Request, user=Depends(require_organiser)):
    return render(request, "event_form.html", {"event": None, "states": load_states(),
                                               "topics": TOPICS, "age_bands": AGE_BANDS,
                                               "modes": MODES, "error": None})


@router.post("/organiser/events/new")
def create_event(request: Request, user=Depends(require_organiser),
                 db: Session = Depends(get_db),
                 title: str = Form(...), description: str = Form(""),
                 topic: str = Form(...), age_band: str = Form(...),
                 price_rm: str = Form("0"), start_at: str = Form(...),
                 end_at: str = Form(...), venue_name: str = Form(""),
                 state: str = Form(...), district: str = Form(""),
                 lat: str = Form(""), lng: str = Form(""), mode: str = Form("onsite"),
                 action: str = Form("draft"),
                 photos: list[UploadFile] = File(default=[])):
    form = dict(title=title, description=description, topic=topic, age_band=age_band,
                price_rm=price_rm, start_at=start_at, end_at=end_at, venue_name=venue_name,
                state=state, district=district, lat=lat, lng=lng, mode=mode)
    try:
        e = _event_from_form(db, user, None, form, photos)
    except HTTPException as ex:
        return render(request, "event_form.html",
                      {"event": None, "states": load_states(), "topics": TOPICS,
                       "age_bands": AGE_BANDS, "modes": MODES, "error": ex.detail}, 400)
    if action == "publish" and not db.scalar(select(Photo).where(Photo.event_id == e.id)):
        db.commit()
        return render(request, "event_form.html",
                      {"event": e, "states": load_states(), "topics": TOPICS,
                       "age_bands": AGE_BANDS, "modes": MODES, "error": "error_photo_needed"},
                      400)
    if action == "publish" and user.approved and event_matches_filters(db, e):
        e.status = "flagged"
        db.commit()
        return render(request, "event_form.html",
                      {"event": e, "states": load_states(), "topics": TOPICS,
                       "age_bands": AGE_BANDS, "modes": MODES, "error": "error_flagged"},
                      400)
    e.status = "published" if action == "publish" and user.approved else "draft"
    db.commit()
    return RedirectResponse("/organiser", status_code=303)


@router.get("/organiser/events/{event_id}")
def edit_event(event_id: int, request: Request, user=Depends(require_organiser),
               db: Session = Depends(get_db)):
    e = own_event_or_404(db, user, event_id)
    photos = db.scalars(select(Photo).where(Photo.event_id == e.id)).all()
    return render(request, "event_form.html", {"event": e, "photos": photos,
                                               "states": load_states(), "topics": TOPICS,
                                               "age_bands": AGE_BANDS, "modes": MODES,
                                               "error": None})


@router.post("/organiser/events/{event_id}")
def update_event(event_id: int, request: Request, user=Depends(require_organiser),
                 db: Session = Depends(get_db),
                 title: str = Form(...), description: str = Form(""),
                 topic: str = Form(...), age_band: str = Form(...),
                 price_rm: str = Form("0"), start_at: str = Form(...),
                 end_at: str = Form(...), venue_name: str = Form(""),
                 state: str = Form(...), district: str = Form(""),
                 lat: str = Form(""), lng: str = Form(""), mode: str = Form("onsite"),
                 action: str = Form("draft"),
                 photos: list[UploadFile] = File(default=[])):
    e = own_event_or_404(db, user, event_id)
    form = dict(title=title, description=description, topic=topic, age_band=age_band,
                price_rm=price_rm, start_at=start_at, end_at=end_at, venue_name=venue_name,
                state=state, district=district, lat=lat, lng=lng, mode=mode)
    try:
        _event_from_form(db, user, e, form, photos)
    except HTTPException as ex:
        return render(request, "event_form.html",
                      {"event": e, "photos": db.scalars(
                          select(Photo).where(Photo.event_id == e.id)).all(),
                       "states": load_states(), "topics": TOPICS,
                       "age_bands": AGE_BANDS, "modes": MODES, "error": ex.detail}, 400)
    if action == "publish":
        if not db.scalar(select(Photo).where(Photo.event_id == e.id)):
            db.commit()
            return render(request, "event_form.html",
                          {"event": e, "states": load_states(), "topics": TOPICS,
                           "age_bands": AGE_BANDS, "modes": MODES,
                           "error": "error_photo_needed"}, 400)
        if not user.approved:
            raise HTTPException(status_code=403)
        if event_matches_filters(db, e):
            e.status = "flagged"
            db.commit()
            return render(request, "event_form.html",
                          {"event": e, "photos": db.scalars(select(Photo).where(Photo.event_id == e.id)).all(),
                           "states": load_states(), "topics": TOPICS,
                           "age_bands": AGE_BANDS, "modes": MODES,
                           "error": "error_flagged"}, 400)
        e.status = "published"
    elif action == "draft":
        e.status = "draft"
    db.commit()
    return RedirectResponse("/organiser", status_code=303)


@router.get("/organiser/events/{event_id}/participants")
def participants(event_id: int, request: Request, user=Depends(require_organiser),
                 db: Session = Depends(get_db)):
    e = own_event_or_404(db, user, event_id)
    kids = db.scalars(select(User).join(Req, Req.child_id == User.id)
                      .where(Req.event_id == e.id, Req.status == "approved")
                      .order_by(User.nickname)).all()
    awards = {a.child_id for a in db.scalars(select(Award).where(Award.event_id == e.id)).all()}
    return render(request, "participants.html", {"event": e, "kids": kids, "awarded": awards,
                                                 "error": None})


@router.post("/organiser/events/{event_id}/participants/{child_id}/award")
def give_award(event_id: int, child_id: int, request: Request, user=Depends(require_organiser),
               db: Session = Depends(get_db), award_title: str = Form(...),
               points: str = Form("10")):
    e = own_event_or_404(db, user, event_id)
    child = db.get(User, child_id)
    approved = child and db.scalar(select(Req).where(
        Req.event_id == e.id, Req.child_id == child_id, Req.status == "approved"))
    error = None
    if not approved:
        error = "error_not_found"
    elif db.scalar(select(Award).where(Award.child_id == child_id, Award.event_id == e.id)):
        error = "error_already_awarded"
    elif len(award_title.strip()) > 200:
        error = "error_generic"
    if error:
        kids = db.scalars(select(User).join(Req, Req.child_id == User.id)
                          .where(Req.event_id == e.id, Req.status == "approved")
                          .order_by(User.nickname)).all()
        awarded = {a.child_id for a in
                   db.scalars(select(Award).where(Award.event_id == e.id)).all()}
        return render(request, "participants.html",
                      {"event": e, "kids": kids, "awarded": awarded, "error": error}, 403)
    try:
        pts = max(0, min(1000, int(points)))
    except ValueError:
        pts = 10
    db.add(Award(child_id=child_id, event_id=e.id, title=award_title.strip()[:200], points=pts))
    child.points += pts
    db.add(Letter(to_user_id=child_id,
                  title=f"🏅 Award: {award_title.strip()[:80]}",
                  body=(f"Congratulations {child.nickname}! You completed '{e.title}' and earned "
                        f"the award '{award_title.strip()}' plus {pts} points!")))
    db.commit()
    return RedirectResponse(f"/organiser/events/{e.id}/participants", status_code=303)


@router.post("/organiser/photos/{photo_id}/delete")
def delete_photo(photo_id: int, user=Depends(require_organiser),
                 db: Session = Depends(get_db)):
    p = db.get(Photo, photo_id)
    e = db.get(Event, p.event_id) if p else None
    if not p or not e or e.organiser_id != user.id:
        raise HTTPException(status_code=404)
    db.delete(p)
    if e.status == "published" and db.scalar(
            select(func.count(Photo.id)).where(Photo.event_id == e.id)) == 0:
        e.status = "draft"  # cannot stay published without a photo
    db.commit()
    return RedirectResponse(f"/organiser/events/{e.id}", status_code=303)
