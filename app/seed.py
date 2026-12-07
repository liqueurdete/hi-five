"""Seed data per SPEC §7. Run: python -m app.seed  (wipes and recreates, idempotent)."""
import io
import json
import logging
import os
import random
from datetime import datetime, time, timedelta, timezone

from PIL import Image, ImageDraw
from sqlalchemy import select

from .db import (Award, Event, Feedback, GameQuestion, KeywordFilter, Letter, MYT, Photo,
                 Request, Review, SessionLocal, User, KeywordFilter as KF, init_db, load_states)
from .auth import hash_secret
from .constants import AGE_BANDS, MODES, TOPICS

logger = logging.getLogger("hifive")

TOPIC_META = {
    "stem": (70, 130, 220),
    "coding": (40, 100, 60),
    "sports": (200, 60, 60),
    "arts": (210, 140, 30),
    "reading": (120, 70, 160),
    "other": (60, 60, 90),
}


def _mix(color, other, ratio):
    return tuple(round(c * ratio + o * (1 - ratio)) for c, o in zip(color, other))


def _thick_line(d, x1, y1, x2, y2, color, width):
    d.line([(x1, y1), (x2, y2)], fill=color, width=width)
    r = width // 2
    for x, y in ((x1, y1), (x2, y2)):
        d.ellipse([x - r, y - r, x + r, y + r], fill=color)


def make_event_image(topic: str) -> bytes:
    """Deterministic 1200x800 demo photo: pastel background, diagonal stripes,
    one big geometric topic icon. No text, no emoji."""
    color = TOPIC_META.get(topic, TOPIC_META["other"])
    pastel = _mix(color, (255, 255, 255), 0.25)   # topic at ~25% strength
    stripe = _mix(color, pastel, 0.12)            # only slightly darker than the pastel
    img = Image.new("RGB", (1200, 800), pastel)
    d = ImageDraw.Draw(img)
    for i in range(-800, 1200, 90):
        d.line([(i, 0), (i + 800, 800)], fill=stripe, width=28)
    ink = color
    cx, cy = 600, 400
    icon_layer = Image.new("RGBA", (1200, 800), (0, 0, 0, 0))
    d = ImageDraw.Draw(icon_layer)
    d.ellipse([cx - 300, cy - 300, cx + 300, cy + 300], fill=(255, 255, 255, 255))
    if topic == "stem":
        # flask: triangle body + rectangle neck + rim + 2 bubbles above the opening
        d.polygon([(cx - 190, cy + 220), (cx + 190, cy + 220), (cx, cy - 60)], fill=ink)
        d.rectangle([cx - 45, cy - 210, cx + 45, cy - 50], fill=ink)
        d.rectangle([cx - 60, cy - 240, cx + 60, cy - 210], fill=ink)
        d.ellipse([cx - 45, cy - 330, cx + 45, cy - 250], fill=ink)
        d.ellipse([cx - 35, cy - 390, cx + 35, cy - 320], fill=ink)
    elif topic == "coding":
        # "< / >" from thick lines
        y = 120
        _thick_line(d, cx - 280, cy - y, cx - 460, cy, ink, 44)
        _thick_line(d, cx - 460, cy, cx - 280, cy + y, ink, 44)
        _thick_line(d, cx + 280, cy - y, cx + 460, cy, ink, 44)
        _thick_line(d, cx + 460, cy, cx + 280, cy + y, ink, 44)
        _thick_line(d, cx - 40, cy - 150, cx + 40, cy + 150, ink, 44)
    elif topic == "sports":
        # ball: circle + 2 seam arcs kept inside the ball
        d.ellipse([cx - 230, cy - 230, cx + 230, cy + 230], fill=ink)
        d.arc([cx - 230, cy - 330, cx + 230, cy + 130], 30, 150, fill=pastel, width=20)
        d.arc([cx - 230, cy - 130, cx + 230, cy + 330], 210, 330, fill=pastel, width=20)
    elif topic == "arts":
        # palette: full ellipse + thumb hole + 4 bright paint dots
        d.ellipse([cx - 230, cy - 230, cx + 230, cy + 230], fill=ink)
        d.ellipse([cx + 110 - 45, cy + 110 - 45, cx + 110 + 45, cy + 110 + 45],
                  fill=(255, 255, 255))
        for dx, dy, c in ((-110, -80, (220, 50, 50)), (0, -140, (50, 90, 220)),
                          (110, -60, (50, 170, 70)), (-60, 60, (240, 200, 40))):
            d.ellipse([cx + dx - 38, cy + dy - 38, cx + dx + 38, cy + dy + 38], fill=c)
    elif topic == "reading":
        # open book: 2 quadrilaterals + spine line
        d.polygon([(cx, cy - 130), (cx - 240, cy - 190), (cx - 240, cy + 130), (cx, cy + 190)], fill=ink)
        d.polygon([(cx, cy - 130), (cx + 240, cy - 190), (cx + 240, cy + 130), (cx, cy + 190)], fill=ink)
        d.line([(cx, cy - 130), (cx, cy + 190)], fill=pastel, width=16)
    else:
        # 5-point star
        import math
        pts = []
        for i in range(10):
            r = 240 if i % 2 == 0 else 100
            a = math.radians(-90 + i * 36)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        d.polygon(pts, fill=ink)
    icon_layer = icon_layer.resize((840, 560), Image.LANCZOS)
    img.paste(icon_layer, ((1200 - 840) // 2, (800 - 560) // 2), icon_layer)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def sync_demo_photos(db) -> int:
    """Refresh the generated placeholder photos of demo events (organiser email at
    @demo.my + '(fictional demo data)' in the description). Only photos whose bytes
    differ are updated; touches no other table. Returns the number updated."""
    updated = 0
    events = db.scalars(select(Event)).all()
    for ev in events:
        org = db.get(User, ev.organiser_id)
        if not org or not (org.email or "").endswith("@demo.my"):
            continue
        if "(fictional demo data)" not in (ev.description or ""):
            continue
        data = make_event_image(ev.topic)
        for photo in db.scalars(select(Photo).where(Photo.event_id == ev.id)).all():
            if photo.data != data:
                photo.data = data
                updated += 1
    if updated:
        db.commit()
    return updated


def _utc(dt):
    # SQLite drops tzinfo; a naive datetime from the DB is always UTC.
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def is_demo_event(db, ev) -> bool:
    """Same demo-event rule as sync_demo_photos."""
    org = db.get(User, ev.organiser_id)
    return bool(org and (org.email or "").endswith("@demo.my")
                and "(fictional demo data)" in (ev.description or ""))


def roll_demo_events(db) -> int:
    """Move ended demo events forward in whole multiples of 21 days so end_at is at
    least 1 day in the future, keeping time of day and duration exactly. Real events
    and organiser/admin events are never touched; other tables keep their event ids.
    Returns the number of events rolled."""
    moved = 0
    for ev in db.scalars(select(Event)).all():
        if ev.end_at is None or ev.start_at is None or not is_demo_event(db, ev):
            continue
        start, end = _utc(ev.start_at), _utc(ev.end_at)
        if end >= datetime.now(timezone.utc):
            continue
        now = datetime.now(timezone.utc)
        needed = (now + timedelta(days=1) - end).total_seconds()
        step = 21 * 86400
        k = max(1, -(-needed // step))  # ceil, at least one step
        days = timedelta(days=21) * k
        ev.start_at = start + days
        ev.end_at = end + days
        moved += 1
    if moved:
        db.commit()
        logger.warning("rolled %d demo events", moved)
    return moved


def sync_real_events(db) -> int:
    """Load curated real events from app/data/real_events.json into the DB, owned by
    the "Hi-Five Picks" organiser. Never updates or deletes existing events.
    Returns the number added."""
    from .routes.admin import event_matches_filters, picks_organiser
    try:
        with open(os.path.join("app", "data", "real_events.json"), encoding="utf-8") as f:
            items = json.load(f)
    except (OSError, ValueError) as ex:
        logger.warning("real events file missing or invalid: %s", ex)
        return 0
    def _utc(dt):
        # SQLite drops tzinfo; a naive datetime from the DB is always UTC.
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt

    existing = {}
    for ev in db.scalars(select(Event).where(Event.source_url.isnot(None))).all():
        day = _utc(ev.start_at).astimezone(MYT).date()
        existing.setdefault(ev.source_url, set()).add(day)
    states = load_states()
    organiser = picks_organiser(db)
    added = 0
    for item in items:
        try:
            title = str(item.get("title", "")).strip()
            summary = str(item.get("summary", "")).strip()
            topic = item.get("topic", "")
            age_band = item.get("age_band", "")
            mode = item.get("mode", "")
            state = item.get("state", "")
            source_url = str(item.get("source_url", "")).strip()
            price = item.get("price_rm")
            start = datetime.strptime(item["start"], "%Y-%m-%dT%H:%M")
            end = datetime.strptime(item["end"], "%Y-%m-%dT%H:%M")
            venue_name = str(item.get("venue_name", "")).strip()
            district = str(item.get("district", "")).strip()
            source_name = str(item.get("source_name", "")).strip()
        except (KeyError, TypeError, ValueError):
            logger.warning("real event skipped: bad fields")
            continue
        if not (3 <= len(title) <= 200) or not (10 <= len(summary) <= 300) \
                or topic not in TOPICS or age_band not in AGE_BANDS or mode not in MODES \
                or state not in states \
                or not source_url.lower().startswith(("http://", "https://")) \
                or end <= start or not isinstance(price, int) or price < 0:
            logger.warning("real event skipped (invalid): %s", title[:60])
            continue
        if end.replace(tzinfo=MYT) <= datetime.now(timezone.utc):
            logger.warning("real event skipped (ended): %s", title[:60])
            continue
        start_utc = start.replace(tzinfo=MYT).astimezone(timezone.utc)
        end_utc = end.replace(tzinfo=MYT).astimezone(timezone.utc)
        if start_utc.astimezone(MYT).date() in existing.get(source_url, ()):
            logger.warning("real event skipped (already exists): %s", title[:60])
            continue
        centre = states.get(state, [None, None])
        ev = Event(organiser_id=organiser.id, title=title, description=summary,
                   topic=topic, age_band=age_band, price_rm=price,
                   start_at=start_utc, end_at=end_utc,
                   venue_name=venue_name, state=state, district=district,
                   lat=centre[0], lng=centre[1], mode=mode, status="published",
                   source_url=source_url[:500], source_name=source_name[:50])
        db.add(ev)
        db.flush()
        db.add(Photo(event_id=ev.id, data=make_event_image(topic), mime="image/jpeg"))
        if event_matches_filters(db, ev):
            ev.status = "flagged"
        existing.setdefault(source_url, set()).add(_utc(start_utc).astimezone(MYT).date())
        added += 1
    db.commit()
    logger.warning("real events: %d added", added)
    return added


def run():
    init_db()
    db = SessionLocal()
    # wipe
    for model in (Review, Request, Award, Letter, GameQuestion, Photo, Event, Feedback, KF, User):
        for row in db.scalars(select(model)):
            db.delete(row)
        db.commit()

    admin_pw = os.environ.get("ADMIN_PASSWORD")
    if not admin_pw:
        if os.environ.get("DATABASE_URL"):
            raise RuntimeError("ADMIN_PASSWORD environment variable is required in production "
                               "(set it when DATABASE_URL is configured).")
        admin_pw = "admin-demo-1234"
    admin = User(role="admin", email="admin@demo.my", password_hash=hash_secret(admin_pw),
                 display_name="Admin", approved=True)
    p1 = User(role="parent", email="parent1@demo.my", password_hash=hash_secret("parent1234"),
              display_name="Demo Parent One", state="WP Kuala Lumpur", approved=True,
              consent_version="v1.0-2026-12", consent_at=datetime.now(timezone.utc))
    p2 = User(role="parent", email="parent2@demo.my", password_hash=hash_secret("parent1234"),
              display_name="Demo Parent Two", state="Selangor", approved=True,
              consent_version="v1.0-2026-12", consent_at=datetime.now(timezone.utc))
    db.add_all([admin, p1, p2])
    db.commit()
    kids = [User(role="child", nickname=n, password_hash=hash_secret("1234"),
                 display_name=n, age_band=b, parent_id=p1.id, approved=True)
            for n, b in (("aiman", "6-9"), ("mei", "10-12"), ("ravi", "13-17"))]
    db.add_all(kids)

    orgs = [(f"Demo {n}", s, True) for n, s in (
        ("Robotics Club KL", "WP Kuala Lumpur"), ("Swim School Selangor", "Selangor"),
        ("Penang Art Studio", "Pulau Pinang"), ("Borneo Sports Academy", "Sabah"))] + \
        [("Demo Waiting Organiser JB", "Johor", False)]
    organisers = [User(role="organiser", email=f"org{i+1}@demo.my",
                       password_hash=hash_secret("organiser1234"), display_name=n,
                       state=s, approved=a) for i, (n, s, a) in enumerate(orgs)]
    db.add_all(organisers)
    db.commit()

    event_defs = [
        ("Junior Robotics Workshop", "stem", "6-9", 15, "WP Kuala Lumpur", 0),
        ("Scratch Coding for Beginners", "coding", "6-9", 0, "WP Kuala Lumpur", 3),
        ("Python Pioneers Camp", "coding", "13-17", 40, "WP Kuala Lumpur", 7),
        ("Mini Scientist Saturday", "stem", "10-12", 10, "Selangor", 1),
        ("Swim Skills Level 1", "sports", "6-9", 25, "Selangor", 5),
        ("Football for Kids", "sports", "10-12", 12, "Selangor", 10),
        ("Story Time & Crafts", "reading", "6-9", 0, "Pulau Pinang", 4),
        ("Watercolour Workshop", "arts", "10-12", 20, "Pulau Pinang", 6),
        ("Batu Caves Nature Walk", "stem", "13-17", 5, "Selangor", 14),
        ("Johor Chess Club Meetup", "other", "10-12", 0, "Johor", 8),
        ("Kids Badminton Bootcamp", "sports", "6-9", 18, "Johor", 12),
        ("Minecraft Code Lab", "coding", "10-12", 30, "Pulau Pinang", 9),
        ("Library Reading Challenge", "reading", "6-9", 0, "Sarawak", 2),
        ("Traditional Music Discovery", "arts", "6-9", 8, "Sarawak", 11),
        ("Kota Kinabalu Science Fair", "stem", "13-17", 0, "Sabah", 13),
        ("Junior Chef Online Class", "other", "10-12", 6, "Sabah", 16),
    ]
    states_centres = {"WP Kuala Lumpur": [3.139, 101.6869], "Selangor": [3.0733, 101.5185],
                      "Pulau Pinang": [5.4141, 100.3288], "Johor": [1.4927, 103.7414],
                      "Sarawak": [1.5523, 110.3592], "Sabah": [5.9804, 116.0753]}
    events = []
    today_myt = datetime.now(MYT).date()
    for i, (title, topic, band, price, state, days_ahead) in enumerate(event_defs):
        org = organisers[i % 4]
        start = datetime.combine(today_myt + timedelta(days=days_ahead),
                                 time(10, 0), tzinfo=MYT).astimezone(timezone.utc)
        ev = Event(organiser_id=org.id, title=title,
                   description=f"A demo {topic} activity for kids by {org.display_name} (fictional demo data).",
                   topic=topic, age_band=band, price_rm=price, start_at=start,
                   end_at=start + timedelta(hours=2),
                   venue_name=f"Demo Hall {i+1}", state=state,
                   district="Demo District", lat=states_centres[state][0] + random.uniform(-0.03, 0.03),
                   lng=states_centres[state][1] + random.uniform(-0.03, 0.03),
                   mode="onsite", status="published")
        db.add(ev)
        db.commit()
        events.append(ev)
        db.add(Photo(event_id=ev.id, data=make_event_image(topic), mime="image/jpeg"))
    db.commit()

    db.add(Request(child_id=kids[0].id, event_id=events[0].id))
    db.add(Request(child_id=kids[1].id, event_id=events[4].id))
    db.commit()
    db.add_all([
        Review(event_id=events[0].id, parent_id=p1.id, stars=5,
               text="[Demo] My son loved it! Great mentors."),
        Review(event_id=events[4].id, parent_id=p2.id, stars=4, text="[Demo] Fun pool sessions."),
        Review(event_id=events[7].id, parent_id=p1.id, stars=5, text="[Demo] Beautiful art class."),
    ])
    db.add_all([Letter(to_user_id=p1.id, title="Welcome to Hi-Five!",
                       body="Add a child and explore demo events."),
                Letter(to_user_id=kids[0].id, title="Hi Aiman!",
                       body="Welcome to the pixel town. Have fun!"),
                Letter(to_user_id=kids[1].id, title="Gems await!",
                       body="Play Treasure Path in the Game Room.")])
    db.add(Award(child_id=kids[0].id, event_id=events[0].id,
                 title="Robotics Starter Badge", points=10))
    add_game_questions(db)
    db.add(KF(word="judi"))
    db.commit()
    db.close()
    print("Seed complete: 1 admin, 2 parents, 3 children, 5 organisers, 16 events.")


def add_game_questions(db) -> None:
    """Shared question list: used by the seed and synced into existing DBs at startup.
    Tuples: (text_en, choice_a_en, choice_b_en, answer, text_ms, choice_a_ms, choice_b_ms)."""
    qz = [
        ("Which animal can sleep standing up?", "Cat", "Horse", "b",
         "Haiwan manakah boleh tidur sambil berdiri?", "Kucing", "Kuda"),
        ("What is 7 + 8?", "15", "16", "a",
         "Berapakah 7 + 8?", "15", "16"),
        ("Which planet is closest to the Sun?", "Venus", "Mercury", "b",
         "Planet manakah paling hampir dengan Matahari?", "Zuhrah", "Utarid"),
        ("How many legs does a spider have?", "6", "8", "b",
         "Berapakah bilangan kaki labah-labah?", "6", "8"),
        ("What do caterpillars turn into?", "Butterflies", "Beetles", "a",
         "Ulat bertukar menjadi apa?", "Rama-rama", "Kumbang"),
        ("Which is the biggest state in Malaysia?", "Pahang", "Sarawak", "b",
         "Negeri manakah paling besar di Malaysia?", "Pahang", "Sarawak"),
        ("Which is the longest river in Malaysia?", "Rajang River", "Pahang River", "a",
         "Sungai manakah paling panjang di Malaysia?", "Sungai Rajang", "Sungai Pahang"),
        ("Which of these is a fruit?", "Rendang", "Durian", "b",
         "Antara berikut, yang manakah buah?", "Rendang", "Durian"),
        ("What colour do you get mixing red and yellow?", "Orange", "Green", "a",
         "Merah dicampur kuning menghasilkan warna…", "Oren", "Hijau"),
        ("How many days are in a leap year?", "365", "366", "b",
         "Berapakah bilangan hari dalam tahun lompat?", "365", "366"),
        ("The national flower of Malaysia is…", "Hibiscus", "Orchid", "a",
         "Bunga kebangsaan Malaysia ialah…", "Bunga raya", "Orkid"),
        ("Which is a mammal?", "Shark", "Dolphin", "b",
         "Yang manakah mamalia?", "Yu", "Lumba-lumba"),
        ("Which animal says 'moo'?", "Cow", "Duck", "a",
         "Haiwan manakah bersuara 'moo'?", "Lembu", "Itik"),
        ("Rainbows appear after…", "Snow", "Rain", "b",
         "Pelangi muncul selepas…", "Salji", "Hujan"),
        ("What do bees make?", "Honey", "Milk", "a",
         "Lebah menghasilkan apa?", "Madu", "Susu"),
        ("Mount Kinabalu is in…", "Sarawak", "Sabah", "b",
         "Gunung Kinabalu berada di…", "Sarawak", "Sabah"),
    ]
    existing = {q.text_en: q for q in db.scalars(select(GameQuestion)).all()}
    wanted = {q[0] for q in qz}
    for en, a_en, b_en, ans, ms, a_ms, b_ms in qz:
        row = existing.get(en)
        if row:
            row.text_ms, row.choice_a_en, row.choice_b_en = ms, a_en, b_en
            row.choice_a_ms, row.choice_b_ms, row.answer = a_ms, b_ms, ans
        else:
            db.add(GameQuestion(text_en=en, text_ms=ms, choice_a_en=a_en,
                                choice_a_ms=a_ms, choice_b_en=b_en,
                                choice_b_ms=b_ms, answer=ans))
    for row in existing.values():
        if row.text_en not in wanted:
            db.delete(row)
    db.commit()


if __name__ == "__main__":
    run()
