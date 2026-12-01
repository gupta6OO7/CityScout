# Retrieval eval results

2026-12-02 · 100 filter, 150 cuisine/dish, 50 name queries ([generated.jsonl](generated.jsonl)) · embeddings `intfloat/multilingual-e5-small` · reranker `jinaai/jina-reranker-v2-base-multilingual` · latency on CPU, models warm, includes Postgres.

| stage | filters: correct@10 | filters: zero-result | cuisine: recall@10 | cuisine: nDCG@10 | name: hit@1 | name: MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| keyword | 0.777 | 0.0% | 0.510 | 0.460 | 0.480 | 0.517 | 2 | 57 |
| vector | 0.777 | 0.0% | 0.725 | 0.658 | 0.820 | 0.842 | 21 | 274 |
| hybrid | 0.777 | 0.0% | 0.749 | 0.691 | 0.800 | 0.859 | 30 | 348 |
| rerank | 0.777 | 0.0% | 0.763 | 0.693 | 0.980 | 0.987 | 1025 | 1297 |

## Breakdown

Filters: the best possible correct@10 is 0.777: in 82% of queries fewer than 10 places have every filter confirmed, so the rest of the top 10 is places with unknown hours or attributes (tier 2). Every tier-1 result is relevant.

| stage | recall@10: tag word | English dish | German word | name hit@1: partial | typo |
|---|---|---|---|---|---|
| keyword | 0.899 | 0.337 | 0.283 | 1.000 | 0.316 |
| vector | 0.916 | 0.515 | 0.741 | 1.000 | 0.763 |
| hybrid | 0.946 | 0.547 | 0.751 | 1.000 | 0.737 |
| rerank | 0.964 | 0.517 | 0.806 | 1.000 | 0.974 |

## Notes

Handwritten; `cityscout.evals` keeps this section when it rewrites the tables above.

- **Filters** are the same in every stage (no soft text, so no scoring). Nothing returns zero results, because unknown hours and attributes are allowed. correct@10 sits at its ceiling: every tier-1 place is relevant, and the rest of the top 10 is tier 2 only because the data has fewer than 10 confirmed matches. Relevance is computed in Python separately from `retrieve()`'s SQL, so this also checks the plumbing.
- **Keyword** finds the tag word (0.90) but not dishes or German words, because those words don't appear in the ~55-character place document ("döner" ≠ `kebab`). On names it handles partial names but not typos.
- **Vector** (multilingual-e5-small) adds the most: German words go from 0.28 to 0.74 and name typos from 0.32 to 0.76. English dish names stay weak (0.52); "tonkotsu", "injera" or "bibimbap" don't map to the cuisine tag in a 384-dim model.
- **Hybrid** (RRF) is a small gain on cuisine: recall 0.75 vs 0.73, nDCG 0.69 vs 0.66. On names it's about even with vector: hit@1 is lower and MRR higher.
- **Rerank** (jina-reranker-v2-base-multilingual on the hybrid top 30) fixes names (hit@1 0.80 → 0.98) and helps a little on cuisine, mostly German words. It doesn't help English dishes, and it costs ~1 s per query on CPU, against ~30 ms for hybrid. For M3: rerank when the soft text looks like a name, and maybe skip it for plain cuisine words.
- Ranking is tier first, so with `open_at` set, a relevant place with unknown hours ranks below confirmed-open places that don't match. Cuisine relevance therefore counts confirmed values only.
