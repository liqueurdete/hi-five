# Hi-Five Malaysia 🐯

A web app that helps young people under 18 in Malaysia find courses, workshops and events
(STEM, coding, sports, arts, library programmes). Parents create their children's accounts and
approve every event request; children explore a pixel town, find their superpower, play a quiz
game for gems and ask their parent to join events; organisers publish events and give awards;
admins moderate reviews and keyword-flag unsafe listings.

**Real User:** a parent we know with children aged 6–12. **Their problem:** they can't find
affordable weekend STEM and coding activities near home in one place, and they want to approve
everything their children sign up for.

## Live URL

https://hi-five-production-8f849c43.up.railway.app

## Demo logins

All demo data is fictional ("Demo" organisers/events). Children `aiman`, `mei`, `ravi` log in
with nickname + PIN `1234`.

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
credit Vernon Adams and add its OFL copy there). Built with ILMUcode for ILMUcode: Jom Bina.
