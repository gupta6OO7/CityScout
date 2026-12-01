# Milestone 2: Retrieval and evals

**Handoff doc for a fresh session.** Read `docs/design.md` first (sections 4 Retrieval and 8 Evals), then skim `docs/reports/berlin-coverage.md`. Milestone 1 is merged: Berlin's places, areas and anchors are in Postgres (`src/cityscout/`, `schema.sql`, `sql/checks.sql` show how to query them).

## Goal

A `retrieve(plan) -> ranked places` function, and an eval that scores it at each stage: keyword only → vector only → hybrid → hybrid + rerank. One results table shows what each stage buys. No LLM, no LangGraph, no UI yet: the input is an already-structured query plan.

## Ground rules

- Side project: small and readable. Plain functions, few files, no abstractions "for later".
- Tests: only for things easy to get wrong (RRF merge, day/time → bit index). The eval itself is the real check.
- Python natively on Windows (uv); Postgres in docker compose as in M1.
- Work on a branch `m2-retrieval`; commit there. Don't push or merge.

## What to build

1. **Query plan model** (Pydantic, used again in M3):
   - `where`: either `{area: str}` or `{near: str, radius_m: int = 800}`.
   - `categories: list[str]` (empty = any), `open_at: {day, time} | None` (local city time), `must_have: list[str]` (wifi, outdoor_seating, vegan, vegetarian, wheelchair), `soft: str | None` (free text: dish, cuisine, name, vibe).
   - Resolving `where`: area by name (neighborhood wins over district, as in the design); `near` by normalized anchor name (station beats kiez beats street). If a name is ambiguous (several street clusters), return the candidates instead of guessing; M3 will ask the user. The test set only uses unambiguous names.
2. **Place document + embeddings:**
   - One short text per place: name, category words, cuisine, attribute words. Keep it as built in the spike (~90 chars).
   - Postgres full-text search on it (`simple` config + `unaccent`; most names are German).
   - Embeddings in a `vector` column, computed locally. **The model must be multilingual** (German names, English and German queries); start with `intfloat/multilingual-e5-small` (mind its `query:`/`passage:` prefixes). Prefer a light runtime (e.g. fastembed/ONNX) if it offers the model; otherwise sentence-transformers. Only embed rows whose content hash changed (store the hash the embedding was made from). No vector index needed at ~14k rows unless it's slow.
3. **`retrieve(plan, k=10, stage=...)`:**
   - Candidates = SQL with the geo filter + category + hours + attributes: closed at `open_at` → excluded, unknown hours allowed; attribute `no` → excluded, unknown allowed.
   - Score candidates by stage: `keyword` (ts_rank), `vector` (cosine), `hybrid` (RRF, k=60), `rerank` (cross-encoder on the hybrid top 30; also multilingual, e.g. `BAAI/bge-reranker-v2-m3` or a smaller multilingual one; pick by CPU latency and say why).
   - Final order: **tier first** (hours confirmed open and all must-haves confirmed yes, then the rest), then the stage's score, then distance for `near` queries. With no `soft` text, skip scoring: tier, then distance (or name for areas).
   - Return place id, name, score, tier and a short "why" (which filters were confirmed).
4. **Generated test set** (`evals/generated.jsonl`, committed, fixed random seed, ~300 queries). Each item: plan + the set of relevant place ids, computed from the data. Three kinds:
   - **filters** (~100): area or near + category + time + 0–2 must-haves, no soft text. Relevant = every place meeting all filters with confirmed values. Checks the plumbing.
   - **cuisine/dish** (~150): filters plus soft text for a cuisine. The soft text comes from a small **handwritten** synonym list (~30 cuisines × a few phrasings: the tag word, an English dish, a German word, e.g. kebab → "döner", "Dönerbude"; vietnamese → "pho", "bánh mì"). Relevant = filtered places whose cuisine contains the target. This is where keyword, vector and rerank should differ.
   - **name** (~50): a place's name, partly or with a small typo, plus its area. Relevant = that one place.
5. **Eval runner** (`uv run python -m cityscout.evals`): runs every stage on the set and writes `evals/results.md`, one row per stage, with per-kind columns:
   - filters: filter correctness@10 (share of returned places that really meet the hard filters, counting unknown as not met) and zero-result rate;
   - cuisine: recall@10 (denominator = min(10, relevant)) and nDCG@10;
   - name: hit@1 and MRR;
   - latency p50/p95 per query.
   Keep the previous results file in git history so we can compare later.

## Out of scope

LLM query parsing, the handwritten natural-language set and query-plan accuracy (all M3), LangGraph, UI, caching.

## Done when

- Embedding all places from scratch, and a no-op re-run, both work; time and model size noted in the README.
- `evals/results.md` has four rows (keyword, vector, hybrid, rerank) and the numbers make sense; a short paragraph under the table explains what each stage bought.
- A few example queries (one per kind) are printed with their top 5 in `evals/examples.md`, so a human can eyeball them.

## Output

Your final message: under 300 words with what was built, the results table, the models chosen (with CPU latency), surprises, and open questions. I will paste it back into the main session.
