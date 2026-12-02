# Milestone 4: Cost

**Handoff doc for a fresh session.** Read `docs/design.md` (sections 6, 7, 9), then `evals/agent_results.md`. M3 is merged: the LangGraph agent is in `src/cityscout/agent.py` (understand → retrieve → clarify? → answer), the Gemini client in `src/cityscout/llm.py` (`structured()` tries the cheap model and escalates once to the heavy one on invalid output; every call is logged in `llm.CALLS` with tokens and cost at paid-tier prices), and the agent evals in `src/cityscout/evals_agent.py` over `evals/handwritten.jsonl`.

## Goal

Learn the three cost levers and measure each one honestly: **model routing**, a **plan cache** and **prompt caching**. Show cost and quality before and after on the handwritten set.

Today a turn costs ~$0.0016 at paid prices (we pay $0 on the free tier), so the money is not the point. The point is to know what each lever does to cost, latency and quality. If a lever doesn't pay off, say so and keep it simple or leave it out.

## Ground rules

- Side project: small and readable. Plain functions, no abstractions "for later", no new framework.
- Look up current Gemini docs (context7 or the official docs) before relying on caching details or model limits. Don't trust memory: minimum prompt sizes for implicit caching differ by model and change.
- Tests: only for logic that is easy to get wrong (the cache key normalization). The evals are the real check.
- Free tier: pace eval calls (`--pace`), retry on 429, and keep runs small. The heavy model has lower limits than the cheap one.
- Secrets are in `.env` (gitignored). Never print or commit them.
- Work on a branch `m4-cost`; commit there. Don't push or merge.

## What to build

1. **Baseline.** Use the numbers in `evals/agent_results.md` as "before" (or re-run once if the code has drifted). Add one comparison run with the **heavy model only** for both steps. That gives the quality ceiling and the cost of "just use the big model".

2. **Small prompt fixes (quality, before measuring the rest):**
   - Dish/cuisine questions set no category, or `restaurant` only. Today "pizza", "pho", "Thai food" get `[restaurant, fast_food]`, which is all 5 plan mismatches. A short rule in the understand prompt should fix it; "Imbiss"/"takeaway"/"Döner" keep `fast_food`.
   - Vibe answers: the answer step only sees name, category and cuisine, so "cozy bar" answers say "It is a bar." Give each record a short slice of the place's searchable text (the same text the embeddings use) so the sentence can say why it fits. The claim check still applies. Note the token cost this adds.

3. **Routing heuristics** (beyond "escalate on invalid output"). Keep it to one or two rules that the evals can justify, for example:
   - If the cheap model's place name fails lookup (`LookupError`), retry understand once on the heavy model before asking the user.
   - Long or multi-part questions (several places or times, "or") go straight to the heavy model.
   Report how often each rule fires and whether it changed the plan. Drop a rule that never helps.

4. **Plan cache.** Key = normalized plan + 15-minute time slot.
   - Build the key **after** `resolve_where`, so "Kotti" and "Kottbusser Tor" share it: use the resolved anchor or area ID and the radius, sorted categories and must-haves, `open_at`, casefolded and trimmed soft text, `soft_kind`, and the **answer language**. The answer is written in the question's language, so a German question must not get a cached English answer. Have understand return the language.
   - The slot comes from `now`, so "open now" stays correct.
   - Store in a small Postgres table (key, answer, places, created). Clear it in ingest, since a new data load changes answers. No other expiry logic.
   - On a hit, skip retrieve and answer. Mark it in the debug output and the Langfuse trace.
   - Eval: add `evals/repeats.jsonl` with ~10 groups of 2–3 paraphrases that should share a key, plus a few near-misses that must not (another time slot, another language, an extra must-have). Report the hit rate and any wrong hits.

5. **Prompt caching.** Check the minimum prompt size for implicit caching on both models (current docs). The understand system prompt is ~1.1k tokens, and M3 saw 0 cached tokens.
   - The stable part (system prompt with the area list) must come first and stay identical between calls; anything per turn (time, previous plan) goes after it.
   - If the prefix is below the minimum, see whether useful content gets it over, such as a few worked examples that also help plan accuracy. Don't pad with filler.
   - Verify with `cached_content_token_count` in the usage metadata. If it still doesn't cache, report that and move on. Explicit context caching is out of scope.

6. **Report.** Extend `evals/agent_results.md` with a before/after table, one row per variant: M3 baseline, heavy only, + prompt fixes, + routing, + prompt caching, and the plan cache on the repeats set. Columns: plan accuracy (fully correct), claim check first try, fallbacks, cost per turn (mean), tokens in/out, cached tokens, latency p50/p95, heavy calls, cache hit rate. Add a short paragraph on what each lever was worth.

## Out of scope

- A second city (M5), explicit context caching, semantic or embedding-based caches, new models or providers.
- Translating the English labels and summary line in German answers (noted, later).
- Productizing: no auth, no deployment, no cache admin UI.

## Done when

- `evals/agent_results.md` has the before/after table and the per-lever notes.
- The plan cache hits on paraphrases and never serves a wrong answer on the near-miss set; one unit test covers key normalization.
- Each routing rule that is kept has a measured reason to exist.
- Cached-token counts are verified for the understand prompt, or it's explained why they stay at 0.
- `docs/design.md` sections 6 and 7 match what was built.

## Output

Your final message: under 300 words with what was built, the before/after numbers (cost, quality, latency), cache hit rate, whether prompt caching kicked in, which routing rules were kept and why, and open questions. I will paste it back into the main session.
