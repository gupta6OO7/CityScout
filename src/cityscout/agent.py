"""The agent: understand -> retrieve (<-> clarify) -> answer, as a LangGraph flow with a Postgres checkpointer.

    ask(thread_id, message) -> {answer, places, question?, options?, plan, debug}

A follow-up on the same thread sees the previous plan and results. When a place name is ambiguous or
unknown the graph pauses with `interrupt`; the next message on that thread resumes it.
"""
import functools
import json
import re
from datetime import date, datetime, timedelta
from typing import Literal, TypedDict
from zoneinfo import ZoneInfo

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from psycopg import Connection
from psycopg.rows import dict_row
from pydantic import BaseModel, field_validator

from . import db, llm
from .plan import ATTRS, DAYS, Ambiguous, Area, Near, OpenAt, QueryPlan, resolve_where
from .retrieve import retrieve as retrieve_places
from .trace import lf, session

CITY = "berlin"
TOP = 6
DOC_CHARS = 200      # slice of each place's searchable text given to the answer step
PLAN_CACHE = True    # answers cached by plan_key(); evals switch it off to measure the other levers alone
CATEGORIES = Literal["cafe", "restaurant", "bar", "pub", "fast_food", "biergarten", "ice_cream", "nightclub",
                     "food_court", "bakery"]
Attr = Literal["wifi", "outdoor_seating", "vegan", "vegetarian", "wheelchair"]
ATTR_LABEL = {"wifi": "Wi-Fi", "outdoor_seating": "outdoor seating", "vegan": "vegan options",
              "vegetarian": "vegetarian options", "wheelchair": "wheelchair access"}

# ---------------------------------------------------------------- relative times (resolved in code)

PERIODS = {"breakfast": "09:00", "brunch": "11:00", "lunch": "12:30", "afternoon": "15:00",
           "dinner": "19:00", "tonight": "20:00", "late": "23:00"}


class When(BaseModel):
    day: Literal["today", "tomorrow", "Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
    time: str   # "now", "HH:MM" or a period name

    @field_validator("time")
    @classmethod
    def _time(cls, v):
        v = v.strip().lower()
        if v == "now" or v in PERIODS or re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            return v
        raise ValueError(f"time must be now, HH:MM or one of {sorted(PERIODS)}")


def resolve_when(when, now):
    """When + local datetime -> OpenAt. 'now' rounds down to the quarter hour."""
    if when is None:
        return None
    if when.day == "today":
        day = DAYS[now.weekday()]
    elif when.day == "tomorrow":
        day = DAYS[(now.weekday() + 1) % 7]
    else:
        day = when.day
    if when.time == "now":
        return OpenAt(day=DAYS[now.weekday()], time=f"{now.hour:02d}:{now.minute // 15 * 15:02d}")
    return OpenAt(day=day, time=PERIODS.get(when.time, when.time))


# ---------------------------------------------------------------- understand

class Understood(BaseModel):
    area: str | None = None
    near: str | None = None
    radius_m: int | None = None
    categories: list[CATEGORIES] = []
    when: When | None = None
    must_have: list[Attr] = []
    soft: str | None = None
    soft_kind: Literal["name", "dish", "vibe"] | None = None
    language: str = "en"


@functools.cache
def understand_system():
    """The same for every call (stable prefix for implicit caching): nothing per turn goes in here."""
    with db.connect() as conn:
        rows = conn.execute("SELECT DISTINCT name FROM areas WHERE city = %s ORDER BY name", (CITY,)).fetchall()
    areas = ", ".join(r[0] for r in rows)
    return f"""You turn a question about places to eat and drink in {db.load_city(CITY)['name']} into a search plan (JSON).

Fields:
- area: a neighborhood or district name, exactly as in the list below. Use it when the user names one.
- near: a station, square, street, Kiez name (e.g. Wrangelkiez, Graefekiez) or landmark, written as the user wrote it but in its base (nominative) form: "am Schlesischen Tor" = Schlesisches Tor, "vom Hermannplatz" = Hermannplatz. Write nicknames out: Kotti = Kottbusser Tor, Schlesi = Schlesisches Tor, Alex = Alexanderplatz, Görli = Görlitzer Bahnhof, Hbf = Hauptbahnhof, Zoo = Zoologischer Garten, Ku'damm = Kurfürstendamm, Warschauer = Warschauer Straße. Use near OR area, never both. Leave both empty if no place is given and there is no previous plan.
- radius_m: only with near. Default 800. "right next to"/"very close" = 300, "walking distance" = 800, "around"/"area" = 1000.
- categories: any of cafe, restaurant, bar, pub, fast_food, biergarten, ice_cream, nightclub, food_court, bakery. Empty if not implied. "coffee" = cafe; "drinks"/"cocktails" = bar; "beer garden" = biergarten; "Imbiss"/"takeaway"/"döner" = fast_food and restaurant; "brunch"/"breakfast" = cafe and restaurant; "dinner"/"lunch" = restaurant (unless a category is named).
  A dish or cuisine alone ("pizza", "pho", "dumplings", "Thai food", "sushi") sets no category, because cafés, bars and snack bars serve dishes too; add restaurant only if the user says restaurant, dinner or lunch. Only "Imbiss"/"takeaway"/"döner"/"snack bar" add fast_food.
- when: only if the user asks about a time. day = today | tomorrow | Mo Tu We Th Fr Sa Su. time = now | HH:MM (24h) | one of: breakfast (09:00), brunch (11:00), lunch (12:30), afternoon (15:00), dinner (19:00), tonight (20:00), late (23:00).
  "open now"/"right now"/"jetzt" = today now. "tonight"/"heute Abend" = today tonight. "Sunday brunch" = Su brunch. "at 22:30" = today 22:30. "still open at 10pm" = today 22:00. A weekday with no time ("on Sunday") = that day, afternoon.
- must_have: any of wifi, outdoor_seating, vegan, vegetarian, wheelchair, only when asked for. "work on laptop"/"WLAN" = wifi. "terrace"/"sit outside"/"draußen" = outdoor_seating. "step-free"/"barrierefrei" = wheelchair.
- soft: the remaining wish in a few words that is not covered above: a dish or cuisine ("ramen", "vietnamese", "Döner"), a place name ("Café Einstein"), or a mood ("quiet", "cozy"). Keep the user's wording and language. Empty if nothing is left. Do not repeat the category ("café" alone is not soft text).
- soft_kind: name if soft is a place name; dish if a dish, food or cuisine; vibe if a mood or atmosphere. Empty if soft is empty.
- language: ISO 639-1 code of the language the question is written in ("en", "de", ...), judged by its ordinary words, not by place or dish names: "Ramen am Kottbusser Tor" = de, "Döner near Kotti" = en. In a follow-up, the language of the new message.

Follow-ups: when a previous plan is given, the question may edit it. Return the full new plan: keep every field the user did not change. "closer"/"something nearer" = same near with a smaller radius (halve it, minimum 300); if the previous plan used an area, keep it. "with outdoor seating" = add a must-have. "what about Friday?" = change the day only. A completely new question replaces the plan.

Known areas: {areas}."""


def understand_prompt(question, prev_plan, prev_places, now):
    parts = [f"Current local time: {DAYS[now.weekday()]} {now:%Y-%m-%d %H:%M}."]
    if prev_plan:
        parts.append("Previous plan: " + json.dumps(prev_plan, ensure_ascii=False))
        if prev_places:
            parts.append("Previous results: " + "; ".join(
                p["name"] + (f" ({p['dist_m']} m)" if p.get("dist_m") is not None else "") for p in prev_places))
    parts.append(f"Question: {question}")
    return "\n".join(parts)


def to_plan(u: Understood, now, prev_plan, strict=True):
    """Understood -> QueryPlan dict, or None if no place was given. Raises ValueError if invalid.
    strict=False keeps `near` when both area and near are set (last resort after escalation)."""
    if u.area and u.near:
        if strict:
            raise ValueError("both area and near")
        u = u.model_copy(update={"area": None})
    if not (u.area or u.near):
        return None
    if u.area:
        where = Area(area=u.area)
    else:
        where = Near(near=u.near, radius_m=u.radius_m or 800)
        prev = (prev_plan or {}).get("where", {})
        if prev.get("near", "").lower() == u.near.lower() and prev.get("anchor_id"):
            where.anchor_id = prev["anchor_id"]   # keep the user's earlier pick
    soft = (u.soft or "").strip() or None
    plan = QueryPlan(where=where, categories=u.categories, open_at=resolve_when(u.when, now),
                     must_have=list(dict.fromkeys(u.must_have)), soft=soft,
                     soft_kind=(u.soft_kind or "dish") if soft else "dish")
    return plan.model_dump(exclude_none=True)


# ---------------------------------------------------------------- answer and claim check

class AttrClaim(BaseModel):
    attribute: Attr
    value: Literal["yes", "unknown"]


class PlaceAnswer(BaseModel):
    place_id: str
    sentence: str
    open: Literal["confirmed", "unknown"] | None = None   # open at the asked time
    attributes: list[AttrClaim] = []
    cuisine: list[str] = []


class Answer(BaseModel):
    intro: str
    places: list[PlaceAnswer]


ANSWER_SYSTEM = """You write a short answer about places to eat and drink, using only the records given.

Return: intro = one neutral line saying what was searched (e.g. "Cafés in Kreuzberg for working on a laptop:"); it must not claim that places are open or have a feature. places = one entry per record, in the given order, each with:
- place_id: copied exactly from the record.
- sentence: one short sentence on why it fits: what kind of place it is, its cuisine, how it matches the wish. Do not repeat the name or address (they are shown next to it). Only facts from the record.
- open: if the request has a time, "confirmed" when the record says open_at_time: yes, else "unknown". Leave empty if the request has no time.
- attributes: one entry per requested must-have, with the record's value (yes or unknown).
- cuisine: cuisines you mention, copied from the record's cuisine list; empty if you mention none.

Rules: never call a place open, or say it has a feature, unless the record says yes. An unknown value must be said as unknown, e.g. "Wi-Fi not confirmed", "hours not confirmed". Do not mention opening hours you are not given. Write intro and sentences in the answer language given in the request."""

KEYWORDS = {"open": r"\bopen\b(?!-)|geöffnet",
            "wifi": r"wi-?fi|wlan|internet", "outdoor_seating": r"outdoor|terrace|outside|patio|draußen|terrasse",
            "vegan": r"\bvegan", "vegetarian": r"vegetarian|veggie|vegetarisch",
            "wheelchair": r"wheelchair|accessible|step-free|barrierefrei|rollstuhl"}
HEDGE = r"not confirmed|unconfirmed|unknown|not listed|no info|not known|may |might |check|unclear|nicht bestätigt|unbekannt"


def facts(rec, plan):
    """What the record says about each claimable fact: yes / no / unknown."""
    out = {a: rec[a] for a in ATTRS}
    out["open"] = rec["open_at_time"] if plan.get("open_at") else None
    return out


def claim_check(ans: Answer, plan: dict, records: dict):
    """List of errors; empty if every claim matches the records."""
    errs = []
    if not ans.places:
        errs.append("no places in the answer")
    seen = set()
    for p in ans.places:
        rec = records.get(p.place_id)
        if rec is None:
            errs.append(f"{p.place_id}: not one of the given records")
            continue
        if p.place_id in seen:
            errs.append(f"{p.place_id}: listed twice")
        seen.add(p.place_id)
        f = facts(rec, plan)
        if plan.get("open_at"):
            want = "confirmed" if f["open"] == "yes" else "unknown"
            if p.open != want:
                errs.append(f"{p.place_id}: open must be {want!r} (record: {f['open']})")
        claimed = {c.attribute: c.value for c in p.attributes}
        for a, v in claimed.items():
            if v != f[a]:
                errs.append(f"{p.place_id}: {a} claimed {v!r} but record says {f[a]!r}")
        for a in plan.get("must_have", []):
            if a not in claimed:
                errs.append(f"{p.place_id}: must state {a} ({f[a]})")
        known = {c.lower() for c in rec["cuisine"]} | {rec["category"]}
        for c in p.cuisine:
            if c.lower().strip().replace(" ", "_") not in known:
                errs.append(f"{p.place_id}: cuisine {c!r} not in record {sorted(known)}")
        text = p.sentence.lower()
        for key, pat in KEYWORDS.items():
            # Anything but a recorded yes (unknown, no, or a time that wasn't asked) must not be claimed.
            if f.get(key) != "yes" and re.search(pat, text) and not re.search(HEDGE, text):
                errs.append(f"{p.place_id}: sentence implies {key} but the record does not confirm it "
                            f"({f.get(key) or 'not given'}); remove it or say it is not confirmed")
    return errs


def answer_prompt(question, plan, records, errors=None, lang="en"):
    lines = [f"Question: {question}", f"Answer language: {lang}", "Request: " + json.dumps(plan, ensure_ascii=False),
             "Records:"]
    for rec in records.values():
        r = {"place_id": rec["id"], "name": rec["name"], "category": rec["category"], "cuisine": rec["cuisine"],
             "text": (rec.get("doc") or "")[:DOC_CHARS]}   # the searchable text, so the sentence can say why it fits
        if rec["dist_m"] is not None:
            r["distance_m"] = rec["dist_m"]
        if plan.get("open_at"):
            r["open_at_time"] = rec["open_at_time"]
        for a in plan.get("must_have", []):
            r[a] = rec[a]
        lines.append(json.dumps(r, ensure_ascii=False))
    if errors:
        lines.append("Your previous answer failed these checks; fix them:\n- " + "\n- ".join(errors))
    return "\n".join(lines)


def labels(rec, plan, today):
    out = []
    if plan.get("open_at"):
        o = plan["open_at"]
        out.append(f"open {o['day']} {o['time']}" if rec["open_at_time"] == "yes" else "hours not confirmed")
    for a in plan.get("must_have", []):
        out.append(ATTR_LABEL[a] if rec[a] == "yes" else f"{ATTR_LABEL[a]} not confirmed")
    if rec["fresh_date"] and rec["hours_state"] == "ok" and rec["fresh_date"] < today.replace(year=today.year - 3).isoformat():
        out.append(f"hours last checked {rec['fresh_date'][:4]}")
    return out


def summary(records, plan, today):
    n = len(records)
    bits = []
    if plan.get("open_at"):
        o = plan["open_at"]
        bits.append(f"open {o['day']} {o['time']} confirmed for {sum(r['open_at_time'] == 'yes' for r in records)} of {n}")
    for a in plan.get("must_have", []):
        bits.append(f"{ATTR_LABEL[a]} confirmed for {sum(r[a] == 'yes' for r in records)} of {n}")
    stale = sum(1 for r in records if any(l.startswith("hours last checked") for l in labels(r, plan, today)))
    if stale:
        bits.append(f"{stale} with hours last checked over 3 years ago")
    return (bits[0][0].upper() + "; ".join(bits)[1:] + ".") if bits else ""


def _where(rec):
    bits = [rec["address"]] if rec["address"] else []
    if rec["dist_m"] is not None:
        bits.append(f"{rec['dist_m']} m")
    return f" ({', '.join(bits)})" if bits else ""


def template_answer(records, plan, today):
    return "Here is what I found:\n" + "\n".join(
        f"- **{r['name'] or 'Unnamed'}** ({r['category'].replace('_', ' ')}"
        + (", " + ", ".join(r["cuisine"][:3]) if r["cuisine"] else "") + ")"
        + (" — " + ", ".join(labels(r, plan, today)) if labels(r, plan, today) else "")
        for r in records)


# ---------------------------------------------------------------- data helpers

def fetch_records(conn, ids, plan, dists):
    bit = OpenAt(**plan["open_at"]).bit() if plan.get("open_at") else None
    rows = conn.execute(
        """SELECT osm_type || osm_id AS id, name, category, cuisine, wifi, outdoor_seating, vegan, vegetarian,
                  wheelchair, hours_state, fresh_date, address, opening_hours, doc, ST_Y(geom) AS lat, ST_X(geom) AS lon,
                  CASE WHEN %(bit)s::int IS NULL OR hours_state IS DISTINCT FROM 'ok' THEN 'unknown'
                       WHEN get_bit(open_bits, %(bit)s::int) = 1 THEN 'yes' ELSE 'no' END AS open_at_time
           FROM places WHERE osm_type || osm_id = ANY(%(ids)s)""", {"ids": ids, "bit": bit}).fetchall()
    cols = ["id", "name", "category", "cuisine", *ATTRS, "hours_state", "fresh_date", "address", "opening_hours",
            "doc", "lat", "lon", "open_at_time"]
    by_id = {r[0]: dict(zip(cols, r)) for r in rows}
    out = {}
    for pid in ids:
        rec = by_id[pid]
        rec["dist_m"] = dists.get(pid)
        rec["fresh_date"] = rec["fresh_date"].isoformat() if rec["fresh_date"] else None   # checkpoint-friendly
        out[pid] = rec
    return out


def suggestions(conn, name):
    """Closest area / anchor names for an unknown place name (trigram similarity)."""
    rows = conn.execute(
        """SELECT kind, name, s FROM (
             SELECT DISTINCT ON (name) 'area' AS kind, name, similarity(name, %(n)s) AS s FROM areas WHERE city = %(c)s
             UNION ALL
             SELECT DISTINCT ON (display_name) 'near', display_name, similarity(display_name, %(n)s) FROM anchors
             WHERE city = %(c)s) x
           WHERE s > 0.3 ORDER BY s DESC LIMIT 5""", {"n": name, "c": CITY}).fetchall()
    return [{"label": n, "where": {"area": n} if k == "area" else {"near": n}} for k, n, _ in rows]


def clash_note(conn, plan, label):
    """'Neukölln' is both a district and a neighborhood: we use the neighborhood and say so."""
    if "area" not in plan["where"] or not label.endswith("(neighborhood)"):
        return None
    name = label.rsplit(" (", 1)[0]
    has_district = conn.execute("SELECT 1 FROM areas WHERE city = %s AND name = %s AND level = 9",
                                (CITY, name)).fetchone()
    return (f"I searched the neighborhood {name}; the district of the same name is larger." if has_district else None)


# ---------------------------------------------------------------- plan cache

def plan_key(plan, where, lang, now):
    """Cache key: the plan after resolve_where (so "Kotti" and "Kottbusser Tor" share it), the answer language
    and the 15-minute slot of `now` (so "open now" and the stale-hours labels stay correct)."""
    soft = " ".join((plan.get("soft") or "").casefold().split()) or None
    return json.dumps({
        "where": [where.kind, where.id, where.radius_m],
        "categories": sorted(set(plan.get("categories", []))),
        "must_have": sorted(set(plan.get("must_have", []))),
        "open_at": plan.get("open_at"),
        "soft": soft,
        "soft_kind": plan.get("soft_kind") if soft else None,
        "lang": (lang or "en").strip().casefold()[:2],
        "slot": f"{now:%Y-%m-%d} {now.hour:02d}:{now.minute // 15 * 15:02d}",
    }, sort_keys=True, ensure_ascii=False)


def cache_get(conn, key):
    row = conn.execute("SELECT answer, places FROM plan_cache WHERE key = %s", (key,)).fetchone()
    return (row[0], row[1]) if row else None


def cache_put(conn, key, answer_text, places):
    conn.execute("INSERT INTO plan_cache (key, answer, places) VALUES (%s, %s, %s) ON CONFLICT (key) DO NOTHING",
                 (key, answer_text, json.dumps(places, ensure_ascii=False)))


def clear_plan_cache():
    with db.connect() as conn:
        conn.execute("DELETE FROM plan_cache")


# ---------------------------------------------------------------- graph

class State(TypedDict, total=False):
    question: str
    now: str                 # ISO local datetime of this turn
    plan: dict | None        # QueryPlan as dict (kept across turns for follow-ups)
    places: list[dict]       # last results (kept across turns)
    clarify: dict | None     # {question, options: [{label, where}]} when retrieve can't resolve where
    lang: str                # answer language from understand (part of the plan cache key)
    cached: bool             # this turn's answer came from the plan cache
    note: str | None
    answer: str
    debug: dict


def traced(fn):
    @functools.wraps(fn)
    def wrapper(state):
        with lf().start_as_current_observation(name=fn.__name__, as_type="span", input=_brief(state)) as span:
            out = fn(state)
            span.update(output=_brief(out) if isinstance(out, dict) else None)
            return out
    return wrapper


def _brief(d):
    return {k: d[k] for k in ("question", "plan", "clarify", "note", "answer") if k in d}


def _conn():
    return _graph()[1]


def _now(state):
    return datetime.fromisoformat(state["now"])


@traced
def understand(state: State):
    prev = state.get("plan")
    u, escalated = llm.structured("understand", understand_system(),
                                  understand_prompt(state["question"], prev, state.get("places"), _now(state)),
                                  Understood)
    try:
        plan = to_plan(u, _now(state), prev)
    except ValueError:
        u, escalated = llm._call("understand.heavy", llm.HEAVY, understand_system(),
                                 understand_prompt(state["question"], prev, state.get("places"), _now(state)),
                                 Understood), True
        plan = to_plan(u, _now(state), prev, strict=False)
    dbg = {**state.get("debug", {}), "understand_escalated": escalated}
    if plan is None:
        # No place given and nothing to inherit: ask where.
        return {"plan": None, "debug": dbg, "lang": u.language,
                "clarify": {"question": f"Where in {db.load_city(CITY)['name']} should I look? (a neighborhood, station or street)",
                            "options": []}}
    return {"plan": plan, "clarify": None, "debug": dbg, "lang": u.language}


@traced
def retrieve(state: State):
    if state.get("clarify"):
        return {}
    plan = state["plan"]
    dbg = dict(state.get("debug", {}))
    conn = _conn()
    qp = QueryPlan.model_validate(plan)
    try:
        where = resolve_where(conn, CITY, qp.where)
    except Ambiguous as e:
        return {"clarify": {"question": f"Which {qp.where.near} do you mean?",
                            "options": [{"label": c.label, "where": {"near": qp.where.near, "anchor_id": c.anchor_id}}
                                        for c in e.candidates]}}
    except LookupError:
        name = getattr(qp.where, "area", None) or qp.where.near
        opts = suggestions(conn, name)
        q = f"I don't know “{name}”." + (" Did you mean one of these?" if opts else " Which neighborhood, station or street?")
        return {"clarify": {"question": q, "options": opts}}
    dbg["where"] = where.label
    if PLAN_CACHE:
        key = plan_key(plan, where, state.get("lang"), _now(state))
        hit = cache_get(conn, key)
        with lf().start_as_current_observation(name="plan_cache", as_type="span", input=json.loads(key)) as span:
            span.update(output={"hit": hit is not None})
        dbg.update(cache_key=key, cache_hit=hit is not None)
        if hit:   # skip retrieve and answer
            return {"answer": hit[0], "places": hit[1], "cached": True, "debug": dbg}
    stage = "rerank" if qp.soft and qp.soft_kind == "name" else "hybrid"
    with lf().start_as_current_observation(name="retrieve." + stage, as_type="retriever", input=plan) as span:
        hits = retrieve_places(conn, CITY, qp, k=TOP, stage=stage)
        span.update(output=[h.id for h in hits])
    records = fetch_records(conn, [h.id for h in hits], plan, {h.id: h.dist_m for h in hits})
    return {"places": list(records.values()), "note": clash_note(conn, plan, where.label),
            "debug": {**dbg, "stage": stage, "n_hits": len(hits)}}


def clarify(state: State) -> Command[Literal["retrieve", "understand"]]:
    c = state["clarify"]
    reply = interrupt({"question": c["question"], "options": [o["label"] for o in c["options"]]})
    reply = str(reply).strip()
    dbg = {**state.get("debug", {}), "clarified": True}
    for o in c["options"]:
        if reply.lower() == o["label"].lower():
            plan = dict(state["plan"])
            radius = plan["where"].get("radius_m", 800)
            plan["where"] = {**o["where"], "radius_m": radius} if "near" in o["where"] else o["where"]
            return Command(goto="retrieve", update={"plan": plan, "clarify": None, "debug": dbg})
    # Free text: treat it as the missing / corrected location.
    return Command(goto="understand", update={"question": f"{state['question']} (location: {reply})",
                                              "clarify": None, "debug": dbg})


@traced
def answer(state: State):
    plan, places = state["plan"], state["places"]
    today = _now(state).date()
    dbg = dict(state.get("debug", {}))
    note = state.get("note")
    if not places:
        dbg.update(zero=True)
        text = (f"I found nothing that matches in {dbg.get('where', 'that area')}. "
                "Try a larger radius or fewer must-haves.")
        return {"answer": text + (f"\n\n{note}" if note else ""), "debug": dbg}
    records = {p["id"]: p for p in places}
    errors, ans, escalated = None, None, False
    dbg.update(claim_ok_first=False, fallback=False)
    for attempt in range(2):
        try:
            ans, esc = llm.structured("answer", ANSWER_SYSTEM, answer_prompt(state["question"], plan, records, errors, state.get("lang") or "en"),
                                      Answer)
            escalated |= esc
            errors = claim_check(ans, plan, records)
        except llm.ModelError as e:
            ans, errors = None, [str(e)]
        if not errors:
            dbg["claim_ok_first"] = attempt == 0
            break
        dbg.setdefault("claim_errors", []).append(errors[:5])
    dbg["answer_escalated"] = escalated
    if errors:
        dbg["fallback"] = True
        body = template_answer(list(records.values()), plan, today)
        order = list(records)
    else:
        body = ans.intro + "\n" + "\n".join(
            f"- **{records[p.place_id]['name'] or 'Unnamed'}**{_where(records[p.place_id])} — {p.sentence}"
            + (f" _({', '.join(labels(records[p.place_id], plan, today))})_" if labels(records[p.place_id], plan, today) else "")
            for p in ans.places)
        order = [p.place_id for p in ans.places]
    tail = [s for s in (summary(list(records.values()), plan, today), note) if s]
    text = body + ("\n\n" + " ".join(tail) if tail else "")
    shown = [records[i] for i in order]
    if PLAN_CACHE and dbg.get("cache_key") and not dbg["fallback"]:
        cache_put(_conn(), dbg["cache_key"], text, shown)
    return {"answer": text, "places": shown, "debug": dbg}


def route_after_retrieve(state: State):
    if state.get("cached"):
        return END
    return "clarify" if state.get("clarify") else "answer"


def build(checkpointer):
    g = StateGraph(State)
    g.add_node("understand", understand)
    g.add_node("retrieve", retrieve)
    g.add_node("clarify", clarify)
    g.add_node("answer", answer)
    g.add_edge(START, "understand")
    g.add_edge("understand", "retrieve")
    g.add_conditional_edges("retrieve", route_after_retrieve, ["clarify", "answer", END])
    g.add_edge("answer", END)
    return g.compile(checkpointer=checkpointer)


@functools.cache
def _graph():
    url = db.dsn()
    saver_conn = Connection.connect(url, autocommit=True, prepare_threshold=0, row_factory=dict_row)
    saver = PostgresSaver(saver_conn)
    saver.setup()
    return build(saver), Connection.connect(url, autocommit=True)


def local_now():
    return datetime.now(ZoneInfo(db.load_city(CITY)["timezone"])).replace(tzinfo=None, second=0, microsecond=0)


def ask(thread_id, message, now=None):
    """One user turn. Returns {answer, places, question?, options?, plan, debug}."""
    graph = _graph()[0]
    cfg = {"configurable": {"thread_id": thread_id}}
    now = now or local_now()
    pending = graph.get_state(cfg).interrupts
    with session(thread_id), lf().start_as_current_observation(name="ask", as_type="agent",
                                                               input={"message": message}) as root:
        if pending:
            out = graph.invoke(Command(resume=message), cfg)
        else:
            out = graph.invoke({"question": message, "now": now.isoformat(), "clarify": None, "note": None,
                                "cached": False, "debug": {}}, cfg)
        if out.get("__interrupt__"):
            v = out["__interrupt__"][0].value
            res = {"answer": v["question"], "question": v["question"], "options": v["options"], "places": [],
                   "plan": out.get("plan"), "debug": out.get("debug", {})}
        else:
            res = {"answer": out["answer"], "places": [_public(p) for p in out.get("places", [])],
                   "plan": out.get("plan"), "debug": out.get("debug", {})}
        root.update(output={"answer": res["answer"], "options": res.get("options")},
                    metadata={"plan_cache_hit": res["debug"].get("cache_hit")})
    return res


def _public(p):
    out = {k: p[k] for k in ("id", "name", "lat", "lon", "category", "address")}
    out["labels"] = (["open at asked time"] if p["open_at_time"] == "yes" else []) + [
        ATTR_LABEL[a] for a in ATTRS if p[a] == "yes"]
    return out


if __name__ == "__main__":
    import sys
    import uuid
    tid = sys.argv[1] if len(sys.argv) > 1 else str(uuid.uuid4())
    print("thread", tid)
    for line in sys.stdin:
        r = ask(tid, line.strip())
        print(r["answer"], r.get("options") or "", "\n")
    lf().flush()
