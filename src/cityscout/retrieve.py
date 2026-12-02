"""retrieve(plan) -> ranked places.

1. Candidates: geo filter + category + hours + attributes. Confirmed closed / attribute 'no' is
   excluded; unknown is allowed but ranks lower (tier 2).
2. If the plan has soft text, score candidates by stage: keyword (ts_rank), vector (cosine),
   hybrid (RRF of both), rerank (cross-encoder over the hybrid top 30).
3. Order: for soft_kind 'name'/'dish', score then tier; for 'vibe' or no soft text, tier first.
   Ties break on distance (near) / name (area).
"""
import re
from dataclasses import dataclass

from . import embed
from .plan import ATTRS, Where, resolve_where

STAGES = ("keyword", "vector", "hybrid", "rerank")
RRF_K = 60
RERANK_TOP = 30


@dataclass
class Hit:
    id: str            # 'n123' = osm_type + osm_id
    name: str | None
    score: float
    tier: int          # 1 = hours and all must-haves confirmed, 2 = some unknown
    why: str
    dist_m: float | None = None


def rrf(rankings, k=RRF_K):
    """Reciprocal rank fusion: {id: sum over rankings of 1 / (k + rank)}, rank starting at 1."""
    out = {}
    for ranking in rankings:
        for rank, pid in enumerate(ranking, 1):
            out[pid] = out.get(pid, 0.0) + 1.0 / (k + rank)
    return out


def tsquery(text):
    """OR of the words as prefixes, accents stripped in SQL: 'Bánh mì' -> 'banh:* | mi:*'."""
    words = re.findall(r"\w+", text.lower())
    return " | ".join(f"{w}:*" for w in words) or None


def candidates(conn, city, where: Where, plan):
    """Rows: (id, name, doc, dist_m, hours_ok, attr values in plan.must_have order...)."""
    if where.kind == "area":
        geo = "ST_Covers((SELECT geom FROM areas WHERE id = %(gid)s), p.geom)"
        dist = "NULL::float"
    else:
        # Cheap degree box first so the gist index is used, then the exact metric test. A degree of
        # longitude shrinks with latitude, so the box is sized for the east-west direction.
        geo = ("p.geom && ST_Expand((SELECT geom FROM anchors WHERE id = %(gid)s), %(r)s / "
               "(111000.0 * cos(radians((SELECT ST_Y(ST_Centroid(geom)) FROM anchors WHERE id = %(gid)s))))) "
               "AND ST_DWithin(p.geom::geography, (SELECT geom FROM anchors WHERE id = %(gid)s)::geography, %(r)s)")
        dist = "ST_Distance(p.geom::geography, (SELECT geom FROM anchors WHERE id = %(gid)s)::geography)"
    conds = ["p.city = %(city)s", geo]
    params = {"city": city, "gid": where.id, "r": where.radius_m}
    if plan.categories:
        conds.append("p.category = ANY(%(cats)s)")
        params["cats"] = plan.categories
    if plan.open_at:
        params["bit"] = plan.open_at.bit()
        conds.append("NOT (p.hours_state = 'ok' AND get_bit(p.open_bits, %(bit)s) = 0)")
        hours_ok = "(p.hours_state = 'ok' AND get_bit(p.open_bits, %(bit)s) = 1)"
    else:
        hours_ok = "true"
    for a in plan.must_have:
        assert a in ATTRS
        conds.append(f"p.{a} <> 'no'")
    attr_cols = "".join(f", p.{a}" for a in plan.must_have)
    sql = (f"SELECT p.osm_type || p.osm_id, p.name, p.doc, {dist}, {hours_ok}{attr_cols} "
           f"FROM places p WHERE {' AND '.join(conds)}")
    return conn.execute(sql, params).fetchall(), params


def _why(plan, hours_ok, attrs):
    bits = []
    if plan.open_at:
        bits.append(f"open {plan.open_at.day} {plan.open_at.time}: " + ("confirmed" if hours_ok else "hours unknown"))
    for a, v in zip(plan.must_have, attrs):
        bits.append(f"{a}: {'yes' if v == 'yes' else 'unknown'}")
    return "; ".join(bits)


def keyword_scores(conn, ids, text):
    q = tsquery(text)
    if not q or not ids:
        return {}
    rows = conn.execute(
        "SELECT osm_type || osm_id, ts_rank(doc_tsv, to_tsquery('simple', unaccent(%s))) "
        "FROM places WHERE osm_type || osm_id = ANY(%s) AND doc_tsv @@ to_tsquery('simple', unaccent(%s))",
        (q, ids, q)).fetchall()
    return dict(rows)


def vector_scores(conn, ids, text):
    if not ids:
        return {}
    v = "[" + ",".join(f"{x:.6f}" for x in embed.embed_query(text)) + "]"
    rows = conn.execute(
        "SELECT osm_type || osm_id, 1 - (embedding <=> %s::vector) FROM places "
        "WHERE osm_type || osm_id = ANY(%s) AND embedding IS NOT NULL", (v, ids)).fetchall()
    return dict(rows)


def _ranked(scores):
    return [pid for pid, _ in sorted(scores.items(), key=lambda kv: -kv[1])]


def retrieve(conn, city, plan, k=10, stage="hybrid"):
    """Ranked places for a QueryPlan. Raises plan.Ambiguous (with candidates) or LookupError."""
    assert stage in STAGES
    where = resolve_where(conn, city, plan.where)
    rows, _ = candidates(conn, city, where, plan)
    info = {}
    for r in rows:
        pid, name, doc, dist, hours_ok, attrs = r[0], r[1], r[2], r[3], r[4], r[5:]
        tier = 1 if hours_ok and all(v == "yes" for v in attrs) else 2
        info[pid] = (name, doc, dist, tier, _why(plan, hours_ok, attrs))
    ids = list(info)
    near = where.kind == "near"

    def tiebreak(pid):
        return info[pid][2] if near else (info[pid][0] or "~")

    soft = (plan.soft or "").strip()
    if not soft:
        scores = {}
        order = sorted(ids, key=lambda p: (info[p][3], tiebreak(p)))
    else:
        if stage == "keyword":
            scores = keyword_scores(conn, ids, soft)
        elif stage == "vector":
            scores = vector_scores(conn, ids, soft)
        else:
            scores = rrf([_ranked(keyword_scores(conn, ids, soft)), _ranked(vector_scores(conn, ids, soft))])
        if plan.soft_kind in ("name", "dish"):
            def key(p): return (-scores.get(p, 0.0), info[p][3], tiebreak(p))
        else:
            def key(p): return (info[p][3], -scores.get(p, 0.0), tiebreak(p))
        order = sorted(ids, key=key)
        if stage == "rerank":
            head, tail = order[:RERANK_TOP], order[RERANK_TOP:]
            rs = embed.rerank(soft, [info[p][1] for p in head])
            if rs is not None:   # no key or API error: keep the hybrid order
                scores = dict(zip(head, rs))
                order = sorted(head, key=key) + tail

    return [Hit(p, info[p][0], float(scores.get(p, 0.0)), info[p][3], info[p][4],
                round(info[p][2]) if info[p][2] is not None else None) for p in order[:k]]
