"""Agent evals over evals/handwritten.jsonl -> evals/agent_results.md

    uv run python -m cityscout.evals_agent [--limit N] [--pace SECONDS]

Each item runs through the full agent (understand -> retrieve -> answer) at a fixed "now", on its own
thread. Plan accuracy compares the plan after the last turn with the expected one; an expected value
{"any": [...]} accepts any of its values.
"""
import argparse
import json
import re
import statistics
import time
import uuid
from datetime import datetime

from . import agent, llm
from .db import ROOT
from .normalize import norm_name
from .trace import lf

SET = ROOT / "evals" / "handwritten.jsonl"
OUT = ROOT / "evals" / "agent_results.md"
RUNS = ROOT / "evals" / "m4_runs.json"   # one summary row per M4 variant
NOW = datetime(2026, 12, 2, 15, 10)   # a Wednesday afternoon, Berlin time
FIELDS = ("where", "categories", "open_at", "must_have", "soft", "soft_kind")


def _any(exp, fn):
    if isinstance(exp, dict) and "any" in exp:
        return any(fn(v) for v in exp["any"])
    return fn(exp)


def _words(s):
    return set(re.findall(r"\w+", s.lower()))


def field_ok(field, exp, plan):
    """None = not scored for this item."""
    if field == "where":
        if exp.get("none"):
            return plan is None
        if plan is None:
            return False
        w = plan["where"]
        if "area" in exp:
            return w.get("area", "").lower() == exp["area"].lower()
        return ("near" in w and norm_name(w["near"]) == norm_name(exp["near"])
                and w.get("radius_m", 800) <= exp.get("radius_max", 5000))
    if plan is None:
        return False
    if field == "categories":
        return _any(exp, lambda v: sorted(v) == sorted(plan.get("categories", [])))
    if field == "must_have":
        return _any(exp, lambda v: sorted(v) == sorted(plan.get("must_have", [])))
    if field == "open_at":
        return _any(exp, lambda v: v == plan.get("open_at"))
    got_soft = plan.get("soft")
    if field == "soft":
        def ok(v):
            if v is None or got_soft is None:
                return v is None and got_soft is None
            a, b = _words(v), _words(got_soft)
            return a <= b or b <= a
        return _any(exp, ok)
    if field == "soft_kind":
        if exp is None:
            return None
        return _any(exp, lambda v: v == (plan.get("soft_kind") if got_soft else None))


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else 0


def run(items):
    rows = []
    run_id = uuid.uuid4().hex[:6]
    for i, it in enumerate(items):
        tid = f"eval-{run_id}-{it['id']}"
        turns = []
        for msg in it["turns"]:
            n0, slept0, t0 = len(llm.CALLS), llm.slept, time.perf_counter()
            try:
                r = agent.ask(tid, msg, now=NOW)
                err = None
            except Exception as e:   # keep going; count it
                r, err = {"plan": None, "debug": {}, "answer": ""}, f"{type(e).__name__}: {e}"
            calls = llm.CALLS[n0:]
            turns.append({"r": r, "err": err, "calls": calls,
                          "ms": (time.perf_counter() - t0 - (llm.slept - slept0)) * 1000})
        last = turns[-1]["r"]
        exp = it["expect"]
        scores = {f: field_ok(f, exp[f], last.get("plan")) for f in FIELDS}
        if exp["where"].get("none"):   # no place given: the agent asks before it builds a plan
            scores = {f: (v if f == "where" else None) for f, v in scores.items()}
        rows.append({"item": it, "turns": turns, "scores": scores,
                     "clarified": any("question" in t["r"] for t in turns)})
        bad = [f for f, v in scores.items() if v is False]
        print(f"[{i + 1}/{len(items)}] {it['turns'][-1][:50]!r}: {'ok' if not bad else 'wrong ' + ','.join(bad)}"
              + (f" ERROR {turns[-1]['err'][:80]}" if turns[-1]["err"] else ""), flush=True)
    return rows


def report(rows):
    n = len(rows)
    acc = {f: [r["scores"][f] for r in rows if r["scores"][f] is not None] for f in FIELDS}
    full = sum(all(v is not False for v in r["scores"].values()) for r in rows)
    clar_exp = [r for r in rows if r["item"]["clarify"]]
    clar_unexp = [r for r in rows if not r["item"]["clarify"] and r["clarified"]]
    turns = [t for r in rows for t in r["turns"]]
    answered = [t for t in turns if "claim_ok_first" in t["r"].get("debug", {})]
    zero = [t for t in turns if t["r"].get("debug", {}).get("zero")]
    reached = [t for t in turns if t["r"].get("debug", {}).get("n_hits") is not None]
    fallback = [t for t in answered if t["r"]["debug"]["fallback"]]
    calls = [c for t in turns for c in t["calls"]]
    heavy = [c for c in calls if c["name"].endswith(".heavy")]
    errors = [t for t in turns if t["err"]]
    ms = [t["ms"] for t in turns if not t["err"]]
    tok_in = [sum(c["input"] for c in t["calls"]) for t in turns]
    tok_out = [sum(c["output"] + c["thoughts"] for c in t["calls"]) for t in turns]
    cost = [sum(c["cost"] for c in t["calls"]) for t in turns]
    by_model = {}
    for c in calls:
        m = by_model.setdefault(c["model"], [0, 0, 0, 0.0])
        m[0] += 1; m[1] += c["input"]; m[2] += c["output"] + c["thoughts"]; m[3] += c["cost"]
    dbgs = [t["r"].get("debug", {}) for t in turns]
    hits = sum(bool(d.get("cache_hit")) for d in dbgs)
    claim_first = sum(t["r"]["debug"]["claim_ok_first"] for t in answered)
    variant = {"plan_full": f"{full}/{n}", "claim_first": f"{claim_first}/{len(answered)}",
               "fallbacks": len(fallback), "cost": round(statistics.mean(cost), 6),
               "tok_in": round(statistics.mean(tok_in)), "tok_out": round(statistics.mean(tok_out)),
               "cached": f"{sum(c['cached'] for c in calls)}/{sum(c['input'] for c in calls)}",
               "p50": round(pct(ms, .5) / 1000, 1), "p95": round(pct(ms, .95) / 1000, 1),
               "heavy": f"{len(heavy)}/{len(calls)}",
               "cache_hits": f"{hits}/{len(turns)}" if any("cache_hit" in d for d in dbgs) else "off"}

    L = [f"# Agent eval results",
         "",
         f"{datetime.now():%Y-%m-%d} · {n} items, {len(turns)} turns ([handwritten.jsonl](handwritten.jsonl)) · "
         f"now = {NOW:%a %Y-%m-%d %H:%M} · cheap `{llm.CHEAP}`, heavy `{llm.HEAVY}`",
         "",
         "## Plan accuracy (plan after the last turn)",
         "",
         "| " + " | ".join(FIELDS) + " | fully correct |",
         "|" + "---|" * (len(FIELDS) + 1),
         "| " + " | ".join(f"{sum(acc[f]) / len(acc[f]):.2f} ({sum(acc[f])}/{len(acc[f])})" for f in FIELDS)
         + f" | {full / n:.2f} ({full}/{n}) |",
         "",
         "## Agent",
         "",
         "| metric | value |",
         "|---|---|",
         f"| clarify asked where expected | {sum(r['clarified'] for r in clar_exp)}/{len(clar_exp)} |",
         f"| clarify asked where not expected | {len(clar_unexp)}/{n - len(clar_exp)} |",
         f"| claim check passed on first try | {sum(t['r']['debug']['claim_ok_first'] for t in answered)}/{len(answered)} "
         f"({sum(t['r']['debug']['claim_ok_first'] for t in answered) / max(1, len(answered)):.0%}) |",
         f"| template fallback after retry | {len(fallback)}/{len(answered)} |",
         f"| zero-result rate | {len(zero)}/{len(reached)} ({len(zero) / max(1, len(reached)):.0%}) |",
         f"| latency per turn p50 / p95 | {pct(ms, .5) / 1000:.1f} s / {pct(ms, .95) / 1000:.1f} s |",
         f"| model calls per turn | {len(calls) / len(turns):.2f} |",
         f"| tokens per turn (mean in / out) | {statistics.mean(tok_in):.0f} / {statistics.mean(tok_out):.0f} |",
         f"| cost per turn at paid-tier prices (mean / p95) | ${statistics.mean(cost):.5f} / ${pct(cost, .95):.5f} |",
         f"| cached input tokens | {sum(c['cached'] for c in calls)} of {sum(c['input'] for c in calls)} |",
         f"| escalations to heavy model | {len(heavy)} of {len(calls) - len(heavy)} cheap calls |",
         f"| turns that raised an error | {len(errors)} |",
         "",
         "| model | calls | input tokens | output tokens | cost |",
         "|---|---|---|---|---|",
         *[f"| `{m}` | {v[0]} | {v[1]} | {v[2]} | ${v[3]:.4f} |" for m, v in by_model.items()],
         f"",
         "",
         *lever_table(),
         "## Plan mismatches",
         "",
         "| id | question | field | expected | got |",
         "|---|---|---|---|---|"]
    for r in rows:
        plan = r["turns"][-1]["r"].get("plan") or {}
        for f, v in r["scores"].items():
            if v is False:
                got = plan.get(f) if f != "where" else plan.get("where")
                q = " → ".join(r["item"]["turns"]).replace("|", "/")
                L.append(f"| {r['item']['id']} | {q} | {f} | `{json.dumps(r['item']['expect'][f], ensure_ascii=False)}` "
                         f"| `{json.dumps(got, ensure_ascii=False)}` |")
    claim_errs = [(r["item"]["id"], e) for r in rows for t in r["turns"]
                  for e in t["r"].get("debug", {}).get("claim_errors", [[]])[0][:2]]
    if claim_errs:
        L += ["", "## Claim-check errors (first failed attempt, up to 2 per turn)", ""]
        L += [f"- {i}: {e}" for i, e in claim_errs]
    if errors:
        L += ["", "## Errors", ""] + [f"- {t['err'][:200]}" for t in errors]
    notes = ""
    if OUT.exists() and "## Notes" in OUT.read_text(encoding="utf-8"):
        notes = OUT.read_text(encoding="utf-8").split("## Notes", 1)[1]
    L += ["", "## Notes" + (notes.rstrip() if notes else "\n\nHandwritten; kept when this file is rewritten.")]
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    return variant


def save_variant(name, row):
    runs = json.loads(RUNS.read_text(encoding="utf-8")) if RUNS.exists() else {}
    runs[name] = row
    RUNS.write_text(json.dumps(runs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def refresh_table():
    """Re-render the before/after table in agent_results.md (after a run that doesn't rewrite the file)."""
    text = OUT.read_text(encoding="utf-8")
    head, rest = text.split("## Before / after (M4)", 1)
    OUT.write_text(head + "\n".join(lever_table()) + "\n## Plan mismatches" + rest.split("## Plan mismatches", 1)[1],
                   encoding="utf-8")


def lever_table():
    """Before/after table (M4), one row per saved variant in evals/m4_runs.json."""
    if not RUNS.exists():
        return []
    runs = json.loads(RUNS.read_text(encoding="utf-8"))
    cols = [("plan_full", "plan fully correct"), ("claim_first", "claim check 1st try"), ("fallbacks", "fallbacks"),
            ("cost", "cost/turn"), ("tok_in", "tokens in"), ("tok_out", "tokens out"), ("cached", "cached tokens"),
            ("p50", "p50 s"), ("p95", "p95 s"), ("heavy", "heavy calls"), ("cache_hits", "plan cache hits")]
    L = ["## Before / after (M4)", "", "| variant | " + " | ".join(c[1] for c in cols) + " |",
         "|---|" + "---|" * len(cols)]
    for name, r in runs.items():
        L.append(f"| {name} | " + " | ".join(
            (f"${r[k]:.5f}" if k == "cost" and isinstance(r.get(k), float) else str(r.get(k, "–"))) for k, _ in cols)
            + " |")
    return L + [""]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--pace", type=float, default=4.5, help="seconds between model calls (free tier)")
    ap.add_argument("--heavy-only", action="store_true", help="every call on the heavy model")
    ap.add_argument("--plan-cache", action="store_true", help="use the plan cache (off by default: levers are "
                                                                 "measured one at a time; see evals_cache)")
    ap.add_argument("--variant", help="save this run's summary row under this name in evals/m4_runs.json")
    a = ap.parse_args()
    llm.HEAVY_ONLY = a.heavy_only
    agent.PLAN_CACHE = a.plan_cache
    if a.plan_cache:
        agent.clear_plan_cache()
    items = [json.loads(l) for l in SET.read_text(encoding="utf-8").splitlines() if l.strip()]
    items = items[:a.limit] if a.limit else items
    llm.PACE_S = a.pace
    n_turns = sum(len(i["turns"]) for i in items)
    est = 2 * n_turns
    print(f"{len(items)} items, {n_turns} turns -> about {est} model calls (2 per turn, more on retries); "
          f"paced at {a.pace}s -> at least {est * a.pace / 60:.0f} min", flush=True)
    rows = run(items)
    lf().flush()
    if a.variant:
        save_variant(a.variant, report(rows))   # saved first, then rendered into the table
    report(rows)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
