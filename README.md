# CityScout

A local discovery agent that answers questions about places in plain language. See [docs/design.md](docs/design.md).

Milestone 1 (data) is in place: OpenStreetMap places, areas and "near X" anchors in Postgres, plus a coverage report.

## Getting started

Needs Python 3.13 with [uv](https://docs.astral.sh/uv/), and Docker Desktop.

```powershell
copy .env.example .env
docker compose up -d --build --wait
uv sync
uv run python -m cityscout.ingest berlin
uv run python -m cityscout.report berlin
```

- `docker compose up` starts Postgres with PostGIS and pgvector, on port 5433.
- `ingest` downloads the Geofabrik extract into `data/` if it's missing, applies `src/cityscout/schema.sql` and loads places, areas and anchors. It takes about 2 minutes. You can re-run it: places whose content hash hasn't changed are skipped, and places that left the extract are deleted.
- `report` writes [docs/reports/berlin-coverage.md](docs/reports/berlin-coverage.md), including the results of the checks in [sql/checks.sql](sql/checks.sql).
- `uv run python -m cityscout.db` applies the schema on its own, and `uv run pytest` runs the tests.

## Retrieval and evals (milestone 2)

```powershell
uv run python -m cityscout.embed berlin      # place documents, full-text vectors, embeddings
uv run python -m cityscout.testset berlin    # regenerate evals/generated.jsonl (seed 42)
uv run python -m cityscout.evals berlin      # writes evals/results.md and evals/examples.md
```

- `retrieve(conn, city, plan, k=10, stage=...)` in `src/cityscout/retrieve.py` takes a `QueryPlan` (`plan.py`) and returns ranked places. `stage` is `keyword`, `vector`, `hybrid` or `rerank`. An ambiguous "near" name raises `plan.Ambiguous`, which carries the candidates.
- `embed` builds a short document per place (name, category words, cuisine, confirmed attributes) and a `simple` + `unaccent` tsvector, and embeds it with **intfloat/multilingual-e5-small**: 384 dimensions, ~470 MB ONNX, run through fastembed. It only embeds rows whose `sha1(model + document)` changed. A run from scratch over 14.0k places takes ~90 s on CPU, and a no-op re-run takes under 1 s.
- The reranker is **jinaai/jina-reranker-v2-base-multilingual** (~1.1 GB ONNX). It reorders the hybrid top 30 in ~0.6–1 s on CPU. We also tried `BAAI/bge-reranker-v2-m3-int8` (0.57 GB): it was ~25% slower, about equal on names and slightly worse on cuisine.
- On the first run, fastembed downloads the models into `%TEMP%\fastembed_cache` (~1.6 GB). Set `FASTEMBED_CACHE_PATH` to keep them somewhere else.
- Results: [evals/results.md](evals/results.md), examples: [evals/examples.md](evals/examples.md).

## Adding a city

Copy `cities/berlin.toml`, then set the extract URL, the city's boundary relation id, timezone, country code, center, a holiday-free reference Monday and the admin levels. Nothing in the code is Berlin-specific.

Data © OpenStreetMap contributors, ODbL.
