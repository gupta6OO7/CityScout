# Agent eval results

2026-12-02 · 58 items, 64 turns ([handwritten.jsonl](handwritten.jsonl)) · now = Wed 2026-12-02 15:10 · cheap `gemini-3.5-flash-lite`, heavy `gemini-3.8-flash`

## Plan accuracy (plan after the last turn)

| where | categories | open_at | must_have | soft | soft_kind | fully correct |
|---|---|---|---|---|---|---|
| 1.00 (58/58) | 1.00 (57/57) | 1.00 (57/57) | 1.00 (57/57) | 0.98 (56/57) | 1.00 (32/32) | 0.98 (57/58) |

## Agent

| metric | value |
|---|---|
| clarify asked where expected | 5/5 |
| clarify asked where not expected | 0/53 |
| claim check passed on first try | 59/59 (100%) |
| template fallback after retry | 0/59 |
| zero-result rate | 0/59 (0%) |
| latency per turn p50 / p95 | 2.4 s / 4.1 s |
| model calls per turn | 1.92 |
| tokens per turn (mean in / out) | 2126 / 410 |
| cost per turn at paid-tier prices (mean / p95) | $0.00166 / $0.00250 |
| cached input tokens | 0 of 136036 |
| escalations to heavy model | 0 of 123 cheap calls |
| turns that raised an error | 0 |

| model | calls | input tokens | output tokens | cost |
|---|---|---|---|---|
| `gemini-3.5-flash-lite` | 123 | 136036 | 26208 | $0.1063 |


## Before / after (M4)

| variant | plan fully correct | claim check 1st try | fallbacks | cost/turn | tokens in | tokens out | cached tokens | p50 s | p95 s | heavy calls | plan cache hits |
|---|---|---|---|---|---|---|---|---|---|---|---|
| M3 baseline | 53/58 | 59/59 | 0 | $0.00157 | 1865 | 403 | 0/119350 | 2.2 | 4.9 | 0/123 | off |
| + prompt fixes | 57/58 | 58/59 | 0 | $0.00163 | 2073 | 403 | 0/132668 | 2.5 | 8.7 | 0/124 | off |
| + routing (lookup retry) | 57/58 | 59/59 | 0 | $0.00162 | 2062 | 401 | 0/131964 | 2.4 | 8.9 | 0/123 | off |
| + prompt caching (examples + stations prefix) | 57/58 | 58/59 | 0 | $0.00242 | 5096 | 368 | 7288/326132 | 2.5 | 9.2 | 0/124 | off |
| final: fixes + nickname line | 57/58 | 59/59 | 0 | $0.00166 | 2126 | 410 | 0/136036 | 2.4 | 4.1 | 0/123 | off |
| plan cache (repeats set) | n/a | 16/16 | 0 | $0.00093 | 1435 | 202 | 0/53095 | 2.0 | 5.4 | 0/44 | 9/9 paraphrases run, 0/8 near-misses wrong (12 questions lost to quota) |

## Plan mismatches

| id | question | field | expected | got |
|---|---|---|---|---|
| 50 | Eis in Prenzlauer Berg | soft | `null` | `"Eis"` |

## Notes

Handwritten; kept when this file is rewritten.

### M4: what each lever was worth

All runs use the cheap model with paced calls on the free tier; one run per variant, so ±1 on plan accuracy is run-to-run noise (the remaining miss changes between runs: "Eis" as soft, "drinks" getting bar+pub, a garbled "HauptstraRe").

- **Prompt fixes: the main quality gain.** "A dish or cuisine alone sets no category" fixed all 5 dish mismatches (plan 53/58 → 57/58). Giving the answer step the first 200 characters of each place's text costs ~210 input tokens per turn (+$0.00006, ~4%); the claim check stays at 58–59/59 on the first try.
- **Routing: no rule kept besides the M3 fallback.** *Lookup retry* (re-plan on the heavy model when the place name fails lookup) fired 0 times on this set and fixed 0/20 hard names in [lookup_results.md](lookup_results.md); it only fired on names that really aren't in the data, so each firing wasted a heavy call. Dropped. *Long/multi-part questions → heavy* would fire on 1 of 101 questions (item 29), which the cheap model already answers right; not built. What fixed nicknames was one line in the understand prompt ("Kotti = Kottbusser Tor", …): cheap-model name resolution went from 10/20 to 15/20 on the probe; the other 5 are 4 names not in the data plus "Hbf", which is ambiguous (two Hauptbahnhof anchors). A heavy-only run couldn't be done: the free tier allows 20 heavy requests per day (a run needs ~130), and the heavy model often returned 503.
- **Prompt caching: verified, but not worth it here; reverted.** Gemini 3 needs ≥4,096 input tokens for implicit caching; our prompts are ~1.2k (understand) and less (answer). Growing the stable understand prefix to 4.3k (worked examples + station list) made back-to-back calls report `cached_content_token_count` = 1,822 of 4,368, but in a real run only 2% of input tokens were cached (understand and answer calls alternate and the cache is short-lived), so cost per turn rose 49% ($0.00166 → $0.00242) with no quality gain. The final row has 0 cached tokens for that reason.
- **Plan cache: the clear cost and latency win for repeated questions.** On [repeats.jsonl](repeats.jsonl) (first full run): 12/14 paraphrases hit; the 2 misses were a 429 and "Warschauer Str." getting a different `open_at` (plan variance). A hit costs $0.00064 vs $0.00193 and takes 1.0 s vs 2.4 s p50 (understand still runs; retrieval and the answer are skipped). That run had 1 wrong hit ("Ramen am Kottbusser Tor" was planned as English); fixed by asking understand for the language explicitly and passing it to the answer step. The rerun after the fix: 0 of 8 near-misses hit wrongly and 9/9 paraphrases hit, but the free daily quota ran out after 25 of 37 questions (the table row and [cache_results.md](cache_results.md) are from that partial run, which is also why its cost per miss is low: errored turns count as $0).
- **Net (final row vs M3 baseline):** plan accuracy 53 → 57/58, claim check 59/59, cost per turn +6% ($0.00157 → $0.00166, from the place text and longer prompt), p50 2.2 → 2.4 s, p95 4.9 → 4.1 s, 0 heavy calls. With the plan cache on, repeated questions cost ~⅓ and answer in under half the time.

### M3

- **Main failure pattern: dish questions get an extra category.** All 5 mismatches are dish/cuisine questions ("pizza", "pho", "dumplings", "Thai food") where the model sets `categories = [restaurant, fast_food]` while the set expects none or `restaurant`. It's defensible (an Imbiss sells pizza too), but it drops cafés and bars that serve the dish. M4 added the rule "a dish alone sets no category" (see above).
- **German place names** must be turned into their base form ("am Schlesischen Tor" → Schlesisches Tor); before a prompt rule for it, the lookup failed and the agent asked needlessly (1 unexpected clarify, where 0.98). Now 0.
- **Claim check passes 100% on first try.** The answer prompt carries only the requested facts with their exact values, and counts, labels, stale-hours flags and the district note are written by code, so there is little left to get wrong. The check is still worth keeping (tests cover what it catches); the intro line is not checked, only told to stay neutral.
- **No escalations, no errors, no zero results.** Zero results can't happen for area/near queries because unknown hours and attributes are allowed (tier 2).
- **No implicit caching** (0 cached tokens): the understand system prompt is ~1.1k tokens, below the 4,096 minimum. M4 measured a longer prefix (see above).
- Latency is ~1 s per model call; the rest is the embedding model and SQL. "Now" is fixed in the evals (Wed 15:10), so relative-time answers are reproducible.
