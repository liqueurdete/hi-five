"""Public + logged-in event search, event detail, photos, map."""
import json as _json
import math
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from urllib.parse import urlencode

from ..constants import AGE_BANDS, TOPICS
from ..db import MYT, Event, Photo, Request as Req, Review, User, get_db, load_states
from ..guards import require_child, require_parent
from ..web import current_user, render

router = APIRouter()


def search_events(db: Session, q: str = "", topic: str = "", state: str = "",
                  free: str = "", date_from: str = "", date_to: str = "",
                  age_band: str = "", superpower: str = ""):
    stmt = select(Event).where(Event.status == "published",
                               Event.end_at >= datetime.now(timezone.utc))
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Event.title.ilike(like), Event.description.ilike(like)))
    if topic in TOPICS:
        stmt = stmt.where(Event.topic == topic)
    if state:
        stmt = stmt.where(Event.state == state)
    if free == "1":
        stmt = stmt.where(Event.price_rm == 0)
    if age_band in AGE_BANDS:
        stmt = stmt.where(Event.age_band == age_band)
    if date_from.strip():
        try:
            d = (datetime.strptime(date_from.strip(), "%Y-%m-%d")
                 .replace(tzinfo=MYT).astimezone(timezone.utc))
            stmt = stmt.where(Event.end_at >= d)
        except ValueError:
            pass
    if date_to.strip():
        try:
            d = (datetime.strptime(date_to.strip(), "%Y-%m-%d")
                 .replace(tzinfo=MYT).astimezone(timezone.utc))
            stmt = stmt.where(Event.start_at < d + timedelta(days=1))
        except ValueError:
            pass
    return db.scalars(stmt.order_by(Event.start_at)).all()


def first_photos(db: Session, event_ids) -> dict:
    """Map event_id -> the id of its first photo, in one query."""
    out = {}
    event_ids = list(event_ids)
    if event_ids:
        for pid, eid in db.execute(select(Photo.id, Photo.event_id)
                                   .where(Photo.event_id.in_(event_ids))).all():
            out.setdefault(eid, pid)
    return out


def event_photos(db: Session, event_id: int):
    return db.scalars(select(Photo).where(Photo.event_id == event_id)).all()


def visible_reviews(db: Session, event_id: int):
    return db.scalars(select(Review).where(Review.event_id == event_id,
                                           Review.status == "visible")).all()


def child_request_for(db: Session, child_id: int, event_id: int):
    return db.scalar(select(Req).where(Req.child_id == child_id, Req.event_id == event_id))


def superpower_topics(superpower: str | None) -> list[str]:
    return {"Builder": ["stem"], "Explorer": ["stem", "sports"],
            "Creator": ["arts", "coding"], "Helper": ["reading", "other"],
            "Leader": ["sports", "other"], "Organiser": ["reading", "arts"]}.get(superpower, [])


@router.get("/events")
def events(request: Request, db: Session = Depends(get_db), q: str = "", topic: str = "",
           state: str = "", free: str = "", date_from: str = "", date_to: str = "",
           age_band: str = "", mine: str = "", when: str = ""):
    user = current_user(request, db)
    # "when" is converted to a MYT date window; exact dates still win when given.
    if when in ("week", "month") and not (date_from.strip() or date_to.strip()):
        now_my = datetime.now(MYT)
        date_from = now_my.date().isoformat()
        days = 7 if when == "week" else 31
        date_to = (now_my + timedelta(days=days)).date().isoformat()
    results = search_events(db, q, topic, state, free, date_from, date_to, age_band)
    if mine == "1" and user and user.role == "child" and user.superpower:
        topics = superpower_topics(user.superpower)
        results = [e for e in results if e.topic in topics] if topics else results
    first_photo = first_photos(db, [e.id for e in results])
    # Topic pills: counts of the current search ignoring the topic filter.
    base = search_events(db, q, "", state, free, date_from, date_to, age_band)
    if mine == "1" and user and user.role == "child" and user.superpower:
        sp_topics = superpower_topics(user.superpower)
        base = [e for e in base if e.topic in sp_topics] if sp_topics else base
    topic_counts = {"": len(base)}
    for tp in TOPICS:
        topic_counts[tp] = sum(1 for e in base if e.topic == tp)
    keep = {k: v for k, v in {"q": q, "state": state, "free": free, "date_from": date_from,
                              "date_to": date_to, "age_band": age_band,
                              "mine": mine, "when": when}.items() if v}
    topic_links = {"": "/events?" + urlencode(keep) if keep else "/events"}
    for tp in TOPICS:
        topic_links[tp] = "/events?" + urlencode({**keep, "topic": tp})
    return render(request, "events.html", {
        "events": results, "first_photo": first_photo, "states": load_states(),
        "topics": TOPICS, "age_bands": AGE_BANDS,
        "topic_counts": topic_counts, "topic_links": topic_links,
        "f": {"q": q, "topic": topic, "state": state, "free": free, "date_from": date_from,
              "date_to": date_to, "age_band": age_band, "mine": mine, "when": when}})


@router.get("/events/map", response_class=HTMLResponse)
def all_events_map(db: Session = Depends(get_db)):
    return _map_page(db, 0)


@router.get("/events/{event_id}/map", response_class=HTMLResponse)
def event_map(event_id: int, db: Session = Depends(get_db)):
    event = db.get(Event, event_id)
    if not event or event.status != "published":
        raise HTTPException(status_code=404)
    return _map_page(db, event_id)


@router.get("/events/{event_id}")
def event_detail(request: Request, event_id: int, db: Session = Depends(get_db)):
    event = db.get(Event, event_id)
    if not event or event.status != "published":
        raise HTTPException(status_code=404, detail="not found")
    user = current_user(request, db)
    photos = event_photos(db, event.id)
    reviews = visible_reviews(db, event.id)
    req = my_req = None
    can_review = False
    if user and user.role == "child":
        req = child_request_for(db, user.id, event.id)
    if user and user.role == "parent":
        child_ids = db.scalars(select(User.id).where(User.parent_id == user.id)).all()
        approved = db.scalars(select(Req).where(Req.child_id.in_(child_ids),
                                                Req.event_id == event.id,
                                                Req.status == "approved")).all() if child_ids else []
        can_review = bool(approved) and not db.scalar(
            select(Review).where(Review.event_id == event.id, Review.parent_id == user.id))
    organiser = db.get(User, event.organiser_id)
    is_demo = bool(organiser and organiser.email and organiser.email.lower().endswith("@demo.my"))
    return render(request, "event_detail.html", {
        "event": event, "photos": photos, "reviews": reviews, "req": req,
        "can_review": can_review, "is_demo": is_demo, "states": load_states()})


@router.get("/photo/{photo_id}")
def photo(photo_id: int, request: Request, db: Session = Depends(get_db)):
    p = db.get(Photo, photo_id)
    e = db.get(Event, p.event_id) if p else None
    if not p or not e:
        raise HTTPException(status_code=404)
    user = current_user(request, db)
    if e.status != "published" and not (
            user and (user.role == "admin"
                      or (user.role == "organiser" and e.organiser_id == user.id))):
        raise HTTPException(status_code=404)
    return Response(content=p.data, media_type=p.mime,
                    headers={"Cache-Control": "public, max-age=86400"})


@router.post("/events/{event_id}/ask")
def ask_parent(event_id: int, user: User = Depends(require_child),
               db: Session = Depends(get_db)):
    event = db.get(Event, event_id)
    if not event or event.status != "published":
        raise HTTPException(status_code=404)
    req = child_request_for(db, user.id, event_id)
    if not req:
        db.add(Req(child_id=user.id, event_id=event_id, status="pending"))
        db.commit()
    return RedirectResponse(f"/events/{event_id}", status_code=303)


@router.post("/events/{event_id}/review")
def add_review(event_id: int, stars: int = Form(...), text: str = Form(""),
               user: User = Depends(require_parent), db: Session = Depends(get_db)):
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=404)
    child_ids = db.scalars(select(User.id).where(User.parent_id == user.id)).all()
    approved = db.scalar(select(Req).where(Req.child_id.in_(child_ids),
                                           Req.event_id == event_id,
                                           Req.status == "approved")) if child_ids else None
    already = db.scalar(select(Review).where(Review.event_id == event_id,
                                             Review.parent_id == user.id))
    if not approved or already or not 1 <= stars <= 5:
        raise HTTPException(status_code=403)
    db.add(Review(event_id=event_id, parent_id=user.id, stars=stars, text=text[:2000]))
    db.commit()
    return RedirectResponse(f"/events/{event_id}", status_code=303)


def _map_page(db: Session, event_id: int) -> str:
    """Tiny standalone page: loads Leaflet + OSM tiles only here, one pin per open event."""
    events = db.scalars(select(Event).where(Event.status == "published",
                                            Event.end_at >= datetime.now(timezone.utc),
                                            Event.lat.is_not(None))).all() \
        if event_id == 0 else [db.get(Event, event_id)]
    events = [e for e in events if e]
    pins = [{"id": e.id, "title": e.title, "lat": e.lat, "lng": e.lng} for e in events]
    center = pins[0] if pins else {"lat": 3.139, "lng": 101.6869}
    pins_json = _json.dumps(pins).replace("<", "\\u003c")
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Map</title>
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>html,body,#map{{height:100%;margin:0}}#map{{min-height:360px}}</style></head><body>
<div id="map"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
var pins = {pins_json};
var map = L.map('map').setView([{center['lat']}, {center['lng']}], 11);
L.tileLayer('https://tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png',
  {{attribution: '&copy; OpenStreetMap contributors'}}).addTo(map);
pins.forEach(function(p) {{
  var el = document.createElement('div');
  el.textContent = p.title;
  L.marker([p.lat, p.lng]).addTo(map).bindPopup(el);
}});
</script></body></html>"""
