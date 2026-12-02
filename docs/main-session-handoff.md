# Main session handoff

**For a fresh "main" session** that coordinates CityScout. Read this, then `docs/design.md`. You don't build milestones yourself: you write handoff docs, the user runs them in separate sessions, and you review, fix small things, merge and push.

## How we work

1. **Main session** (you) writes a handoff doc in `docs/milestones/` (or `docs/spikes/`). Each one has: context, ground rules, what to build, out of scope, "done when", and the output (a summary of under 300 words for the user to paste back).
2. The user runs it in a **new session** in `Documents\CityScout`: *"Read docs/milestones/<doc>.md and build it."* That session works on its own branch (`m1-data`, `m2-retrieval`, `m3-agent`…), commits there, and doesn't push or merge.
3. When the user says it's done, you **review** the branch:
   - `git log main..<branch>`, `git diff --stat main...<branch>`
   - read the core files and the results docs
   - run the tests and one re-run or eval
   - probe one or two real queries to test suspicions
4. Report the findings, then **ask** before fixing. Make small fixes on the branch, re-run, commit, `git merge --ff-only` into `main`, and push. **Ask before every push**; approval doesn't carry over.
5. Keep docs in sync: fold findings into `docs/design.md` when a milestone changes the design.

**User preferences:**
- Keep things light and understandable. It's a personal side project with no productization plans.
- Never over-engineer and never over-test: tests only for logic that's easy to get wrong.
- Use fresh sessions for each piece of work, to keep context small.
- Ask questions when a decision is the user's to make; otherwise recommend a choice and go.

**Commits:** end messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Repo: https://github.com/gupta6OO7/CityScout (branch `main`).

## Where things stand (2026-12-02)

| Step | State | Notes |
|---|---|---|
| Spike 1: Berlin data | done, merged | `docs/spikes/01-berlin-data-results.md`; scripts in `spikes/01_data/` |
| M1: Data | done, merged | Ingest, schema, coverage report (`docs/reports/berlin-coverage.md`). ~14k places, 97 neighborhoods, ~9.4k street anchors |
| M2: Retrieval and evals | done, merged | `retrieve()`, generated eval set, `evals/results.md` |
| M3: Agent | done, merged | LangGraph agent on Gemini (`gemini-3.5-flash-lite` cheap, `gemini-3.8-flash` heavy), claim check, map page; `evals/agent_results.md`: 91% plans fully correct, claim check 100% first try, ~$0.0016/turn at paid prices. Review fix: sentences may not claim anything the record doesn't say yes to |
| M4: Cost | done, merged | Prompt fixes (plans 53→57/58, +6% cost), plan cache (hit ≈ ⅓ cost, half latency). Prompt caching verified but reverted (needs ≥4,096 tokens; +49% cost); lookup-retry routing dropped (fixed 0/20). Review fix: a daily-quota 429 fails at once with a friendly message instead of ~2 min of retries |
| Page redesign | done, merged (PR #1) | Pixel-town restyle in `static/index.html` |
| M5: Deploy | **handoff written, not started** | `docs/milestones/m5-deploy.md`: Vercel (FastAPI) + Neon Postgres; local ML models swapped for Gemini embeddings and the Jina rerank API; secrets template `.env.production` (gitignored). The second-city milestone was dropped |

## Decisions so far (all in `docs/design.md`)

- **Data and geo:** OpenStreetMap only; Overture is deferred to the second city. No H3: PostGIS does all geo.
- **"Near X":** stations (merged by name within 500 m), Kiez points, and street clusters. Service roads and stubs under 100 m are dropped.
- **Name rules:** a station wins over a street with the same name. A district/neighborhood name clash defaults to the neighborhood, and the answer mentions the district.
- **Hours:** a 672-bit week evaluated over one fixed reference week, plus the after-midnight fix. `hours_state` is ok / unknown / unparsed, and `off` means unknown, not closed. Open end means until midnight.
- **Attributes** are yes / no / unknown. Tagged no is excluded; unknown is allowed but ranks lower, and answers say "confirmed for N".
- **Ranking:** `soft_kind`. Today it's `match` / `vibe`; M3 changes it to `name` / `dish` / `vibe`.
  - `name` and `dish` rank by text relevance first, with tier as a label.
  - `vibe` and filter-only queries put confirmed places first.
  - Rerank only for names: it costs ~1 s on CPU.
- **Models and local ML:** Google Gemini through the `google-genai` SDK, on the free tier: a Flash-Lite-class model (cheap) and a Flash- or Pro-class model (heavy), picked from the live model list at build time. Local `multilingual-e5-small` embeddings and the `jina-reranker-v2-base-multilingual` reranker.
- **Tooling:** Langfuse Cloud free tier for tracing. Web UI is FastAPI plus one `index.html` with Leaflet. Python runs natively on Windows; Postgres (PostGIS + pgvector) runs in docker compose. Bakeries are their own category, not cafés. The "quiet" score is parked.

## Review lessons

- **Verify a suspected bug before claiming it.** In the M1 review I blamed the after-midnight fix for extra hours, but the cause was the opening-hours parser itself. Run a small probe first.
- **Check whether the eval's definition of "relevant" mirrors the code's ranking choice.** M2's cuisine relevance counted only confirmed places, which hid a ranking bug: the only bagel café in Kreuzberg was missing from the top 10.
- **Check code that must work for any city.** The near-radius box used fixed degrees and broke above ~57°N.

## Practical gotchas

- **Reading files:** a context-mode hook truncates a plain `Read` of large files. Use `Read` with `offset` and `limit`, or `sed -n`.
- **Windows console:** it's cp1252, so CLIs that print non-ASCII need `sys.stdout.reconfigure(encoding="utf-8")`.
- **Harmless noise:** Pyright "import could not be resolved" warnings come from the editor not using the uv venv. Git's LF→CRLF warnings are harmless too.
- **Commands:** `uv run --quiet pytest -q`, `uv run python -m cityscout.ingest berlin` (~50 s), `... cityscout.evals berlin` (~6 min, mostly rerank; run it in the background). The database must be up: `docker compose up -d`.
- **Scratch scripts** go in the session's scratchpad or `$TEMP`, never in the repo.
- **Secrets:** `.env` holds `DATABASE_URL`, `GEMINI_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL`. It's gitignored; never print or commit the values. `.env.example` lists the names only.

## Next steps

1. Parked notes:
   - German answers have English labels and summary.
   - Well-known squares and parks aren't "near" anchors: Boxhagener Platz, Kollwitzplatz, Mauerpark, Tempelhofer Feld (M1 data gap; seen in `evals/lookup_results.md`).
   - The plan-cache eval ran 25/37 questions before the daily quota ran out.
2. Free-tier limits: ~20 heavy-model requests/day; the cheap model's daily limit also runs out after a couple of full eval runs. A public site spends the same quota, hence the rate-limit rule in M5.
3. When the user says M5 is done, review `m5-deploy`. Check in particular:
   - retrieval numbers with Gemini embeddings vs e5 (`evals/results.md`), stage by stage
   - no env files or keys committed; `.env.production` stays local
   - the Vercel bundle has no osmium/fastembed/onnxruntime; local runs still work (`docker compose` DB + same code)
   - the live URL: a clarify choice, a follow-up, and the quota message path
