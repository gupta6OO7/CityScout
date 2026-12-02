# Retrieval eval results

2026-12-03 · 100 filter, 150 cuisine/dish, 50 name queries ([generated.jsonl](generated.jsonl)) · embeddings `jina-embeddings-v5-text-small` · reranker `jina-reranker-v2-base-multilingual` · latency includes the Jina API calls and Postgres.

| stage | filters: correct@10 | filters: zero-result | cuisine: recall@10 | cuisine: nDCG@10 | name: hit@1 | name: MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| keyword | 0.777 | 0.0% | 0.451 | 0.424 | 0.520 | 0.573 | 2 | 52 |
| vector | 0.777 | 0.0% | 0.747 | 0.647 | 0.920 | 0.949 | 569 | 726 |
| hybrid | 0.777 | 0.0% | 0.758 | 0.674 | 0.920 | 0.940 | 570 | 827 |
| rerank | 0.777 | 0.0% | 0.712 | 0.653 | 0.960 | 0.980 | 1165 | 1433 |

## Breakdown

Filters: the best possible correct@10 is 0.777: in 82% of queries fewer than 10 places have every filter confirmed, so the rest of the top 10 is places with unknown hours or attributes (tier 2). Every tier-1 result is relevant.

| stage | recall@10: tag word | English dish | German word | name hit@1: partial | typo |
|---|---|---|---|---|---|
| keyword | 0.840 | 0.221 | 0.279 | 1.000 | 0.351 |
| vector | 0.866 | 0.600 | 0.772 | 0.923 | 0.919 |
| hybrid | 0.879 | 0.630 | 0.763 | 1.000 | 0.892 |
| rerank | 0.875 | 0.511 | 0.746 | 0.923 | 0.973 |

## Notes

Handwritten; `cityscout.evals` keeps this section when it rewrites the tables above.

- **Ranking:** cuisine and name queries use `soft_kind="match"`: text relevance first, confirmed hours/attributes only break ties (they show as labels). `soft_kind="vibe"` and filter-only queries rank confirmed places first.
- **Cuisine relevance** = has the cuisine and isn't excluded (closed / tagged no). For nDCG, a match with every filter confirmed counts 2, one with unknown hours or attributes counts 1. 30% of cuisine queries carry a required attribute. These numbers are lower than the first M2 run because the relevant sets are larger and harder; the two runs aren't comparable.
- **Filters** are the same in every stage (no soft text, so no scoring). Nothing returns zero results, because unknown hours and attributes are allowed. correct@10 sits at its ceiling: every tier-1 place is relevant; the rest of the top 10 is tier 2 because the data has fewer than 10 confirmed matches.
- **Keyword** finds the tag word but not dishes or German words, which don't appear in the short place document ("döner" ≠ `kebab`). It handles partial names but not typos.
- **Vector** (M2 numbers, multilingual-e5-small) adds the most: German words 0.28 → 0.66, name typos 0.35 → 0.84. English dish names stay weak ("tonkotsu", "injera", "bibimbap" don't map to the cuisine tag).
- **Hybrid** (RRF) is the best value: small gains over vector on every column at ~30 ms.
- **Rerank** (M2 numbers; jina-reranker-v2-base-multilingual on the hybrid top 30) improves nDCG (0.58 → 0.62) and fixes typos (1.00), but costs ~1 s per query on CPU and slightly hurts partial names. For M3: rerank only when it pays off (names), not for plain cuisine words.

### M5: Jina API embeddings vs local e5 (2026-12-03)

The tables above use `jina-embeddings-v5-text-small` (1024 dims, Jina API) and the same reranker through the Jina API. Gemini embeddings were the plan, but the free tier embeds only 1,000 texts a day. Before, with local `intfloat/multilingual-e5-small` (384 dims) and the local ONNX reranker (2026-12-02):

| stage | filters: correct@10 | filters: zero-result | cuisine: recall@10 | cuisine: nDCG@10 | name: hit@1 | name: MRR | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|---|
| keyword | 0.777 | 0.0% | 0.451 | 0.424 | 0.520 | 0.573 | 3 | 56 |
| vector | 0.777 | 0.0% | 0.651 | 0.546 | 0.880 | 0.923 | 19 | 264 |
| hybrid | 0.777 | 0.0% | 0.670 | 0.581 | 0.940 | 0.957 | 27 | 332 |
| rerank | 0.777 | 0.0% | 0.667 | 0.620 | 0.980 | 0.990 | 994 | 1250 |

| stage | recall@10: tag word | English dish | German word | name hit@1: partial | typo |
|---|---|---|---|---|---|
| vector | 0.855 | 0.437 | 0.656 | 1.000 | 0.838 |
| hybrid | 0.884 | 0.465 | 0.656 | 1.000 | 0.919 |
| rerank | 0.877 | 0.435 | 0.686 | 0.923 | 1.000 |

- Cuisine gets clearly better: hybrid recall@10 0.670 → 0.758, nDCG 0.581 → 0.674, mostly from English dish names (0.47 → 0.63) and German words (0.66 → 0.76).
- Names lose a little: hybrid hit@1 0.94 → 0.92 (one query in 50), rerank 0.98 → 0.96. Partial names are back to 1.00 in hybrid; typos dip 0.92 → 0.89.
- On cuisine, rerank now hurts (recall 0.758 → 0.712), so the agent's rule stays: rerank only name searches.
- Latency: each vector/hybrid query now pays one Jina embedding call (~550 ms p50 from here), and rerank one more (~600 ms) instead of ~1 s of local CPU.
