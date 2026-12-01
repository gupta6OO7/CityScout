# Retrieval eval results

2026-12-02 · 100 filter, 150 cuisine/dish, 50 name queries ([generated.jsonl](generated.jsonl)) · embeddings `intfloat/multilingual-e5-small` · reranker `jinaai/jina-reranker-v2-base-multilingual` · latency on CPU, models warm, includes Postgres.

| stage | filters: correct@10 | filters: zero-result | cuisine: recall@10 | cuisine: nDCG@10 | name: hit@1 | name: MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| keyword | 0.777 | 0.0% | 0.451 | 0.424 | 0.520 | 0.573 | 3 | 56 |
| vector | 0.777 | 0.0% | 0.651 | 0.546 | 0.880 | 0.923 | 19 | 264 |
| hybrid | 0.777 | 0.0% | 0.670 | 0.581 | 0.940 | 0.957 | 27 | 332 |
| rerank | 0.777 | 0.0% | 0.667 | 0.620 | 0.980 | 0.990 | 994 | 1250 |

## Breakdown

Filters: the best possible correct@10 is 0.777: in 82% of queries fewer than 10 places have every filter confirmed, so the rest of the top 10 is places with unknown hours or attributes (tier 2). Every tier-1 result is relevant.

| stage | recall@10: tag word | English dish | German word | name hit@1: partial | typo |
|---|---|---|---|---|---|
| keyword | 0.840 | 0.221 | 0.279 | 1.000 | 0.351 |
| vector | 0.855 | 0.437 | 0.656 | 1.000 | 0.838 |
| hybrid | 0.884 | 0.465 | 0.656 | 1.000 | 0.919 |
| rerank | 0.877 | 0.435 | 0.686 | 0.923 | 1.000 |

## Notes

Handwritten; `cityscout.evals` keeps this section when it rewrites the tables above.

- **Ranking:** cuisine and name queries use `soft_kind="match"`: text relevance first, confirmed hours/attributes only break ties (they show as labels). `soft_kind="vibe"` and filter-only queries rank confirmed places first.
- **Cuisine relevance** = has the cuisine and isn't excluded (closed / tagged no). For nDCG, a match with every filter confirmed counts 2, one with unknown hours or attributes counts 1. 30% of cuisine queries carry a required attribute. These numbers are lower than the first M2 run because the relevant sets are larger and harder; the two runs aren't comparable.
- **Filters** are the same in every stage (no soft text, so no scoring). Nothing returns zero results, because unknown hours and attributes are allowed. correct@10 sits at its ceiling: every tier-1 place is relevant; the rest of the top 10 is tier 2 because the data has fewer than 10 confirmed matches.
- **Keyword** finds the tag word but not dishes or German words, which don't appear in the short place document ("döner" ≠ `kebab`). It handles partial names but not typos.
- **Vector** (multilingual-e5-small) adds the most: German words 0.28 → 0.66, name typos 0.35 → 0.84. English dish names stay weak ("tonkotsu", "injera", "bibimbap" don't map to the cuisine tag).
- **Hybrid** (RRF) is the best value: small gains over vector on every column at ~30 ms.
- **Rerank** (jina-reranker-v2-base-multilingual on the hybrid top 30) improves nDCG (0.58 → 0.62) and fixes typos (1.00), but costs ~1 s per query on CPU and slightly hurts partial names. For M3: rerank only when it pays off (names), not for plain cuisine words.
