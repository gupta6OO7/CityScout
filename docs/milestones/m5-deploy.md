# Milestone 5: Deploy on Vercel

**Handoff doc for a fresh session.** Read `docs/design.md`, then `README.md`. M1–M4 and the page redesign are merged on `main`. The app is FastAPI (`src/cityscout/web.py`: `GET /` serves `static/index.html`, `POST /ask` runs the LangGraph agent in `agent.py`) over Postgres with PostGIS, pgvector and pg_trgm. Today everything runs locally: Postgres in docker compose, and two local ONNX models through fastembed. (The second-city milestone was dropped.)

## Goal

CityScout runs at a public Vercel URL, with managed cloud services for everything stateful or heavy. Answers are as good as locally, checked with the retrieval evals.

## Target setup

| piece | where | notes |
|---|---|---|
| Page + `/ask` | **Vercel**, Python runtime (FastAPI) | One function. No ML models in the bundle. |
| Database | **Neon** Postgres (free tier, added through the Vercel Marketplace so `DATABASE_URL` is set for you) | Supports PostGIS, pgvector, pg_trgm. The local DB is 91 MB (places 45 MB, anchors 17 MB), which fits the 0.5 GB free tier. The LangGraph checkpoints and the plan cache live here too. |
| Query embeddings | **Gemini embedding API** (same `GEMINI_API_KEY`) | Replaces local `multilingual-e5-small` (465 MB). The place vectors must be re-embedded with the same model. |
| Rerank (name searches only) | **Jina AI rerank API**, same `jina-reranker-v2-base-multilingual` model | Replaces the local 1.1 GB model with the same model, so quality is unchanged. Optional: without `JINA_API_KEY`, skip the rerank. |
| LLM, tracing | Gemini, Langfuse Cloud | Already cloud; unchanged. |

Why not the local models on Vercel: a Vercel function bundle is limited to a few hundred MB, and the two models are ~1.6 GB together, plus slow cold starts.

## Ground rules

- Side project: small and readable. Keep the code path the same locally and in the cloud. The only switch is env vars; no "cloud mode" abstractions.
- Look up current docs (context7 or official) before writing config: Vercel's Python/FastAPI runtime (entrypoint detection, `vercel.json`, bundle size limit, max duration), the Neon Marketplace integration, Gemini embeddings (model name, `task_type`, output dimensions, batch size, free-tier limits), and the Jina rerank API. Don't write these from memory.
- Secrets: the user fills in `.env.production` (gitignored; template already in the repo root) and adds the values to Vercel. Never print, log or commit values. Signing in to Vercel, Neon and Jina, and creating keys, is the user's to do; ask them when needed. Don't do it for them.
- Free tier: Gemini has daily request limits per model (embedding requests count separately from chat). Re-embedding ~14k places must be batched and paced. If a daily limit stops it, stop and report; don't loop.
- Work on a branch `m5-deploy`. Ask the user before pushing it (pushing triggers a Vercel preview deploy once the repo is connected). Don't merge.

## What to build

1. **Split dependencies.** Runtime (Vercel) needs: fastapi, psycopg, pydantic, google-genai, langgraph + postgres checkpointer, langfuse, python-dotenv, tzdata, plus whatever `hours.py`/`plan.py` need at query time (check whether `opening-hours-py` is used at runtime or only in ingest). Ingest-only: osmium, opening-hours-py if ingest-only, fastembed (keep it for local runs only if still used). Use a dependency group or extra so the Vercel install stays small. Check the bundle size against Vercel's limit.

2. **Embeddings → Gemini.** In `embed.py`: `embed_query()` and the document embedding in `sync()` call the Gemini embedding model, with the retrieval task types for query and document. Pick an output dimension (e.g. 768) and change the vector column and index in `schema.sql`. `embed_hash` already includes the model name, so `sync()` re-embeds everything once. Drop the e5 `"query: "`/`"passage: "` prefixes.

3. **Rerank → Jina API.** `reranker().rerank(...)` in `retrieve.py:146` calls the Jina rerank endpoint with the same model when `JINA_API_KEY` is set; otherwise name searches use the hybrid order. One small function; time out quickly (a few seconds) and fall back to the hybrid order on error.

4. **Quality check.** Re-run `uv run python -m cityscout.evals berlin` (retrieval evals) after re-embedding and compare every stage row with the current `evals/results.md`. If recall or nDCG drops noticeably (more than a few points), stop and report the numbers before deploying. One agent eval run is optional: mind the quota.

5. **Database in Neon.**
   - The user creates the Neon database through the Vercel Marketplace; enable `postgis`, `vector`, `pg_trgm`.
   - Load the data: easiest is re-embedding locally (step 2), then `pg_dump` the local DB (schema + data for places, areas, anchors and the rest of the app tables; skip checkpoints and plan_cache) and restore into Neon. Running ingest straight against Neon also works. Use the direct (unpooled) URL for the restore.
   - The app uses the **pooled** URL. Check that psycopg works with Neon's pooler: `agent._graph()` already sets `prepare_threshold=0` for the checkpointer; check `db.connect()` too.

6. **Vercel app.**
   - Make FastAPI deployable the way current Vercel docs say (entrypoint, static file serving for `index.html`, Python version 3.13 if supported).
   - Set the function's max duration high enough for a slow turn (~10–20 s with retries).
   - Connections are opened at import (`agent._graph()`, cached); make sure a cold start works and nothing writes to the filesystem outside `/tmp`. The checkpointer's `setup()` should not run DDL on every cold start if it's slow; measure.
   - `ask()` uses the server's local time for "now" (`agent.local_now()` uses the city timezone, so UTC servers are fine; verify).

7. **Protect the free quota.** The site is public and every question spends Gemini free-tier requests. Add a Vercel firewall rate-limit rule on `POST /ask` (e.g. 20 per IP per hour; a dashboard setting, not code) and describe it in the README. The page already shows a friendly message when the daily quota is used up.

8. **README:** a short "Deploy" section: services, env vars (names only), how to load the DB, how to redeploy.

## Out of scope

- A second city, custom domain, auth, paid tiers, CI pipelines beyond Vercel's Git integration.
- Changing the agent, prompts or ranking (other than the embedding swap).

## Done when

- The public Vercel URL answers the three example questions from the design, including a clarify choice and a follow-up, with places on the map. Show screenshots.
- Retrieval eval numbers with Gemini embeddings are in `evals/results.md`, next to the old e5 rows.
- Cold-start and warm latency for one question are measured and reported.
- The Vercel install has no osmium, fastembed or onnxruntime; the bundle is under the limit.
- No secrets in git (`git diff main --stat` shows no env files besides `.env.example`).

## Output

Your final message: under 300 words with the URL, what changed, the before/after retrieval numbers, latency (cold and warm), anything the user still has to click in a dashboard, and open questions. I will paste it back into the main session.
