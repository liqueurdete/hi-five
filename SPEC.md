# Hi-Five Malaysia — Build Spec

> Single source of truth for the coding agent. Read this file once per session. Build only what the
> current phase asks for.

## 1. What it is
A web app that helps young people under 18 in Malaysia find courses, workshops and events (STEM,
coding, sports, arts, library programmes). Three groups use it:
- **Parents** create their children's accounts and approve every event request.
- **Children** explore a small pixel town, discover their "superpower" with a quiz adventure, search
  events, press **Ask my parent**, and play a quiz game to earn gems.
- **Organisers** (tuition centres, clubs, libraries, community halls) publish events with photos and
  give awards when a child completes an event.
- **Admin** approves organisers, moderates reviews and keyword-flags unsafe listings.

**Real User:** a parent we know with children aged 6–12. **Their problem:** they can't find
affordable weekend STEM and coding activities near home in one place, and they want to approve
everything their children sign up for. Every design decision should serve this person first: fast
search by area, price (free/low RM) and date, and a simple approve/decline flow for the parent.

## 2. Hard rules (competition + law)
1. Build from scratch in this repo. Do not copy code from other projects.
2. Languages: **English and Bahasa Melayu** only (toggle in header, EN default). All UI strings in
   `i18n/en.json` and `i18n/ms.json`.
3. Malaysia's PDPA 2010: collect only what is needed. **Never** collect IC/MyKad numbers, health,
   religion, race, financial or bank data, home address, phone number or photos of children.
   Children have a **nickname + 4-digit PIN** only (no email, no real name, no birth date — only an
   age band: 6–9, 10–12, 13–17). Parents: email, password, display name, state.
4. Parent must tick a consent box (PDPA notice + terms, versioned) at sign-up; store version + time.
   Pages `/privacy` and `/terms` written for Malaysia (PDPA 2010), short and plain.
5. Demo organisers and events are **fictional** and labelled "Demo". No real company names, logos
   or trademarks. Credit third-party libraries and map data (OpenStreetMap) in the footer.
6. No secrets in the repo. Use `.env` (git-ignored) + `.env.example`.
7. Passwords and PINs hashed (`passlib[bcrypt]` or `hashlib.pbkdf2_hmac` + salt). Sessions in a
   signed HttpOnly cookie, 8 h. Lock 1 minute after 5 wrong logins per account.
8. Role checks on every route: a child sees only itself, a parent only their children, an organiser
   only its own events and participants.

## 3. Tech stack (keep it small)
- **Python 3.11, FastAPI, Jinja2 templates, vanilla JS + CSS.** No frontend framework, no build step.
- **SQLAlchemy 2** with `DATABASE_URL`: SQLite file locally, Postgres in production.
- Photos: resize with Pillow to max 1200 px, JPEG ~80 %, strip EXIF, store **bytes in the DB**
  (keeps redeploys and backups simple). Serve via `/photo/{id}`.
- Map: Leaflet (CDN) + OpenStreetMap tiles, loaded only when the user clicks "Show map".
- Deploy: **Railway**, auto-deployed from the GitHub repo on every push, with the **Railway Postgres**
  plugin. Railway sets `DATABASE_URL` (as `postgresql://...`) and `PORT`; db.py must rewrite the
  scheme to `postgresql+psycopg://`. Start command in `railway.json` (and a `Procfile` fallback):
  `uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Health check path `/health`.
  On startup, if the database has no users, run the seed automatically (so a fresh deploy is never empty).
  Must also run locally with `uvicorn app.main:app --reload` (SQLite when `DATABASE_URL` is unset).
- One app, one process. Suggested layout:
  ```
  app/main.py  app/db.py  app/models.py  app/auth.py  app/i18n.py  app/seed.py
  app/routes/{public,parent,child,organiser,admin,events,games}.py
  app/templates/...  app/static/{css,js,img}/  i18n/{en,ms}.json  railway.json  Procfile
  ```
- Dependencies (only these unless a phase needs more): fastapi, uvicorn, jinja2, sqlalchemy,
  psycopg[binary], python-multipart, itsdangerous, pillow, passlib[bcrypt].

## 4. Data model (minimum)
User(id, role[parent|child|organiser|admin], email?, nickname?, password_hash, display_name, state?,
age_band?, parent_id?, approved bool, consent_version?, consent_at?, gems int, points int,
superpower?, created_at, failed_logins, locked_until)
Event(id, organiser_id, title, description, topic[stem|coding|sports|arts|reading|other],
age_band, price_rm (0 = free), start_at, end_at, venue_name, state, district, lat, lng, mode[onsite|online],
status[draft|published|flagged], created_at)
Photo(id, event_id, data bytes, mime)
Request(id, child_id, event_id, status[pending|approved|declined], created_at, decided_at)
Letter(id, to_user_id, title, body, read bool, created_at)         -- mailbox
Award(id, child_id, event_id, title, points, created_at)           -- learning passport
Review(id, event_id, parent_id, stars 1-5, text, status[visible|hidden])
KeywordFilter(id, word)
Feedback(id, user_id?, role, text, created_at)                      -- in-app "Tell us" form

## 5. Malaysian context
- States/FT list with centre lat/lng: Johor, Kedah, Kelantan, Melaka, Negeri Sembilan, Pahang,
  Perak, Perlis, Pulau Pinang, Sabah, Sarawak, Selangor, Terengganu, WP Kuala Lumpur, WP Labuan,
  WP Putrajaya. Store in `app/data/states.json`.
- Money in **RM**, dates **DD/MM/YYYY**, time zone **Asia/Kuala_Lumpur (MYT)**.
- Pixel-town buildings: 🧭 Info Point (Superpower Adventure), 🔬 Science Centre, 📚 Library,
  ⚽ Sports Complex, 🎪 Event Plaza (all events), 🎮 Game Room, 🏡 My Home, 📮 Mailbox.
  Decor: shophouses, palm trees, a pasar malam stall, a mamak stall. Mascot: a friendly tiger cub
  named **Harimau Hi-Five**.

## 6. Features by role (acceptance = the bullet works end to end)
**Public:** home page (what it is, big Log in button, EN/BM), event search (text, topic, state,
free only, date, age band), event detail with photos, map view, `/privacy`, `/terms`.

**Parent:** sign up with consent → add child (nickname, PIN, age band) → see children →
🔔 badge with pending requests → approve/decline (child gets a Letter) → child's passport
(awards, points, superpower) → leave a review after an approved event.

**Child:** login with nickname + PIN → pixel town (canvas, tile grid ~20×14, arrow keys/WASD to
walk, Enter at a door to open that page; also a clickable building list for touch/accessibility).
- Superpower Adventure: 10 two-choice questions (RIASEC-style), mascot speaks each line (Web Speech
  API, optional), back button, reveals one of 6 superpowers: Builder, Explorer, Creator, Helper,
  Leader, Organiser. Saved on the child.
- For You: the same search tools as public, plus "match my superpower" filter. No AI recommendations.
- Ask my parent: on an event → creates Request → parent sees it.
- Game Room "Treasure Path": choose left or right door; each step gives 💎 gem, ❓ question or 💣 bomb.
  Questions are server-side (answers never sent to the browser). Wrong answer or bomb ends the run;
  gems collected are kept. Leaderboard shows nicknames only.
- My Home: approved events, awards (passport), gem count, mailbox letters.

**Organiser:** sign up → waits for admin approval → create/edit event (cannot publish without ≥1
photo) → participants list (children with approved requests, nickname only) → mark complete + give
award and points.

**Admin:** totals (parents, children, organisers, events, requests, feedback), approve organisers,
hide/show reviews, keyword filters (events containing a word are set to `flagged` and hidden),
feedback inbox.

## 7. Seed data (`python -m app.seed`, idempotent, wipes and recreates)
- admin@demo.my / see `.env` ADMIN_PASSWORD
- 2 parents (parent1@demo.my, parent2@demo.my), 3 children (aiman, mei, ravi; PIN 1234)
- 4 approved organisers + 1 waiting, all named "Demo …" (e.g. "Demo Robotics Club KL")
- 16 events across KL, Selangor, Pulau Pinang, Johor, Sarawak, Sabah, mixed topics/prices, each with
  1 generated placeholder image (Pillow: coloured background + topic emoji/text, no external images)
- 2 pending requests, 3 reviews, 12 game questions (EN + BM), keyword filter "judi"

## 8. Look and feel
Bright, friendly, made for laptop and phone (works at 360 px wide). Adults' pages: clean formal sans
font. Kids' pages: rounded playful font, big buttons. Colours inspired by the Malaysian flag (navy,
red, yellow) on white. Self-host fonts or use system fonts. Accessible: labels, alt text, contrast,
keyboard use.

## 9. Definition of done (for the submission)
- Live URL works; seed loaded; every flow in §6 works on phone and laptop.
- README: what it is, Real User + problem, how to run, demo logins, stack, credits, "Built with
  ILMUcode for ILMUcode: Jom Bina".
- No secrets committed; meaningful commits after every phase.
