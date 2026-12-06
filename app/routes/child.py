"""Kids' area: pixel town home, Superpower Adventure, Treasure Path game, My Home."""
import json
import os
import random

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import desc, func, select

from ..db import (Award, Event, GameQuestion, Letter, Request as Req, User, get_db)
from ..guards import require_child
from ..i18n import lang_for
from ..web import render

router = APIRouter()

SUPERPOWERS = ["builder", "explorer", "creator", "helper", "leader", "organiser"]
STEPS_PER_RUN = 8

with open(os.path.join(os.path.dirname(__file__), "..", "data", "adventure.json"),
          encoding="utf-8") as _f:
    ADVENTURE = json.load(_f)


def _town_json() -> str:
    with open(os.path.join(os.path.dirname(__file__), "..", "static", "js", "town.json"),
              encoding="utf-8") as f:
        town = json.load(f)
    return json.dumps(town, ensure_ascii=False).replace("<", "\\u003c")


@router.get("/child")
def town(request: Request, user: User = Depends(require_child)):
    lang = lang_for(request)
    from ..i18n import LOCALES
    table = LOCALES.get(lang, LOCALES["en"])
    i18n = {k: table.get(k) or LOCALES["en"].get(k, k) for k in
            ("town_enter_hint", "town_go_in", "town_close")}
    js_v = int(os.path.getmtime(os.path.join(
        os.path.dirname(__file__), "..", "static", "js", "town.js")))
    return render(request, "kid_town.html",
                  {"town_json": _town_json(), "town_i18n": json.dumps(i18n),
                   "town_js_v": js_v})


@router.get("/child/adventure")
def adventure(request: Request, user: User = Depends(require_child)):
    return render(request, "kid_adventure.html", {"adventure": ADVENTURE})


@router.post("/child/adventure/finish")
def adventure_finish(request: Request, superpower: str = Form(...),
                     user: User = Depends(require_child), db=Depends(get_db)):
    if superpower not in SUPERPOWERS:
        raise HTTPException(status_code=403)
    user.superpower = superpower.capitalize()
    db.commit()
    return RedirectResponse("/child/adventure", status_code=303)


@router.get("/child/foryou")
def for_you(request: Request, user: User = Depends(require_child)):
    return RedirectResponse("/events?mine=1", status_code=303)


# --- Treasure Path: run state lives server-side only; answers never reach the browser ---

_runs: dict[int, dict] = {}
GEM_CHANCE, QUESTION_CHANCE = 0.45, 0.80  # else bomb


def _leaderboard(db):
    return db.scalars(select(User).where(User.role == "child")
                      .order_by(desc(User.gems), User.nickname).limit(10)).all()


def _run_state(db, user) -> dict:
    """Snapshot of the run for the template: no question ids or answers."""
    r = _runs.get(user.id)
    if not r:
        return {"active": False, "step": 0, "gems": 0, "last": None, "path": [],
                "final": False}
    if r.get("done"):
        # Run ended (bomb / wrong answer / finished): keep the result until a new run starts.
        return {"active": False, "step": r["step"], "gems": r["gems"], "last": r["done"],
                "path": r["path"], "final": False}
    return {"active": True, "step": r["step"], "gems": r["gems"], "last": r["last"],
            "path": r["path"], "final": r["step"] >= STEPS_PER_RUN}


def _wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def _apply_start(user: User) -> None:
    _runs[user.id] = {"step": 0, "gems": 0, "last": None, "q": None, "path": [], "done": None}


def _apply_door(db, user: User, door: str):
    """Shared door logic for the form and JSON routes. Returns outcome or None."""
    if door not in ("left", "right"):
        raise HTTPException(status_code=403)
    r = _runs.get(user.id)
    if not r or r.get("q") or r.get("done") or r["step"] >= STEPS_PER_RUN:
        return None
    roll = random.random()
    if roll < GEM_CHANCE:
        r["last"] = "gem"
        user.gems += 1
        r["gems"] += 1
        db.commit()
    elif roll < QUESTION_CHANCE:
        q = db.scalar(select(GameQuestion).order_by(func.random()))
        if not q:
            r["last"] = "gem"
            user.gems += 1
            r["gems"] += 1
            db.commit()
        else:
            r["q"] = q.id
            r["last"] = "question"
    else:
        r["last"] = "bomb"
        r["done"] = "bomb"
    if r.get("q") is None:
        r["path"].append(r["last"])
        r["step"] += 1
        if r["step"] >= STEPS_PER_RUN:
            r["done"] = "finished"
    return r["last"]


def _apply_answer(db, user: User, choice: str):
    """Shared answer logic for the form and JSON routes. Returns outcome or None."""
    r = _runs.get(user.id)
    if not r or not r.get("q") or r.get("done"):
        return None
    q = db.get(GameQuestion, r["q"])
    r["q"] = None
    if q and choice == q.answer:
        r["last"] = "answered"
        user.gems += 1
        r["gems"] += 1
        db.commit()
    else:
        r["last"] = "wrong"
        r["done"] = "wrong"
        return "wrong"
    r["path"].append("gem")
    r["step"] += 1
    if r["step"] >= STEPS_PER_RUN:
        r["done"] = "finished"
    return r["last"]


def _rank(db, user: User) -> int:
    better = db.scalar(select(func.count(User.id)).where(
        User.role == "child", User.gems > user.gems)) or 0
    return better + 1


def _json_state(db, user: User, lang: str, outcome=None) -> dict:
    """Cheat-proof run snapshot for the pixel UI: no ids, no answers."""
    r = _runs.get(user.id)
    question = None
    step, gems, path, active = 0, 0, [], False
    if r:
        step, gems, path = r["step"], r["gems"], r["path"]
        active = not r.get("done") and r["step"] < STEPS_PER_RUN
        if r.get("q"):
            q = db.get(GameQuestion, r["q"])
            if q:
                question = {"text": q.text_en if lang == "en" else q.text_ms,
                            "a": q.choice_a_en if lang == "en" else q.choice_a_ms,
                            "b": q.choice_b_en if lang == "en" else q.choice_b_ms}
        if outcome is None and r.get("done"):
            outcome = r["done"]
    leaders = [{"nickname": c.nickname, "gems": c.gems, "you": c.id == user.id}
               for c in _leaderboard(db) if c.gems > 0]
    return {"active": active, "step": step, "max_steps": STEPS_PER_RUN, "gems": gems,
            "outcome": outcome, "path": path, "question": question,
            "total_gems": user.gems, "rank": _rank(db, user), "leaderboard": leaders}


@router.get("/child/game")
def game(request: Request, user: User = Depends(require_child), db=Depends(get_db)):
    lang = lang_for(request)
    r = _runs.get(user.id)
    q = db.get(GameQuestion, r["q"]) if r and r.get("q") else None
    js_v = int(os.path.getmtime(os.path.join(
        os.path.dirname(__file__), "..", "static", "js", "game.js")))
    return render(request, "kid_game.html", {
        "state": _run_state(db, user), "q": q,
        "leaderboard": [c for c in _leaderboard(db) if c.gems > 0],
        "max_steps": STEPS_PER_RUN, "game_i18n": _game_i18n(lang), "game_js_v": js_v})


@router.get("/child/game/state")
def game_state(request: Request, user: User = Depends(require_child), db=Depends(get_db)):
    return _json_state(db, user, lang_for(request))


@router.post("/child/game/start")
def game_start(request: Request, user: User = Depends(require_child), db=Depends(get_db)):
    _apply_start(user)
    if _wants_json(request):
        return _json_state(db, user, lang_for(request))
    return RedirectResponse("/child/game", status_code=303)


@router.post("/child/game/door")
def game_door(request: Request, door: str = Form(...),
              user: User = Depends(require_child), db=Depends(get_db)):
    outcome = _apply_door(db, user, door)
    if _wants_json(request):
        return _json_state(db, user, lang_for(request), outcome=outcome)
    return RedirectResponse("/child/game", status_code=303)


@router.post("/child/game/answer")
def game_answer(request: Request, choice: str = Form(...),
                user: User = Depends(require_child), db=Depends(get_db)):
    outcome = _apply_answer(db, user, choice)
    if _wants_json(request):
        return _json_state(db, user, lang_for(request), outcome=outcome)
    return RedirectResponse("/child/game", status_code=303)


GAME_I18N_KEYS = ["choose_door", "your_gems", "step", "found_gem", "found_question",
                  "answered_right", "answered_wrong", "found_bomb", "run_finished",
                  "made_it_all", "your_rank", "play_again", "start_adventure",
                  "choose_hero", "mute", "unmute", "be_first_explorer", "run_over"]


def _game_i18n(lang: str) -> str:
    from ..i18n import LOCALES
    table = LOCALES.get(lang, LOCALES["en"])
    data = {k: table.get(k) or LOCALES["en"][k] for k in GAME_I18N_KEYS}
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


# --- My Home ---

@router.get("/child/home")
def my_home(request: Request, user: User = Depends(require_child), db=Depends(get_db)):
    approved_events = db.scalars(
        select(Event).join(Req, Req.event_id == Event.id)
        .where(Req.child_id == user.id, Req.status == "approved")
        .order_by(Event.start_at)).all()
    letters = db.scalars(select(Letter).where(Letter.to_user_id == user.id)
                         .order_by(desc(Letter.created_at))).all()
    awards = db.scalars(select(Award).where(Award.child_id == user.id)
                        .order_by(desc(Award.created_at))).all()
    return render(request, "kid_home.html", {
        "approved_events": approved_events, "letters": letters, "awards": awards,
        "unread": sum(1 for l in letters if not l.read)})


@router.post("/child/letters/{letter_id}/read")
def mark_read(letter_id: int, user: User = Depends(require_child), db=Depends(get_db)):
    letter = db.get(Letter, letter_id)
    if not letter or letter.to_user_id != user.id:
        raise HTTPException(status_code=404)
    letter.read = True
    db.commit()
    return RedirectResponse("/child/home", status_code=303)


@router.get("/child/leaderboard")
def leaderboard(request: Request, user: User = Depends(require_child), db=Depends(get_db)):
    return render(request, "kid_leaderboard.html", {"leaders": _leaderboard(db)})
