"""Routing rule check (M4; the rule was dropped, this is the evidence): when the cheap model's place name fails lookup, does a heavy re-plan fix it?

    uv run python -m cityscout.evals_lookup [--pace SECONDS]

Questions with nicknames, German inflections and misspellings. For each: the cheap model's `where`, whether
it resolves, and (only when it doesn't) the heavy model's `where` and whether that resolves. "expect"
is the anchor or area the question means, or null when the name is not in the data (then asking is right).
"""
import argparse
import json
from datetime import datetime

from . import agent, llm
from .db import ROOT
from .plan import Ambiguous, QueryPlan, resolve_where

NOW = datetime(2026, 12, 2, 15, 10)
QUESTIONS = [   # (question, what it means; None = not in the data)
    ("ramen near Kotti", "Kottbusser Tor"),
    ("bars around Schlesi", "Schlesisches Tor"),
    ("coffee near Görli", "Görlitzer Bahnhof"),
    ("food near the Hbf", "Hauptbahnhof"),
    ("pizza near Alex", "Alexanderplatz"),
    ("Döner am Kottbusser Damm", "Kottbusser Damm"),
    ("Café am Hackeschen Markt", "Hackescher Markt"),
    ("Kneipe an der Warschauer", "Warschauer Straße"),
    ("brunch near Zoo station", "Zoologischer Garten"),
    ("bar near Rosenthaler Platz", "Rosenthaler Platz"),
    ("ice cream near Schönhauser Allee", "Schönhauser Allee"),
    ("cafe near Hermanplatz", "Hermannplatz"),
    ("sushi near Alexanderplaz", "Alexanderplatz"),
    ("beer near Ostkreutz", "Ostkreuz"),
    ("lunch on the Ku'damm", "Kurfürstendamm"),
    ("Frühstück am Südstern", "Südstern"),
    ("ice cream near Boxhagener Platz", None),
    ("cafe near Kollwitzplatz", None),
    ("bar near Mauerpark", None),
    ("coffee near Tempelhofer Feld", None),
]


def where_of(conn, plan):
    """(label or None, status) for a plan's where."""
    if plan is None:
        return None, "no place"
    try:
        return resolve_where(conn, agent.CITY, QueryPlan.model_validate(plan).where).label, "ok"
    except Ambiguous:
        return None, "ambiguous"
    except LookupError:
        return None, "unknown"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pace", type=float, default=4.5)
    a = ap.parse_args()
    llm.PACE_S = a.pace
    llm.RETRIES = 1
    conn = agent._conn()
    sys_prompt = agent.understand_system()
    rows = []
    for q, means in QUESTIONS:
        prompt = agent.understand_prompt(q, None, None, NOW)
        u, _ = llm.structured("understand", sys_prompt, prompt, agent.Understood)
        cheap = agent.to_plan(u, NOW, None, strict=False)
        label, status = where_of(conn, cheap)
        heavy, h_label, h_status = None, None, None
        if status == "unknown":   # the rule fires
            try:
                u2, _ = llm.structured("understand.lookup", sys_prompt, prompt, agent.Understood, heavy=True)
                heavy = agent.to_plan(u2, NOW, None, strict=False)
                h_label, h_status = where_of(conn, heavy)
            except Exception as e:
                h_status = f"error {type(e).__name__}"
        rows.append((q, means, cheap and cheap["where"], status, label, heavy and heavy["where"], h_status, h_label))
        print(rows[-1], flush=True)
    fired = [r for r in rows if r[3] == "unknown"]
    fixed = [r for r in fired if r[6] == "ok" and r[1]]
    L = ["# Lookup-retry routing rule", "",
         f"{len(rows)} questions ({sum(r[1] is None for r in rows)} name places not in the data). Cheap model with "
         "the current understand prompt; heavy model only where the cheap name is unknown.", "",
         f"- cheap model's name resolved: {sum(r[3] == 'ok' for r in rows)}/{len(rows)}",
         f"- rule fired (cheap name unknown): {len(fired)}",
         f"- heavy re-plan resolved a name the question means: {len(fixed)}",
         f"- fired on a name not in the data (wasted heavy call): {sum(r[1] is None for r in fired)}", "",
         "| question | means | cheap where | status | heavy where | status |", "|---|---|---|---|---|---|"]
    for q, means, cw, st, lab, hw, hst, hlab in rows:
        L.append(f"| {q} | {means or '(not in data)'} | `{json.dumps(cw, ensure_ascii=False)}` | {st} "
                 f"{lab or ''} | `{json.dumps(hw, ensure_ascii=False) if hw else ''}` | {hst or ''} {hlab or ''} |")
    (ROOT / "evals" / "lookup_results.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote evals/lookup_results.md")


if __name__ == "__main__":
    main()
