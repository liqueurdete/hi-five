"""Seed data per SPEC §7. Run: python -m app.seed  (wipes and recreates, idempotent)."""
import io
import os
import random
from datetime import datetime, time, timedelta, timezone

from PIL import Image, ImageDraw
from sqlalchemy import select

from .db import (Award, Event, Feedback, GameQuestion, KeywordFilter, Letter, MYT, Photo,
                 Request, Review, SessionLocal, User, KeywordFilter as KF, init_db)
from .auth import hash_secret

TOPIC_META = {
    "stem": ("🔬", (70, 130, 220)),
    "coding": ("💻", (40, 100, 60)),
    "sports": ("⚽", (200, 60, 60)),
    "arts": ("🎨", (210, 140, 30)),
    "reading": ("📚", (120, 70, 160)),
    "other": ("🌟", (60, 60, 90)),
}


def make_event_image(topic: str, title: str) -> bytes:
    emoji, color = TOPIC_META.get(topic, TOPIC_META["other"])
    img = Image.new("RGB", (1200, 800), color)
    d = ImageDraw.Draw(img)
    for i in range(0, 1200, 80):
        d.line([(i, 0), (i - 200, 800)], fill=tuple(min(c + 18, 255) for c in color), width=3)
    d.rectangle([60, 60, 1140, 740], outline="white", width=10)
    try:
        d.text((600, 320), emoji, fill="white", anchor="mm", font_size=280)
    except TypeError:
        d.rectangle([520, 200, 680, 440], fill="white")
    d.text((600, 600), title[:34], fill="white", anchor="mm", font_size=64)
    d.text((600, 680), "DEMO", fill="white", anchor="mm", font_size=40)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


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
        db.add(Photo(event_id=ev.id, data=make_event_image(topic, title), mime="image/jpeg"))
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
