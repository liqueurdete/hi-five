# Hi-Five Malaysia 🐯

A web app that helps young people under 18 in Malaysia find courses, workshops and events
(STEM, coding, sports, arts, library programmes). Parents create their children's accounts and
approve every event request; children explore a pixel town, find their superpower, play a quiz
game for gems and ask their parent to join events; organisers publish events and give awards;
admins moderate reviews and keyword-flag unsafe listings.

Demo video (73 s): https://youtu.be/T8m-s0B3s-E  
Live app: https://hi-five-production-8f849c43.up.railway.app

Hi-Five lists 22 real kids' holiday activities for December 2026 from 15 different public sources
(Instagram posts, Google Forms, WhatsApp forms, ticketing and school sites) in Kuala Lumpur,
Selangor, Penang and Negeri Sembilan, next to clearly labelled demo events.

Real User: parents of children aged 6–12. Their problem: good holiday camps and classes are
scattered across Instagram, Google Forms, WhatsApp and many websites, and they want to approve
everything their children sign up for. A real family (a parent and child) tried Hi-Five; their
statement, shared with permission, is in the demo video.

## Live URL

https://hi-five-production-8f849c43.up.railway.app

## For judges: try it in 3 minutes

1. Open the live app and go to Child login. Nickname `aiman`, PIN `1234`.
2. Walk the pixel town (arrow keys, or tap a building) into the Event Plaza or the Science
   Centre, open an event and press **Ask my parent**. Children can't book or pay.
3. Log out, log in as parent `parent1@demo.my` / `parent1234`. The 🔔 badge shows the request;
   press **Approve**.
4. On the event page, the **Source** link goes to the organiser's own page to book.
5. Also try: `/events` with **Free only** and **Show map**, the EN | BM toggle, the Superpower
   Adventure (Info Point) and the Treasure Path game (Game Room) as a child, and the organiser
   view with `org1@demo.my` / `organiser1234`. Demo events roll forward automatically so there
   is always something upcoming to ask for.

## Demo logins

Demo accounts and events marked Demo are fictional; events marked Real event are real and link
to their source. Children `aiman`, `mei`, `ravi` log in with nickname + PIN `1234`.

| Role | Email | Password |
|---|---|---|
| Admin | admin@demo.my | set via `ADMIN_PASSWORD` in `.env` (never committed) |
| Parent | parent1@demo.my | `parent1234` |
| Parent | parent2@demo.my | `parent1234` |
| Organiser | org1@demo.my (and org2–org4) | `organiser1234` |

Children log in with nickname + 4-digit PIN only (no email, no real name — PDPA 2010).

## How to run

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (source .venv/bin/activate on macOS/Linux)
pip install -r requirements.txt
copy .env.example .env          # set SECRET_KEY and ADMIN_PASSWORD
uvicorn app.main:app --reload   # SQLite ./data.db; seed runs automatically on first start
```

For production set `DATABASE_URL=postgresql://...` (Railway Postgres) — the app rewrites the
scheme for SQLAlchemy and listens on `$PORT`.

## Real events

22 curated December 2026 activities in `app/data/real_events.json`, loaded on startup (never
duplicated, never overwritten). Admins can add more from a link (Eventbrite API, Event JSON-LD,
Open Graph fallback, with SSRF and robots.txt guards).

Each shows a **Real event** pill and its **Source** link: Hi-Five doesn't take bookings or
payments; parents confirm details and book with the organiser.

Ended events are hidden from search, the map and the home page automatically.

## Stack

- Python 3.11, FastAPI, Jinja2 templates, vanilla JS + CSS (no build step)
- SQLAlchemy 2 (SQLite locally, Postgres in production)
- Pillow (photos resized to 1200 px, EXIF stripped, stored as bytes in the DB)
- Leaflet + OpenStreetMap tiles (loaded only on "Show map")
- Deployed on Railway, auto-deploy from GitHub

## Credits

Demo data is fictional. Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright)
contributors. Fonts: system fonts; kids' pages prefer Nunito if installed locally
(SIL Open Font License — not bundled; if you self-host it in `app/static/fonts/`,
credit Vernon Adams and add its OFL copy there).

Real event details are short summaries of each organiser's public page and link back to it;
names and trademarks belong to their owners. Built with ILMUcode for ILMUcode: Jom Bina.
