# CityScout

Ask for a place to eat or drink in Berlin in plain language, in English or German, and get a short answer on a map. Every claim in the answer ("open now", "has Wi-Fi") is checked against the data before you see it.

- *"Quiet café open right now in Kreuzberg with Wi-Fi."*
- *"Vegan dinner near Warschauer Str. still open at 22:30."*
- *"Somewhere with outdoor seating for Sunday brunch in Neukölln."*

**Live:** https://city-scout-eight.vercel.app/ (free-tier APIs, so it may say the daily quota is used up).

![CityScout demo: a question answered with numbered pins, a follow-up that adds outdoor seating, and a "which Hauptstraße?" choice](docs/demo.gif)

*Recorded on the live site (waiting time cut): ask → answer with checked claims and pins → follow-up → clarify an ambiguous street.*

It's a personal side project, built in five milestones to learn how a real retrieval-plus-agent system is put together, measured and shipped.

---

## What I learned by building it

| area | what I can now do | where it is |
|---|---|---|
| **Geodata engineering** | Parse a whole city's OpenStreetMap extract in one streaming pass (pyosmium) and turn messy tags into clean columns: yes/no/unknown attributes, cuisines, addresses and data freshness. Load it into PostGIS with areas (districts, neighborhoods) and "near X" anchors (stations merged by name, Kiez points, street clusters). Write coverage checks in SQL. | `ingest.py`, `normalize.py`, `schema.sql`, [coverage report](docs/reports/berlin-coverage.md) |
| **Opening hours** | Turn OSM `opening_hours` strings into a 672-bit week (15-minute slots) stored per place, so "open Sunday 11:00" is one bit lookup. Handle after-midnight hours, unparseable values and "unknown ≠ closed". | `hours.py`, `tests/test_hours.py` |
| **Search and retrieval (RAG)** | Build hybrid search: Postgres full-text (keyword) plus pgvector embeddings, fused with reciprocal rank fusion, with a cross-encoder reranker used only where it pays off (name searches). Rank by text relevance or by "confirmed facts first", depending on the question. | `retrieve.py`, `embed.py` |
| **Measuring retrieval** | Generate a labeled test set from the data itself (filter, cuisine and name queries with exactly known answers). Report recall@10, nDCG@10, hit@1, MRR and latency per stage (keyword → vector → hybrid → rerank), and check that the eval's idea of "relevant" doesn't hide a ranking bug. | `testset.py`, `evals.py`, [results](evals/results.md) |
| **LLM agents** | Build a LangGraph flow (understand → retrieve → clarify? → answer) with Postgres checkpoints, so follow-ups ("something closer?", "and with outdoor seating?") edit the previous plan. Pause with `interrupt` to ask "which Hauptstraße?" and resume on the reply. | `agent.py` |
| **Structured output and grounding** | Have the LLM return Pydantic-validated JSON (a query plan; an answer with claimed facts per place). Resolve relative times ("tonight", "Sunday brunch") in code, not in the model. Check every claim against the record, retry once with the errors, and fall back to a template answer. Let code write the counts and labels, so the model has little to get wrong. | `agent.py` (`claim_check`, `resolve_when`), `tests/test_agent.py` |
| **Working with an LLM API** | Use the Gemini API (`google-genai`) well: check finish reasons and blocked or empty replies, back off on rate limits, fail fast on a daily quota, and escalate from a cheap to a heavy model only when output is invalid. Pick models from the live model list, and log tokens and cost per call. | `llm.py` |
| **LLM cost engineering** | Measure each cost lever before keeping it. Prompt fixes gave the real quality gain (plans 53 → 57 of 58 correct). A plan cache keyed on the *resolved* plan, answer language and 15-minute slot makes repeat questions cost about ⅓ and answer in half the time. Implicit prompt caching worked but raised cost 49%, and a routing rule fixed 0 of 20 cases, so both were dropped, with the numbers to show why. | [agent results](evals/agent_results.md), [cache results](evals/cache_results.md), [lookup results](evals/lookup_results.md) |
| **Agent evals** | A handwritten set of 58 questions (64 turns) with expected plans. Report plan accuracy per field, whether clarifying questions are asked exactly when needed, claim-check pass rate, zero results, latency p50/p95, tokens and cost per turn. Use a fixed "now" so time answers are reproducible. | `evals_agent.py`, [handwritten.jsonl](evals/handwritten.jsonl) |
| **Observability** | Trace every question in Langfuse: one trace per turn, with each model call as a generation (tokens, cost) and each retrieval stage and cache lookup as a span. | `trace.py` |
| **Deploying a Python AI app** | Ship FastAPI as a Vercel function, with Neon Postgres (PostGIS + pgvector) through the Vercel Marketplace. Replace 1.6 GB of local ONNX models with hosted APIs (Jina embeddings and rerank), re-embed the data and re-run the evals to prove quality held. Keep the bundle small, fit a turn into the function time limit, keep secrets out of git, and protect a free quota with a firewall rate limit. | `pyproject.toml`, `vercel.json`, [deploy section](#deploy) |
| **Frontend** | A single-file Leaflet page with a chat panel, numbered pins linked to place cards, clarify options as buttons, light and dark modes, and a pixel-town look. | `static/index.html` |
| **How I worked** | Design doc first, then milestone handoff docs (context, ground rules, scope, "done when"). Each milestone was built on its own branch in its own Claude Code session, then reviewed: run the tests and evals, probe real queries, verify a suspected bug before claiming it, then make small fixes and merge. | [design](docs/design.md), [milestones](docs/milestones/), [handoff](docs/main-session-handoff.md) |

## How it works

```
question ──► understand (Gemini Flash-Lite → QueryPlan JSON: where, categories, open_at, must-haves, soft text, language)
                │
                ▼
            retrieve ── resolve "where" (area, station, Kiez or street; ambiguous/unknown → clarify ─► asks the user)
                │       plan cache hit? → done
                │       filters in SQL (PostGIS distance, hours bit, attributes) → hybrid score → rerank (names only)
                ▼
            answer (Gemini → place IDs + claimed facts) → claim check against the records → retry / template
                │
                ▼
            markdown answer + places on the map; state saved per thread (follow-ups work)
```

- **Data:** OpenStreetMap only (about 14k places, 97 neighborhoods, 9.4k "near" anchors for Berlin). Unknown hours or attributes are allowed but rank lower, and the answer says "confirmed for N of M".
- **Stack:** Python 3.13 (uv), Postgres with PostGIS, pgvector and pg_trgm, LangGraph, Gemini (`gemini-3.5-flash-lite` cheap, `gemini-3.8-flash` heavy), Jina embeddings (`jina-embeddings-v5-text-small`) and reranker (`jina-reranker-v2-base-multilingual`), Langfuse, FastAPI, Leaflet.
- The full design and every decision: [docs/design.md](docs/design.md).

## Results

| what | number |
|---|---|
| Plans fully correct (handwritten set) | 57 / 58 |
| Clarifying question asked when needed / when not needed | 5 / 5 and 0 / 53 |
| Claim check passes on first try | 59 / 59 |
| Cuisine search recall@10 / nDCG@10 (hybrid) | 0.758 / 0.674 |
| Name search hit@1 (rerank) | 0.96 |
| Cost per question at paid-tier prices | ~$0.0017 (≈ ⅓ of that on a plan-cache hit) |
| Latency per question (local, p50 / p95) | 2.4 s / 4.1 s |

Details: [retrieval](evals/results.md) · [agent](evals/agent_results.md) · [plan cache](evals/cache_results.md).

## Repo map

| path | what |
|---|---|
| `cities/berlin.toml` | The city as config: extract URL, boundary, timezone, admin levels, categories |
| `src/cityscout/ingest.py`, `normalize.py`, `hours.py` | OSM → Postgres |
| `src/cityscout/embed.py`, `retrieve.py`, `plan.py` | Place documents, embeddings, hybrid retrieval, the `QueryPlan` |
| `src/cityscout/agent.py`, `llm.py`, `trace.py` | LangGraph agent, Gemini client, Langfuse |
| `src/cityscout/web.py`, `static/index.html` | FastAPI app and the map page |
| `src/cityscout/evals*.py`, `testset.py`, `evals/` | Test sets, eval runners and results |
| `docs/` | Design, milestone handoffs, spike and coverage reports |

## Run locally

Needs Python 3.13 with [uv](https://docs.astral.sh/uv/), and Docker Desktop. Copy `.env.example` to `.env` and fill in `GEMINI_API_KEY` and `JINA_API_KEY`; the Langfuse keys are optional (tracing is off without them).

```powershell
docker compose up -d --build --wait                      # Postgres + PostGIS + pgvector on port 5433
uv sync --extra ingest
uv run --extra ingest python -m cityscout.ingest berlin  # downloads the extract, loads places (~2 min)
uv run python -m cityscout.embed berlin                  # place documents + embeddings
uv run python -m cityscout.web                           # http://127.0.0.1:8000
```

Other commands:

```powershell
uv run --extra ingest pytest -q                 # tests (logic that is easy to get wrong)
uv run python -m cityscout.report berlin        # docs/reports/berlin-coverage.md
uv run python -m cityscout.evals berlin         # retrieval evals -> evals/results.md
uv run python -m cityscout.evals_agent          # agent evals -> evals/agent_results.md (~130 paced calls)
uv run python -m cityscout.evals_cache          # plan cache -> evals/cache_results.md
uv run python -m cityscout.agent                # console chat on one thread
```

The free Gemini tier has daily limits: a full agent eval run uses a good part of a day's quota.

## Deploy

- **Where:** the page and `/ask` run as one Python function on **Vercel**, and the database is **Neon** Postgres (added through the Vercel Marketplace). The install is only `[project] dependencies`: no osmium, fastembed or onnxruntime.
- **Config:** `[tool.vercel] entrypoint` in `pyproject.toml` points at `src/cityscout/web.py:app`, and `vercel.json` gives the function 90 s.
- **Env vars on Vercel:** `DATABASE_URL` (Neon **pooled** URL), `GEMINI_API_KEY`, `JINA_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`. Keep the values in `.env.production`, which is gitignored.
- **Load the database:** run `ingest` and `embed` locally. Set `$env:NEON` to the **unpooled** Neon URL, then copy the schema and the data tables:

  ```powershell
  docker compose exec -T -e NEON db sh -c 'psql "$NEON" -v ON_ERROR_STOP=1' < src/cityscout/schema.sql
  docker compose exec -T -e NEON db sh -c 'pg_dump -U cityscout --data-only -t places -t areas -t anchors cityscout | psql "$NEON" -v ON_ERROR_STOP=1'
  ```

- **Redeploy:** push to `main` to deploy production (other branches get preview URLs), or run `vercel --prod`.
- **Quota guard:** a Vercel Firewall rule limits `POST /ask` to 20 per IP per hour. When the daily Gemini quota runs out, the page says so.

## Adding a city

Copy `cities/berlin.toml` and set the extract URL, boundary relation ID, timezone, country code, center, a holiday-free reference Monday and the admin levels. The understand prompt has a few Berlin nicknames ("Kotti") and German grammar hints, which a new city would want its own versions of.

---

Data © OpenStreetMap contributors, ODbL.
