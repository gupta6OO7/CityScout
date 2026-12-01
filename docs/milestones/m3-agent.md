# Milestone 3: Agent

**Handoff doc for a fresh session.** Read `docs/design.md` (sections 3, 5, 6, 9, 10), then `evals/results.md`. M1 (data) and M2 (retrieval) are merged: `retrieve(conn, city, plan, stage=...)` in `src/cityscout/retrieve.py` takes a `QueryPlan` (`plan.py`) and returns ranked `Hit`s; `resolve_where` raises `Ambiguous` (with candidates) or `LookupError`.

## Goal

Ask a question in plain language on a small map page and get a short, cited answer whose every claim is true to the data. A LangGraph flow does it: understand → (clarify) → retrieve → answer. Follow-ups work ("something closer?", "and with outdoor seating?"). Every step is traced in Langfuse.

## Ground rules

- Side project: small and readable. Plain functions, few files, no abstractions "for later". Learning LangGraph is a goal, so use it idiomatically, but don't add nodes we don't need.
- **Before writing any Claude API code, load the `claude-api` skill** and follow it for SDK usage (Python `anthropic` SDK). Don't write API calls from memory: model IDs, structured outputs and thinking/effort settings changed recently.
- Tests: only for logic that is easy to get wrong (the claim check, "now"/"tonight" → `open_at`). The evals are the real check.
- Python natively on Windows (uv); Postgres in docker compose. Use the sync LangGraph API (async psycopg on Windows needs a different event loop; not worth it).
- Secrets in `.env` (gitignored): `ANTHROPIC_API_KEY`, `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST`. Update `.env.example`. If the Langfuse keys are missing, tracing is off and everything else still works. If the Anthropic key is missing, stop and ask; don't work around it.
- Work on a branch `m3-agent`; commit there. Don't push or merge.

## What to build

1. **Model client** (one small module):
   - Cheap model `claude-haiku-5-5`, heavy model `claude-sonnet-5-5`.
   - Structured outputs via the SDK's parse helper with our Pydantic models. No forced `tool_choice` (it returns 400 on current models).
   - Low effort for parsing; check `stop_reason` (refusal, max_tokens) before reading output.
   - Escalation rule (only this one in M3): if the cheap model's output fails validation or it refuses, retry once on the heavy model.
   - Log per call: model, input/output/cached tokens, cost, latency. Stable system prompt first so prompt caching can kick in later (M4 measures it).
2. **Query understanding** (`understand` node): question + previous plan (if any) + current local date/time in the city's timezone → a full `QueryPlan`.
   - Extend `soft_kind` to `"name" | "dish" | "vibe"`. `name` and `dish` rank by relevance (today's `"match"`), `vibe` ranks confirmed first. Rerank only for `name`; M2 showed it costs ~1 s and barely helps dishes.
   - Relative times resolve in code where possible ("now", "tonight" → 20:00, "Sunday brunch" → Su 11:00, "lunch" → 12:30); keep the rules few and visible in the prompt.
   - Follow-ups: the model edits the previous plan ("closer" → smaller radius or nearer anchor; "with outdoor seating" → add a must-have).
3. **Clarify:** when `resolve_where` raises `Ambiguous` (e.g. one of the 8 Hauptstraßen) or `LookupError`, ask the user using LangGraph's `interrupt`, offering the candidates as choices. Resume with the user's pick. A district/neighborhood name clash doesn't ask; the answer mentions it (as in the design).
4. **Retrieve:** call `retrieve()` with stage `hybrid`, or `rerank` for `soft_kind="name"`. Top 5–8 places go to the answer.
5. **Answer** (cheap model), as structured output: a one-line intro plus, per place, `place_id`, one sentence, and the facts it claims (open at the asked time, each must-have, cuisine).
   - **Claim check in code:** every `place_id` must be in the retrieved set; every claimed fact must match the record ("open" only if confirmed open; an unknown value must be said as unknown, e.g. "Wi-Fi not confirmed"). On failure, retry once with the errors listed; if it fails again, fall back to a plain template answer built from the hits.
   - The answer states how many places are confirmed ("Wi-Fi confirmed for 2 of 6"), and mentions stale hours (freshness older than 3 years).
6. **State and memory:** LangGraph Postgres checkpointer in the same database, keyed by a thread id, so a conversation survives a restart and follow-ups see the previous plan and results.
7. **Tracing:** Langfuse Cloud (free tier). One trace per question, with a span per node and per model call, carrying tokens, cost and latency. Use the Langfuse Python SDK in the simplest way that gives that.
8. **Web page:** FastAPI app (`uv run python -m cityscout.web`):
   - `POST /ask {thread_id, message}` → `{answer, places: [{id, name, lat, lon, labels}], question?, options?}`.
   - One static `index.html`: text box, chat-style list, a Leaflet map with markers (OSM tiles, with the required attribution), clickable options when the agent asks. No build step, no framework.
9. **Handwritten eval set** (`evals/handwritten.jsonl`, ~50 items) with the expected `QueryPlan` for each:
   - Mostly English, ~10 German; relative times; areas, stations, Kiez names and streets; at least one ambiguous street and one district/neighborhood clash; dish, name and vibe soft text; ~5 two-turn follow-ups (expected plan after turn 2).
   - Runner (`uv run python -m cityscout.evals_agent`) writes `evals/agent_results.md`: **plan accuracy** per field (where, categories, open_at, must_have, soft, soft_kind) and fully-correct rate; clarify rate where expected; **claim-check pass rate** on first try; zero-result rate; p50/p95 latency; tokens and cost per query; how often escalation happened.
   - Print the estimated cost before a full run (it should be cents with Haiku).

## Out of scope

Plan cache, routing heuristics beyond the escalation rule, prompt-caching measurements, cost before/after (all M4). Deployment, auth, styling beyond basic readability.

## Done when

- The page answers the three example questions from the design sensibly, including an ambiguous street that triggers a choice and a follow-up that edits the plan.
- `evals/agent_results.md` exists with the numbers above and a short paragraph on the main failure patterns.
- A trace for one question is visible in Langfuse (say so if keys weren't available).
- README has a short "Run the agent" section.

## Output

Your final message: under 300 words with what was built, the eval numbers, cost per query, failure patterns, and open questions. I will paste it back into the main session.
