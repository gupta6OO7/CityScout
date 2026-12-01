"""The structured query plan (filled by an LLM in M3) and how its `where` resolves to geometry."""
import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .normalize import norm_name

DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
ATTRS = ("wifi", "outdoor_seating", "vegan", "vegetarian", "wheelchair")
KIND_ORDER = ("station", "kiez", "street")   # a station beats a kiez beats a street with the same name


class Area(BaseModel):
    area: str


class Near(BaseModel):
    near: str
    radius_m: int = Field(800, gt=0, le=5000)
    anchor_id: int | None = None   # set when the user picked one of several same-name anchors


class OpenAt(BaseModel):
    day: Literal["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
    time: str   # "HH:MM", local city time

    @field_validator("time")
    @classmethod
    def _hhmm(cls, v):
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            raise ValueError("time must be HH:MM")
        return v

    def bit(self):
        """Index into open_bits: day*96 + quarter-hour of the day (Monday = 0)."""
        h, m = map(int, self.time.split(":"))
        return DAYS.index(self.day) * 96 + h * 4 + m // 15


class QueryPlan(BaseModel):
    where: Area | Near
    categories: list[str] = []
    open_at: OpenAt | None = None
    must_have: list[Literal["wifi", "outdoor_seating", "vegan", "vegetarian", "wheelchair"]] = []
    soft: str | None = None
    # 'name' / 'dish': soft text names a place or a dish/cuisine -> rank by text relevance first,
    #          confirmed hours/attributes only break ties (shown as labels). Only 'name' is reranked.
    # 'vibe':  soft text is a mood ('quiet', 'cozy') that OSM can barely match -> confirmed facts first.
    soft_kind: Literal["name", "dish", "vibe"] = "dish"


@dataclass
class Where:
    kind: Literal["area", "near"]
    id: int            # areas.id or anchors.id
    label: str         # what we matched, e.g. "Kreuzberg (neighborhood)"
    radius_m: int = 0


@dataclass
class Candidate:
    """One option when a `near` name is ambiguous; M3 asks the user to pick."""
    anchor_id: int
    label: str


class Ambiguous(Exception):
    def __init__(self, name, candidates):
        super().__init__(f"{name!r} is ambiguous: {len(candidates)} matches")
        self.candidates = candidates


def resolve_where(conn, city, where):
    """Return a Where, or raise Ambiguous / LookupError."""
    if isinstance(where, Area):
        # Neighborhood (10) wins over district (9) with the same name.
        row = conn.execute(
            "SELECT id, name, level FROM areas WHERE city = %s AND lower(name) = lower(%s) "
            "ORDER BY level DESC LIMIT 1", (city, where.area.strip())).fetchone()
        if not row:
            raise LookupError(f"unknown area {where.area!r}")
        return Where("area", row[0], f"{row[1]} ({'neighborhood' if row[2] == 10 else 'district'})")

    if where.anchor_id is not None:
        row = conn.execute("SELECT id, kind, display_name FROM anchors WHERE id = %s AND city = %s",
                           (where.anchor_id, city)).fetchone()
        if row:
            return Where("near", row[0], f"{row[2]} ({row[1]})", where.radius_m)
    norm = norm_name(where.near)
    rows = conn.execute(
        """SELECT a.id, a.kind, a.display_name, a.cluster, ar.name
           FROM anchors a
           LEFT JOIN LATERAL (SELECT name FROM areas WHERE level = 10 AND city = a.city
                              ORDER BY geom <-> ST_PointOnSurface(a.geom) LIMIT 1) ar ON true
           WHERE a.city = %s AND a.norm_name = %s""", (city, norm)).fetchall()
    if not rows:
        raise LookupError(f"unknown place {where.near!r}")
    best = min(KIND_ORDER.index(r[1]) for r in rows)
    rows = [r for r in rows if KIND_ORDER.index(r[1]) == best]
    if len(rows) > 1:
        raise Ambiguous(where.near, [Candidate(r[0], f"{r[2]} ({r[1]}, {r[4]})") for r in rows])
    r = rows[0]
    return Where("near", r[0], f"{r[2]} ({r[1]})", where.radius_m)
