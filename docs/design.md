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

**Adding a city** = a boundary + an OpenStreetMap extract + a timezone, then run ingest. Nothing in the code is Berlin-specific.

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
- Load OpenStreetMap places for the city's boundary (food and drink first).
- Load neighborhood polygons (OSM admin boundaries) and named "anchors" for "near X": stations, stops and streets.
- **Content hash per place:** a re-run skips unchanged places, so embeddings are only recomputed for what changed.
- Keep each place's last-edit timestamp (for stale-hours confidence).

### 2. Opening hours as a bitset
- Parse OSM `opening_hours` into a week of 15-minute slots: 7 × 96 = 672 bits, stored as `bit(672)`.
- "Open on Sunday at 10:30?" is a single bit check. Times are in the city's timezone.
- Rules a week can't express (public holidays, seasonal dates) are dropped; the place keeps the raw string.

### 3. Query understanding
- The cheap model turns the question into a typed query plan: where (area or near-anchor), category, time, required attributes, free "vibe" text.
- The plan is validated with Pydantic. If invalid, the query escalates to the heavy model.
- If the area or anchor is ambiguous, the agent asks the user before searching.

### 4. Retrieval
- **Geo filter first (PostGIS):** inside a neighborhood polygon, or within a radius of a station/street (`ST_DWithin` works for points and street lines).
- **Hard filters:** opening hours and attributes, checked exactly.
- **Hybrid search:** Postgres full-text search plus pgvector similarity, merged with reciprocal rank fusion (RRF).
- **Rerank:** a cross-encoder reorders the top ~30.
- Known weakness: OSM places have little free text, so "vibe" matching may add little. The evals will tell.

### 5. Agent (LangGraph)
- **Nodes:** understand → (clarify) → retrieve → rerank → answer.
- State is checkpointed in Postgres, so a conversation can resume and handle follow-ups ("something closer?").
- The answer is structured output (place IDs + claimed facts). Plain code checks every claim ("open now", "has Wi-Fi") against the record before returning.

### 6. Model routing
- **Cheap model** (Claude Haiku 5.5) parses queries and writes simple answers.
- **Heavy model** (Claude Sonnet 5.5) handles ambiguous or multi-part questions, and anything where the cheap model's output fails validation.
- One small client wraps both and logs cost per call. (Haiku is very cheap, so report routing savings as a share, not in dollars.)

### 7. Caching
- **Plan cache:** key = normalized query plan + 15-minute time slot. Deterministic, no embedding needed; the slot keeps "open now" correct.
- **Prompt caching:** the system prompt and tool definitions go first (must be ≥ 512 tokens to cache).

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
- OSM parsing library (chosen in spike 1), an opening_hours parser (chosen in spike 1)
- Claude Haiku 5.5 / Claude Sonnet 5.5; a local embedding model and cross-encoder (e.g. BGE)
- Langfuse Cloud (free tier)
- Leaflet for the map

---

## Milestones

**Data:** ingest Berlin, hours bitsets, neighborhoods and anchors, a coverage report.
**Retrieval and evals:** generated test set, keyword baseline, then hybrid search, then rerank, with metrics for each step.
**Agent:** LangGraph flow, query understanding, cited answers with the claim check, tracing, map page.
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

- **Stale hours:** OSM hours can be out of date. Show when they were last edited and lower confidence for old ones.
- **No reviews / little text:** "best" and "vibe" rely on tags and names, so they're weak.
- **ODbL:** publishing the database requires the same license; keeping it private avoids that.
