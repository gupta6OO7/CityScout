"""Coverage report for an ingested city.

Run: uv run python -m cityscout.report berlin   -> docs/reports/<city>-coverage.md
"""
import sys
from datetime import date
from decimal import Decimal

from .db import ROOT, connect, load_city

CHECKS = ROOT / "sql" / "checks.sql"
ATTRS = ["wifi", "outdoor_seating", "vegan", "vegetarian", "wheelchair"]


def table(cur, sql, params=None, limit=None):
    cur.execute(sql, params)
    cols = [d.name for d in cur.description]
    rows = cur.fetchall()
    shown = rows[:limit] if limit else rows
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(fmt(v) for v in r) + " |" for r in shown]
    if len(rows) > len(shown):
        out.append(f"\n…and {len(rows) - len(shown)} more ({len(rows)} rows).")
    return "\n".join(out)


def fmt(v):
    if v is None:
        return ""
    if isinstance(v, (float, Decimal)) and v == int(v):
        v = int(v)
    if isinstance(v, (float, Decimal)):
        return f"{v:.1f}"
    if isinstance(v, int):
        return f"{v:,}"
    return str(v).replace("|", "\\|").replace("\n", " ")


def checks():
    """Split sql/checks.sql into (title, sql) pairs on '-- name:' lines."""
    out = []
    for block in CHECKS.read_text(encoding="utf-8").split("-- name:")[1:]:
        title, sql = block.split("\n", 1)
        out.append((title.strip(), sql.strip()))
    return out


def main(slug):
    cfg = load_city(slug)
    c = (slug,)
    with connect() as conn:
        cur = conn.cursor()
        cur.execute("SELECT count(*) FROM places WHERE city = %s", c)
        total = cur.fetchone()[0]
        md = [f"# {cfg['name']} coverage", "",
              f"Generated {date.today()} by `uv run python -m cityscout.report {slug}`. "
              f"{total:,} places. Percentages are of all places unless stated otherwise.", "",
              "## Places by category", "",
              table(cur, """
                SELECT coalesce(category, '**total**') AS category, count(*) AS places,
                       round(100.0 * count(name) / count(*), 1) AS "named %%",
                       round(100.0 * count(opening_hours) / count(*), 1) AS "has hours %%",
                       round(100.0 * count(*) FILTER (WHERE hours_state = 'ok') / count(*), 1) AS "usable hours %%"
                FROM places WHERE city = %s GROUP BY ROLLUP (category) ORDER BY category IS NULL, places DESC""", c),
              "", "## Opening hours", "",
              "`hours_state`: **ok** = parsed with some open time; **unknown** = parsed but no time range "
              "(`off`, comments); **unparsed** = fails even after `clean()`; empty = no `opening_hours` tag.", "",
              table(cur, """
                SELECT coalesce(hours_state, '(no tag)') AS hours_state, count(*) AS places, round(100.0 * count(*) / sum(count(*)) OVER (), 1) AS "%%"
                FROM places WHERE city = %s GROUP BY hours_state ORDER BY places DESC""", c),
              "", "## Attributes", "",
              table(cur, " UNION ALL ".join(f"""
                SELECT '{a}' AS attribute,
                       count(*) FILTER (WHERE {a} = 'yes') AS yes, count(*) FILTER (WHERE {a} = 'no') AS no,
                       round(100.0 * count(*) FILTER (WHERE {a} <> 'unknown') / count(*), 1) AS "known %%"
                FROM places WHERE city = %(c)s""" for a in ATTRS) + """
                UNION ALL SELECT 'cuisine', count(*) FILTER (WHERE cardinality(cuisine) > 0), NULL,
                       round(100.0 * count(*) FILTER (WHERE cardinality(cuisine) > 0) / count(*), 1)
                FROM places WHERE city = %(c)s""", {"c": slug}),
              "", "Wi-Fi among cafés: " + scalar(cur, """
                SELECT format('%%s of %%s (%%s%%%%) tagged', count(*) FILTER (WHERE wifi <> 'unknown'), count(*),
                              round(100.0 * count(*) FILTER (WHERE wifi <> 'unknown') / count(*), 1))
                FROM places WHERE city = %s AND category = 'cafe'""", c) + ".",
              "", "Top cuisines:", "",
              table(cur, """SELECT c AS cuisine, count(*) AS places FROM places, unnest(cuisine) c
                            WHERE city = %s GROUP BY c ORDER BY places DESC LIMIT 15""", c),
              "", "## Areas and anchors", "",
              table(cur, """SELECT 'area' AS type, CASE level WHEN %s THEN 'district' ELSE 'neighborhood' END
                                   || ' (level ' || level || ')' AS kind, count(*) AS count, count(DISTINCT name) AS names
                            FROM areas WHERE city = %s GROUP BY level
                            UNION ALL
                            SELECT 'anchor', kind, count(*), count(DISTINCT norm_name)
                            FROM anchors WHERE city = %s GROUP BY kind ORDER BY 1, 2""",
                    (cfg["district_level"], slug, slug)),
              "", "Names at both district and neighborhood level: " + scalar(cur, """
                SELECT coalesce(string_agg(DISTINCT a.name, ', '), 'none') FROM areas a JOIN areas b
                ON a.city = b.city AND a.name = b.name AND a.level < b.level WHERE a.city = %s""", c) + ".",
              "", "Street names with more than one cluster: " + scalar(cur, """
                SELECT format('%%s of %%s', count(*) FILTER (WHERE n > 1), count(*)) FROM
                (SELECT norm_name, count(*) n FROM anchors WHERE city = %s AND kind = 'street' GROUP BY 1) s""", c)
              + ". Most clusters:", "",
              table(cur, """SELECT norm_name AS street, count(*) AS clusters FROM anchors
                            WHERE city = %s AND kind = 'street' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 8""", c),
              "", "## Freshness", "",
              "Date = `check_date:opening_hours` → `check_date` → last edit of the element. "
              "Hours are stale when that date is more than 3 years old.", "",
              table(cur, """
                SELECT CASE WHEN age < 1 THEN '< 1 year' WHEN age < 3 THEN '1-3 years'
                            WHEN age < 5 THEN '3-5 years' ELSE '5+ years' END AS bucket,
                       count(*) AS places, round(100.0 * count(*) / sum(count(*)) OVER (), 1) AS "%%",
                       count(*) FILTER (WHERE hours_state = 'ok') AS "with usable hours"
                FROM (SELECT *, extract(epoch FROM age(current_date, fresh_date)) / (365.25 * 86400) AS age
                      FROM places WHERE city = %s) p
                GROUP BY 1 ORDER BY min(age)""", c),
              "", "## SQL checks", "", "From `sql/checks.sql`.", ""]
        for title, sql in checks():
            md += [f"### {title}", "", "```sql", sql, "```", "", table(cur, sql, limit=15), ""]
    out = ROOT / "docs" / "reports" / f"{slug}-coverage.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)}")


def scalar(cur, sql, params):
    cur.execute(sql, params)
    return str(cur.fetchone()[0])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "berlin")
