# Agent eval results

2026-12-02 · 58 items, 64 turns ([handwritten.jsonl](handwritten.jsonl)) · now = Wed 2026-12-02 15:10 · cheap `gemini-3.5-flash-lite`, heavy `gemini-3.8-flash`

## Plan accuracy (plan after the last turn)

| where | categories | open_at | must_have | soft | soft_kind | fully correct |
|---|---|---|---|---|---|---|
| 1.00 (58/58) | 0.91 (52/57) | 1.00 (57/57) | 1.00 (57/57) | 1.00 (57/57) | 1.00 (32/32) | 0.91 (53/58) |

## Agent

| metric | value |
|---|---|
| clarify asked where expected | 5/5 |
| clarify asked where not expected | 0/53 |
| claim check passed on first try | 59/59 (100%) |
| template fallback after retry | 0/59 |
| zero-result rate | 0/59 (0%) |
| latency per turn p50 / p95 | 2.2 s / 4.9 s |
| model calls per turn | 1.92 |
| tokens per turn (mean in / out) | 1865 / 403 |
| cost per turn at paid-tier prices (mean / p95) | $0.00157 / $0.00213 |
| cached input tokens | 0 of 119350 |
| escalations to heavy model | 0 of 123 cheap calls |
| turns that raised an error | 0 |

| model | calls | input tokens | output tokens | cost |
|---|---|---|---|---|
| `gemini-3.5-flash-lite` | 123 | 119350 | 25811 | $0.1003 |

## Plan mismatches

| id | question | field | expected | got |
|---|---|---|---|---|
| 13 | pizza in Neukolln | categories | `{"any": [[], ["restaurant"]]}` | `["restaurant", "fast_food"]` |
| 32 | dumplings near Alexanderplatz | categories | `{"any": [[], ["restaurant"]]}` | `["restaurant", "fast_food"]` |
| 34 | pho in Lichtenberg | categories | `{"any": [[], ["restaurant"]]}` | `["restaurant", "fast_food"]` |
| 36 | Thai food near Schönhauser Allee open at lunch | categories | `{"any": [[], ["restaurant"]]}` | `["restaurant", "fast_food"]` |
| 56 | Pizza in Mitte → only places with vegan options please | categories | `{"any": [[], ["restaurant"]]}` | `["restaurant", "fast_food"]` |

## Notes

Handwritten; kept when this file is rewritten.

- **Main failure pattern: dish questions get an extra category.** All 5 mismatches are dish/cuisine questions ("pizza", "pho", "dumplings", "Thai food") where the model sets `categories = [restaurant, fast_food]` while the set expects none or `restaurant`. It's defensible (an Imbiss sells pizza too), but it drops cafés and bars that serve the dish. Options for M4: a prompt rule "a dish alone sets no category", or accept it.
- **German place names** must be turned into their base form ("am Schlesischen Tor" → Schlesisches Tor); before a prompt rule for it, the lookup failed and the agent asked needlessly (1 unexpected clarify, where 0.98). Now 0.
- **Claim check passes 100% on first try.** The answer prompt carries only the requested facts with their exact values, and counts, labels, stale-hours flags and the district note are written by code, so there is little left to get wrong. The check is still worth keeping (tests cover what it catches); the intro line is not checked, only told to stay neutral.
- **No escalations, no errors, no zero results.** Zero results can't happen for area/near queries because unknown hours and attributes are allowed (tier 2).
- **No implicit caching** (0 cached tokens): the understand system prompt is ~1.1k tokens, likely below the model's minimum for implicit caching. M4 should measure whether a longer stable prefix (e.g. the area list first) gets cached.
- Latency is ~1 s per model call; the rest is the embedding model and SQL. "Now" is fixed in the evals (Wed 15:10), so relative-time answers are reproducible.
