# CityScout

A local discovery agent that answers questions about places in plain language:

- *"Quiet café open right now in Kreuzberg with Wi-Fi."*
- *"Vegan dinner near Warschauer Str. still open at 22:30."*
- *"Somewhere with outdoor seating for Sunday brunch in Neukölln."*

CityScout works for any city. A city is a config: a boundary plus its data sources. **Berlin is the first city** because its OpenStreetMap data has the best mix of size and detail.

It is a personal side project: keep it small, readable and runnable on one Windows machine.

---

## Goals

- An agent with retrieval (RAG) over real place data that we index ourselves.
- Queries are rewritten into structured filters before they reach the index.
- Hybrid search with reranking.
- Retrieval quality is measured with a test set, not judged by eye.
- Cheap and heavy models, with routing between them.
- Tracing for every step, with cost and latency.
- A few targeted optimizations, each with a before-and-after number.
- Learn LangGraph along the way.

## Non-goals

- A consumer app, accounts, bookings or payments. (A small map page for my own use is fine.)
- Storing or indexing Google Maps data (its terms forbid it).
- Distributed infrastructure. Python runs natively on Windows; Postgres runs in docker compose.

---

## Data

| Source | What it gives | Note |
|---|---|---|
| **OpenStreetMap** (Geofabrik city extract) | Places, opening hours, attributes (Wi-Fi, outdoor seating, vegan, wheelchair, cuisine), neighborhood boundaries, stations and streets for "near X" | ODbL: attribution required. Keeping the database private avoids the share-alike rule. |
| **Overture Maps places** | Wider coverage where OSM is thin | **Deferred.** No opening hours and few attributes, so it adds little for Berlin. Revisit for the second city. |

**Adding a city** = an OpenStreetMap extract + the city's boundary relation (extracts spill over the border, so ingest clips to it) + a timezone + a country code (for holidays), then run ingest. Nothing in the code is Berlin-specific.

**Places ingested:** `amenity` = cafe, restaurant, bar, pub, fast_food, biergarten, ice_cream, nightclub, food_court, plus `shop=bakery`. About 14.1k in Berlin. Bakeries are their own category, not cafés.

Spike 1 measured all of this: [spikes/01-berlin-data-results.md](spikes/01-berlin-data-results.md).

---

## How a query flows

```
"quiet café open now in Kreuzberg with wifi"
        │
        ▼
  1. Understand (cheap model)
     → { where: {area: Kreuzberg} | {near: "Warschauer Str.", radius_m: 800},
         category: cafe, open_at: now,
         must_have: [wifi], soft: "quiet" }
        │
        ▼
  2. Retrieve
     where → PostGIS: inside polygon, or within radius of a named point/street
     hard filters (open at time, Wi-Fi) → bitset + attribute checks
     keyword + vector search on soft text → merged ranking (RRF)
        │
        ▼
  3. Rerank the top ~30 with a cross-encoder
        │
        ▼
  4. Answer (cheap or heavy model)
     structured output: place IDs + claimed attributes; claims checked in code
```

---

## Components

### 1. Ingest
- Read the extract with pyosmium (one pass, ~85 s for Berlin). Ways become a point via `ST_PointOnSurface`. Clip everything to the city boundary.
- **Attributes are three-valued:** yes / no / unknown. Normalize on ingest: outdoor_seating types (terrace, sidewalk…) → yes; `internet_access` wlan/yes → Wi-Fi yes; `cuisine` split on `;`, lowercased, spaces → `_`, junk tokens dropped.
- **Areas:** neighborhood polygons (`admin_level=10`, 97 in Berlin) and district polygons (`admin_level=9`).
- **Anchors for "near X":**
  - Stations: only `railway=station|halt` and `public_transport=station`. Normalize the name (strip `S `/`U `/`S+U `, ß→ss, `Str.`→`strasse`); merge same-name stations within ~500 m into one point.
  - Kiez names (`place=neighbourhood|quarter`) are point anchors.
  - Streets: named road ways grouped by name, then split into clusters by distance (Berlin has 11 Hauptstraßen); each cluster is one merged line.
- **Content hash per place:** a re-run skips unchanged places, so embeddings are only recomputed for what changed.
- **Freshness date:** `check_date:opening_hours` → `check_date` → element timestamp. Hours older than 3 years are flagged stale.

### 2. Opening hours as a bitset
- Parse OSM `opening_hours` with opening-hours-py into a week of 15-minute slots: 7 × 96 = 672 bits, stored as `bit(672)`. A small `clean()` fixes common typos when the raw string fails.
- The string is evaluated over **one fixed reference week** (no holidays, no DST change), so seasonal rules resolve sensibly. Only public-holiday rules are lost.
- **After-midnight fix:** a later rule can wipe the 00:00–06:00 spill-over of the day before (2.3% of strings, mostly bars). OR each rule's own early-morning bits back in.
- Open end (`17:00+`) means open until midnight.
- `hours_state`: ok / unknown / unparsed. A value with no time range (`off`, `Mo off`) or free text means **unknown**, not closed. The raw string is always kept.
- "Open on Sunday at 10:30?" is a single bit check, in the city's timezone.

### 3. Query understanding
- The cheap model turns the question into a typed query plan: where (area or near-anchor), category, time, required attributes, free "soft" text and its kind: `name` or `dish` (rank by text relevance first) or `vibe` (rank confirmed facts first).
- The plan is validated with Pydantic. If invalid, the query escalates to the heavy model.
- If an anchor is ambiguous (a street name with several clusters), the agent asks the user before searching. A station beats a street with the same name.
- A name that is both a district and a neighborhood (Neukölln, Mitte, Pankow…) defaults to the neighborhood; the answer mentions the district.

### 4. Retrieval
- **Geo filter first (PostGIS):** inside a neighborhood polygon, or within a radius of a station/street (`ST_DWithin` works for points and street lines).
- **Opening hours:** places closed at the requested time are excluded; places with unknown hours rank after the confirmed open ones.
- **Required attributes:** places tagged yes rank first, unknown come after, no is excluded. The answer says how many are confirmed (Wi-Fi is tagged on only 7.5% of places, so a strict filter would return almost nothing).
- **Hybrid search:** Postgres full-text search plus pgvector similarity, merged with reciprocal rank fusion (RRF).
- **Rerank:** a cross-encoder reorders the top ~30, only for name searches (it costs ~1 s on CPU and barely helps dishes; see `evals/results.md`).
- Known weakness: the median place document is ~87 characters (name, category, tags). Vector search should help with fuzzy cuisine terms ("ramen", "brunch") but not with "quiet" or "cozy". Keep it as an eval row.

### 5. Agent (LangGraph)
- **Nodes:** understand → (clarify) → retrieve → rerank → answer.
- State is checkpointed in Postgres, so a conversation can resume and handle follow-ups ("something closer?").
- The answer is structured output (place IDs + claimed facts). Plain code checks every claim ("open now", "has Wi-Fi") against the record before returning.

### 6. Model routing
- Models come from **Google Gemini** (Gemini API, free tier to start). Exact model IDs are picked from the current model list at build time, not hard-coded from memory.
- **Cheap model** (`gemini-3.5-flash-lite`) does both steps, understand and answer.
- **Heavy model** (`gemini-3.8-flash`) only when the cheap model's output is blocked or invalid (one retry), or when understand returns a plan that fails validation (both area and near).
- **No other routing rules.** M4 tried two (see `evals/agent_results.md`): re-planning on the heavy model when the cheap model's place name fails lookup fixed 0 names in 20 hard cases ([lookup_results.md](../evals/lookup_results.md)) and wasted a heavy call on every name that really isn't in the data. Sending long or multi-part questions to the heavy model would fire on 1 of 101 eval questions, which the cheap model already gets right. What fixed nicknames ("Kotti", "Schlesi", "Alex") was one line in the understand prompt. A heavy-only comparison could not be run: the free tier allows 20 heavy requests per day (an eval run needs ~130), and the heavy model often returned 503 during M4.
- One small client wraps both and logs tokens and cost per call (cost at paid-tier prices, even while on the free tier). Free-tier rate limits apply, so evals pace their calls.

### 7. Caching
- **Plan cache** (Postgres table `plan_cache`: key, answer, places, created). The key is built *after* `resolve_where`: resolved area/anchor ID + radius, sorted categories and must-haves, `open_at`, casefolded/trimmed soft text, `soft_kind`, the answer language (understand returns it) and the 15-minute slot of `now` (keeps "open now" and the stale-hours labels correct). Understand still runs on every turn (the key needs the plan); a hit skips retrieval and the answer call, and is marked in the debug output (`cache_hit`) and the Langfuse trace (`plan_cache` span). Answers that fell back to the template are not stored. Ingest clears the table; there is no other expiry. Measured on [repeats.jsonl](../evals/repeats.jsonl) ([cache_results.md](../evals/cache_results.md)).
- **Prompt caching (implicit) is not used on purpose.** Gemini 3 models need at least 4,096 input tokens for implicit caching; the understand prompt is ~1.2k and the answer prompt is smaller. M4 grew the stable understand prefix to 4.3k with useful content (worked examples + the station list). Back-to-back calls then cached 1,822 tokens each, but in a real eval run only 2% of input tokens were cached (understand and answer calls alternate), so cost per turn rose 49% with no quality gain. Reverted. The system prompts still stay identical across calls with everything per turn after them, so caching would work if a prompt ever grows past the minimum. Explicit context caching is out of scope.

### 8. Evals
- **Generated test set:** pick places with known tags and hours and write queries whose correct answers follow from them. The correct answers are known exactly.
- **Handwritten set:** about 100 natural questions with labeled answers.
- **Query-plan accuracy:** does the parsed plan match the expected plan? (Most of the real signal, since filter correctness on generated queries is ~100% by construction.)
- **Retrieval metrics:** recall@10, nDCG@10, filter correctness.
- **Answer metric:** faithfulness, checked in code from the structured answer.
- Each retrieval step (keyword only → hybrid → reranked) gets its own row in a results table.

### 9. Observability
- Langfuse Cloud (free tier) traces every node, model call and retrieval stage.
- Track latency (p50/p95), tokens and cost per query, cache hit rate and zero-result rate.

### 10. Web page
- One small page served by FastAPI: a text box, a list of answers, and a Leaflet map with markers (OSM tiles, with attribution).
- No build step, no framework.

---

## Stack

- Python (native on Windows), FastAPI, uv
- LangGraph
- Postgres with PostGIS, pgvector and full-text search (docker compose): one database for everything
- `osmium` (pyosmium) for reading OSM, `opening-hours-py` for hours (+ `tzdata` on Windows)
- Google Gemini via the `google-genai` Python SDK (cheap + heavy model); local `multilingual-e5-small` embeddings and `jina-reranker-v2-base-multilingual` reranker
- Langfuse Cloud (free tier)
- Leaflet for the map

---

## Milestones

**Data:** ingest Berlin, hours bitsets, neighborhoods and anchors, a coverage report.
**Retrieval and evals:** query plan model, generated test set (filters, cuisine/dish, names), keyword baseline, then vector, hybrid and rerank, with metrics for each step.
**Agent:** LangGraph flow, query understanding with the handwritten set and query-plan accuracy, cited answers with the claim check, tracing, map page.
**Cost:** model routing, plan cache, prompt caching, with cost and quality before and after.
**Second city:** add one more city through config only (consider Overture here).

---

## Later, if useful

- Travel-time filters from public transit timetables ("within 20 min by U-Bahn").
- A "quiet" score from city noise maps. (Parked; ignore for now.)
- Attributes extracted from place websites.
- Overture places for wider coverage.

---

## Risks

- **Stale hours:** OSM hours can be out of date. Show the freshness date and flag hours older than 3 years.
- **Sparse tags:** Wi-Fi (7.5%) and vegan (19%) are rarely tagged, so answers must say "confirmed for N places" rather than imply the rest lack it.
- **No reviews / little text:** "best" and "vibe" rely on tags and names, so they're weak.
- **ODbL:** publishing the database requires the same license; keeping it private avoids that.
