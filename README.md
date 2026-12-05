# CityScout

A local discovery agent that answers questions about places in plain language. See [docs/design.md](docs/design.md).

Milestone 1 (data) is in place: OpenStreetMap places, areas and "near X" anchors in Postgres, plus a coverage report.

## Getting started

Needs Python 3.13 with [uv](https://docs.astral.sh/uv/), and Docker Desktop.

```powershell
copy .env.example .env
docker compose up -d --build --wait
uv sync --extra ingest
uv run --extra ingest python -m cityscout.ingest berlin
uv run python -m cityscout.report berlin
```

- `docker compose up` starts Postgres with PostGIS and pgvector, on port 5433.
- `ingest` downloads the Geofabrik extract into `data/` if it's missing, applies `src/cityscout/schema.sql` and loads places, areas and anchors. It takes about 2 minutes. You can re-run it: places whose content hash hasn't changed are skipped, and places that left the extract are deleted.
- `report` writes [docs/reports/berlin-coverage.md](docs/reports/berlin-coverage.md), including the results of the checks in [sql/checks.sql](sql/checks.sql).
- `uv run python -m cityscout.db` applies the schema on its own, and `uv run --extra ingest pytest` runs the tests. The `ingest` extra (osmium, opening-hours-py) is only needed to load OSM data; the web app runs without it.

## Retrieval and evals (milestone 2)

```powershell
uv run python -m cityscout.embed berlin      # place documents, full-text vectors, embeddings
uv run python -m cityscout.testset berlin    # regenerate evals/generated.jsonl (seed 42)
uv run python -m cityscout.evals berlin      # writes evals/results.md and evals/examples.md
```

- `retrieve(conn, city, plan, k=10, stage=...)` in `src/cityscout/retrieve.py` takes a `QueryPlan` (`plan.py`) and returns ranked places. `stage` is `keyword`, `vector`, `hybrid` or `rerank`. An ambiguous "near" name raises `plan.Ambiguous`, which carries the candidates.
- `embed` builds a short document per place (name, category words, cuisine, confirmed attributes) and a `simple` + `unaccent` tsvector, and embeds it with **jina-embeddings-v5-text-small** through the Jina API (1024 dimensions, `retrieval.passage` for places, `retrieval.query` for questions; needs `JINA_API_KEY`). It only embeds rows whose `sha1(model + document)` changed. Until M5 this was the local `intfloat/multilingual-e5-small` through fastembed; Gemini embeddings were tried, but the free tier embeds only 1,000 texts a day.
- The reranker is **jina-reranker-v2-base-multilingual** through the Jina API (until M5 the same model ran locally as ONNX). It reorders the hybrid top 30 for name searches, with a 4 s timeout; without a key or on an error, the hybrid order stands.
- Results: [evals/results.md](evals/results.md), examples: [evals/examples.md](evals/examples.md).

## Run the agent (milestone 3)

Needs `GEMINI_API_KEY` in `.env`; `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` turn on tracing (without them it's off and everything else works).

```powershell
uv run python -m cityscout.web            # map page on http://127.0.0.1:8000
uv run python -m cityscout.evals_agent    # writes evals/agent_results.md (~130 paced calls, ~12 min)
```

- `src/cityscout/agent.py` is a LangGraph flow: `understand` (question + previous plan + local time → `QueryPlan`) → `retrieve` (hybrid; rerank only for `soft_kind="name"`) → `answer`. When a place name is ambiguous (8 Hauptstraßen) or unknown, `retrieve` routes to `clarify`, which pauses with `interrupt` and offers the candidates; the next message on the thread resumes it. State is checkpointed in Postgres (`PostgresSaver`, same database), keyed by thread id, so follow-ups ("something closer?") edit the previous plan, even after a restart.
- Relative times are resolved in code: the model returns a day (`today`, `tomorrow`, `Mo`…) and a time (`now`, `HH:MM` or `breakfast`/`brunch`/`lunch`/`afternoon`/`dinner`/`tonight`/`late`).
- The answer is structured output (place id, sentence, claimed facts). `claim_check` compares every claim with the record; on failure the model retries once with the errors, then a template answer is used. The confirmed counts ("Wi-Fi confirmed for 2 of 6"), stale-hours flags and the district/neighborhood note are written by code.
- Models (`src/cityscout/llm.py`), picked from the live model list on 2026-12-02: cheap **gemini-3.5-flash-lite** (thinking minimal) for everything; heavy **gemini-3.8-flash** (thinking low) only when the cheap model's output is blocked or invalid. Each call logs tokens, cost at paid-tier prices ($0.30/$2.50 and $0.75/$3.75 per 1M in/out) and latency, and is a Langfuse generation inside one trace per question.
- `uv run python -m cityscout.agent` is a small console chat on one thread. Results: [evals/agent_results.md](evals/agent_results.md).

## Cost levers (milestone 4)

```powershell
uv run python -m cityscout.evals_agent --variant "name"   # adds a row to the before/after table (evals/m4_runs.json)
uv run python -m cityscout.evals_agent --heavy-only       # every call on the heavy model
uv run python -m cityscout.evals_cache                    # plan cache on evals/repeats.jsonl -> evals/cache_results.md
uv run python -m cityscout.evals_lookup                   # place-name resolution, cheap vs heavy -> evals/lookup_results.md
```

- **Plan cache:** answers are stored in `plan_cache` under the resolved plan + answer language + 15-minute slot (`agent.plan_key`); a hit skips retrieval and the answer call. Ingest clears it. `evals_agent` runs with it off unless `--plan-cache`, so the other levers are measured on their own.
- What each lever was worth: [evals/agent_results.md](evals/agent_results.md) (before/after table and notes), design in `docs/design.md` §6–7.

## Adding a city

Copy `cities/berlin.toml`, then set the extract URL, the city's boundary relation id, timezone, country code, center, a holiday-free reference Monday and the admin levels. Nothing in the code is Berlin-specific.

Data © OpenStreetMap contributors, ODbL.

## Deploy (milestone 5)

The page and `/ask` run as one Python function on **Vercel**; the database is **Neon** Postgres (added through the Vercel Marketplace). Embeddings and rerank come from the **Jina** API, the LLM from **Gemini**, tracing from **Langfuse Cloud**. Nothing heavy is bundled: the install is the `[project] dependencies` in `pyproject.toml` (no osmium, fastembed or onnxruntime).

- Config: `[tool.vercel] entrypoint` in `pyproject.toml` points at `src/cityscout/web.py:app`; `vercel.json` gives the function 90 s; the web app retries busy Gemini/Jina calls only twice so a turn fits.
- Env vars on Vercel (Production): `DATABASE_URL` (Neon **pooled** URL, set by the integration), `GEMINI_API_KEY`, `JINA_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`. Keep the values in `.env.production` (gitignored).
- Load the database: run `ingest` and `embed` locally, then apply the schema to Neon and copy the data tables with the **unpooled** URL (`DATABASE_URL_UNPOOLED` in `.env.production`):

  ```powershell
  docker compose exec -T -e NEON db sh -c 'psql "$NEON" -v ON_ERROR_STOP=1' < src/cityscout/schema.sql
  docker compose exec -T -e NEON db sh -c 'pg_dump -U cityscout --data-only -t places -t areas -t anchors cityscout | psql "$NEON" -v ON_ERROR_STOP=1'
  ```

  (set `$env:NEON` to the unpooled URL first). The LangGraph checkpoint tables are created by the app on its first start; `plan_cache` fills itself.
- Redeploy: push to the connected GitHub branch (`main` deploys to production, other branches get preview URLs), or `vercel --prod`.
- Quota guard: the site is public and every question spends free Gemini requests. In the Vercel dashboard, Firewall > Rules, there is a rate-limit rule: `POST` requests to path `/ask`, 20 per IP per hour, action Deny (429). When the daily Gemini quota is used up, the page says so.
