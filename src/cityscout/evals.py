"""Run every retrieval stage on evals/generated.jsonl; write evals/results.md and evals/examples.md.

uv run python -m cityscout.evals [city]
"""
import json
import math
import statistics
import sys
import time
from datetime import date

from . import db, embed
from .plan import QueryPlan
from .retrieve import STAGES, retrieve

EVALS = db.ROOT / "evals"
K = 10


def ndcg(ranked, gain, k=K):
    """gain: {place id: relevance grade}; missing = 0."""
    dcg = sum(gain.get(pid, 0) / math.log2(i + 2) for i, pid in enumerate(ranked[:k]))
    ideal = sum(g / math.log2(i + 2) for i, g in enumerate(sorted(gain.values(), reverse=True)[:k]))
    return dcg / ideal


def score(item, ranked):
    rel = set(item["relevant"])
    if item["kind"] == "filters":
        return {"zero": not ranked, "correct": sum(p in rel for p in ranked) / len(ranked) if ranked else None}
    if item["kind"] == "cuisine":
        # Graded: the cuisine with every filter confirmed = 2, the cuisine with something unknown = 1.
        conf = set(item["confirmed"])
        gain = {p: 2 if p in conf else 1 for p in rel}
        return {"recall": len(rel & set(ranked[:K])) / min(K, len(rel)), "ndcg": ndcg(ranked, gain)}
    rank = next((i for i, p in enumerate(ranked, 1) if p in rel), None)
    return {"hit1": rank == 1, "mrr": 1 / rank if rank else 0.0}


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else float("nan")


def pct(xs, q):
    return statistics.quantiles(xs, n=100)[q - 1]


def run(conn, city, items):
    # Load both models and warm the DB before timing anything.
    plan = QueryPlan.model_validate(items[0]["plan"] | {"soft": "warm up"})
    retrieve(conn, city, plan, stage="rerank")
    out = {}
    for stage in STAGES:
        rows = []
        for it in items:
            plan = QueryPlan.model_validate(it["plan"])
            t = time.perf_counter()
            hits = retrieve(conn, city, plan, k=K, stage=stage)
            ms = (time.perf_counter() - t) * 1000
            rows.append((it, hits, ms, score(it, [h.id for h in hits])))
        out[stage] = rows
        print(f"{stage}: done", file=sys.stderr)
    return out


def results_md(out, n):
    def of(rows, kind, key):
        return mean([s[key] for it, _, _, s in rows if it["kind"] == kind])
    lines = [
        "# Retrieval eval results", "",
        f"{date.today()} · {n['filters']} filter, {n['cuisine']} cuisine/dish, {n['name']} name queries "
        f"([generated.jsonl](generated.jsonl)) · embeddings `{embed.EMBED_MODEL}` · reranker `{embed.RERANK_MODEL}` "
        "· latency includes the Jina API calls and Postgres.", "",
        "| stage | filters: correct@10 | filters: zero-result | cuisine: recall@10 | cuisine: nDCG@10 "
        "| name: hit@1 | name: MRR | p50 ms | p95 ms |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for stage, rows in out.items():
        ms = [r[2] for r in rows]
        lines.append(
            f"| {stage} | {of(rows, 'filters', 'correct'):.3f} | {of(rows, 'filters', 'zero'):.1%} "
            f"| {of(rows, 'cuisine', 'recall'):.3f} | {of(rows, 'cuisine', 'ndcg'):.3f} "
            f"| {of(rows, 'name', 'hit1'):.3f} | {of(rows, 'name', 'mrr'):.3f} "
            f"| {pct(ms, 50):.0f} | {pct(ms, 95):.0f} |")
    return "\n".join(lines) + "\n"


def breakdown_md(out):
    """Cuisine recall@10 by phrasing type, and name hit@1 by variant: where the stages differ."""
    from .testset import CUISINES

    def phrasing(it):   # phrasings are listed as: tag word, English dish(es), German word
        phs = CUISINES[it["target"]][1]
        i = phs.index(it["plan"]["soft"])
        return "tag word" if i == 0 else "German word" if i == len(phs) - 1 else "English dish"
    f = [(it, hits) for it, hits, _, _ in out["hybrid"] if it["kind"] == "filters"]
    ceiling = mean([min(K, len(it["relevant"])) / len(hits) for it, hits in f if hits])
    few = mean([len(it["relevant"]) < K for it, _ in f])
    lines = ["", "## Breakdown", "",
             f"Filters: the best possible correct@10 is {ceiling:.3f}: in {few:.0%} of queries fewer than 10 places "
             "have every filter confirmed, so the rest of the top 10 is places with unknown hours or attributes "
             "(tier 2). Every tier-1 result is relevant.", "",
             "| stage | recall@10: tag word | English dish | German word | name hit@1: partial | typo |",
             "|---|---|---|---|---|---|"]
    for stage, rows in out.items():
        cu = {p: mean([s["recall"] for it, _, _, s in rows if it["kind"] == "cuisine" and phrasing(it) == p])
              for p in ("tag word", "English dish", "German word")}
        nm = {h: mean([s["hit1"] for it, _, _, s in rows if it["kind"] == "name" and it["how"] == h])
              for h in ("partial", "typo")}
        lines.append(f"| {stage} | {cu['tag word']:.3f} | {cu['English dish']:.3f} | {cu['German word']:.3f} "
                     f"| {nm['partial']:.3f} | {nm['typo']:.3f} |")
    return "\n".join(lines) + "\n"


def examples_md(out, items, ids):
    lines = ["# Example queries", "", "Top 5 per stage. ✓ = in the relevant set. Generated by `cityscout.evals`.", ""]
    for qid in ids:
        it = items[qid]
        lines += [f"## {it['kind']} · query {qid}", "", "```json", json.dumps(it["plan"], ensure_ascii=False), "```", "",
                  f"{len(it['relevant'])} relevant" + (f" (target cuisine: {it['target']})" if "target" in it else "")
                  + (f" (place: {it['name']})" if "name" in it else ""), ""]
        stages = ["hybrid"] if it["kind"] == "filters" else STAGES   # no soft text: every stage is the same
        for stage in stages:
            _, hits, ms, _ = out[stage][qid]
            lines += [f"**{stage}**" + (" (same for every stage: no soft text)" if it["kind"] == "filters" else "")
                      + f" · {ms:.0f} ms", "", "| # | place | score | tier | why | |", "|---|---|---|---|---|---|"]
            for i, h in enumerate(hits[:5], 1):
                why = "; ".join(x for x in (h.why, f"{h.dist_m} m" if h.dist_m is not None else "") if x)
                lines.append(f"| {i} | {h.name or '(no name)'} | {h.score:.3f} | {h.tier} | {why} "
                             f"| {'✓' if h.id in it['relevant'] else ''} |")
            lines.append("")
    return "\n".join(lines)


def pick_examples(out, items):
    """One per kind: a filters query with must-haves, and the cuisine/name queries where stages disagree most."""
    f = next(it["id"] for it in items if it["kind"] == "filters" and it["plan"]["must_have"] and len(it["relevant"]) >= 3)

    def spread(it, key):
        vals = [out[s][it["id"]][3][key] for s in STAGES]
        return max(vals) - min(vals)
    c = max((it for it in items if it["kind"] == "cuisine" and it["plan"]["soft"][0].isupper()),
            key=lambda it: spread(it, "recall"))["id"]
    n = max((it for it in items if it["kind"] == "name"), key=lambda it: spread(it, "mrr"))["id"]
    return [f, c, n]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    slug = sys.argv[1] if len(sys.argv) > 1 else "berlin"
    items = [json.loads(line) for line in (EVALS / "generated.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [it["id"] for it in items] == list(range(len(items)))
    n = {k: sum(it["kind"] == k for it in items) for k in ("filters", "cuisine", "name")}
    with db.connect() as conn:
        out = run(conn, db.load_city(slug)["slug"], items)
    # Keep the handwritten "## Notes" section of the previous file.
    old = (EVALS / "results.md").read_text(encoding="utf-8") if (EVALS / "results.md").exists() else ""
    notes = old[old.index("\n## Notes"):] if "\n## Notes" in old else ""
    (EVALS / "results.md").write_text(results_md(out, n) + breakdown_md(out) + notes, encoding="utf-8", newline="\n")
    (EVALS / "examples.md").write_text(examples_md(out, items, pick_examples(out, items)), encoding="utf-8", newline="\n")
    print((EVALS / "results.md").read_text(encoding="utf-8"))
