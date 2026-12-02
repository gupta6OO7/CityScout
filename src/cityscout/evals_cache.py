"""Plan cache eval over evals/repeats.jsonl -> evals/cache_results.md (+ a row in the before/after table)

    uv run python -m cityscout.evals_cache [--pace SECONDS]

Groups of paraphrases should share a cache key: the first one fills the cache, the rest should hit.
Near-misses (another time slot, language, must-have, area) must not hit. A wrong hit is a near-miss that
hits, or a paraphrase that hits another group's entry. Each question runs on its own thread.
"""
import argparse
import json
import statistics
import time
from datetime import datetime

from . import agent, llm
from .db import ROOT
from .evals_agent import NOW, pct, refresh_table, save_variant
from .trace import lf

SET = ROOT / "evals" / "repeats.jsonl"
OUT = ROOT / "evals" / "cache_results.md"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pace", type=float, default=4.5, help="seconds between model calls (free tier)")
    a = ap.parse_args()
    llm.PACE_S = a.pace
    agent.PLAN_CACHE = True
    agent.clear_plan_cache()
    items = [json.loads(l) for l in SET.read_text(encoding="utf-8").splitlines() if l.strip()]
    run_id = f"{time.time():.0f}"[-6:]
    owner, rows = {}, []   # cache key -> group that filled it
    for i, it in enumerate(items):
        now = datetime.fromisoformat(it["now"]) if it.get("now") else NOW
        n0, slept0, t0 = len(llm.CALLS), llm.slept, time.perf_counter()
        try:
            r, err = agent.ask(f"cache-{run_id}-{i}", it["q"], now=now), None
        except Exception as e:
            r, err = {"debug": {}, "answer": ""}, f"{type(e).__name__}: {e}"
        d = r.get("debug", {})
        key, hit = d.get("cache_key"), bool(d.get("cache_hit"))
        first = it["kind"] == "para" and not any(x["it"]["group"] == it["group"] and x["it"]["kind"] == "para"
                                                 for x in rows)
        wrong = hit and (it["kind"] == "miss" or owner.get(key) != it["group"])
        if key and not hit:
            owner[key] = it["group"]
        rows.append({"it": it, "key": key, "hit": hit, "first": first, "wrong": wrong, "err": err, "d": d,
                     "calls": llm.CALLS[n0:], "ms": (time.perf_counter() - t0 - (llm.slept - slept0)) * 1000})
        print(f"[{i + 1}/{len(items)}] {it['q'][:50]!r} {it['kind']}: {'HIT' if hit else 'miss'}"
              + (" WRONG" if wrong else "") + (f" ERROR {err[:80]}" if err else ""), flush=True)
    lf().flush()

    should = [x for x in rows if x["it"]["kind"] == "para" and not x["first"]]
    misses = [x for x in rows if x["it"]["kind"] == "miss"]
    wrong = [x for x in rows if x["wrong"]]
    calls = [c for x in rows for c in x["calls"]]
    cost = [sum(c["cost"] for c in x["calls"]) for x in rows]
    ms = [x["ms"] for x in rows if not x["err"]]
    answered = [x for x in rows if "claim_ok_first" in x["d"]]
    save_variant("plan cache (repeats set)", {
        "plan_full": "n/a", "claim_first": f"{sum(x['d']['claim_ok_first'] for x in answered)}/{len(answered)}",
        "fallbacks": sum(x["d"]["fallback"] for x in answered), "cost": round(statistics.mean(cost), 6),
        "tok_in": round(statistics.mean(sum(c["input"] for c in x["calls"]) for x in rows)),
        "tok_out": round(statistics.mean(sum(c["output"] + c["thoughts"] for c in x["calls"]) for x in rows)),
        "cached": f"{sum(c['cached'] for c in calls)}/{sum(c['input'] for c in calls)}",
        "p50": round(pct(ms, .5) / 1000, 1), "p95": round(pct(ms, .95) / 1000, 1),
        "heavy": f"{sum(c['name'].endswith('.heavy') for c in calls)}/{len(calls)}",
        "cache_hits": f"{sum(x['hit'] for x in should)}/{len(should)} paraphrases, {len(wrong)} wrong"})
    refresh_table()

    hit_ms = [x["ms"] for x in rows if x["hit"]]
    miss_ms = [x["ms"] for x in rows if not x["hit"] and not x["err"]]
    hit_cost = [sum(c["cost"] for c in x["calls"]) for x in rows if x["hit"]]
    miss_cost = [sum(c["cost"] for c in x["calls"]) for x in rows if not x["hit"]]
    L = ["# Plan cache results", "",
         f"{datetime.now():%Y-%m-%d} · {len(rows)} questions in {len({x['it']['group'] for x in rows})} groups "
         f"([repeats.jsonl](repeats.jsonl)) · now = {NOW:%a %Y-%m-%d %H:%M} unless the item sets one", "",
         "| metric | value |", "|---|---|",
         f"| paraphrases that hit (after the first of each group) | {sum(x['hit'] for x in should)}/{len(should)} |",
         f"| near-misses that hit (must be 0) | {sum(x['hit'] for x in misses)}/{len(misses)} |",
         f"| wrong hits | {len(wrong)} |",
         f"| cost per turn: hit / miss | ${statistics.mean(hit_cost or [0]):.5f} / ${statistics.mean(miss_cost or [0]):.5f} |",
         f"| latency p50: hit / miss | {pct(hit_ms, .5) / 1000:.1f} s / {pct(miss_ms, .5) / 1000:.1f} s |",
         f"| errors | {sum(bool(x['err']) for x in rows)} |", "",
         "| group | question | kind | hit | key (where, categories, must_have, open_at, soft, lang, slot) |",
         "|---|---|---|---|---|"]
    for x in rows:
        k = json.loads(x["key"]) if x["key"] else {}
        short = (f"{k.get('where')} {k.get('categories')} {k.get('must_have')} {k.get('open_at')} "
                 f"{k.get('soft')!r}/{k.get('soft_kind')} {k.get('lang')} {k.get('slot', '')[-5:]}") if k else \
            (x["d"].get("lookup_retry") and f"lookup retry: {x['d']['lookup_retry']}") or "no key (clarify?)"
        label = "para" if x["it"]["kind"] == "para" else f"miss: {x['it']['why']}"
        L.append(f"| {x['it']['group']} | {x['it']['q']} | {label} | "
                 f"{'**WRONG HIT**' if x['wrong'] else ('hit' if x['hit'] else ('first' if x['first'] else '–'))} | "
                 f"`{short}` |")
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
