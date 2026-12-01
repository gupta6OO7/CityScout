# Milestone 1: Data

**Handoff doc for a fresh session.** Read `docs/design.md` first, then `docs/spikes/01-berlin-data-results.md`. The spike scripts in `spikes/01_data/` (especially `hours.py`, `extract.py`, `q3b_spill.py`, `q56_areas_anchors.py`) already contain working code for most of this; reuse it, don't reinvent it.

## Goal

Berlin's places, areas and anchors are in Postgres, ingest can be re-run, and a coverage report shows what we have. No search, no LLM, no UI yet.

## Ground rules

- Side project: keep it small and readable. Plain functions, few files, no frameworks beyond what's listed, no abstractions "for later".
- Tests: only a handful, for the logic that is easy to get wrong: `to_week` (reuse the spike's hand-checked examples, including the midnight cases) and name normalization. Nothing else.
- Python runs natively on Windows (3.13, uv). Postgres runs in docker compose (Docker Desktop is installed).
- Work on a branch `m1-data` and commit there. Don't push or merge; the main session reviews.

## What to build

1. **Project skeleton**
   - `pyproject.toml` (uv), package in `src/cityscout/`.
   - `docker-compose.yml` with one Postgres that has **PostGIS and pgvector** (no single official image has both; a tiny Dockerfile `FROM postgis/postgis` that installs the matching `postgresql-NN-pgvector` package is fine). pgvector isn't used until milestone 2, but enable the extension now.
   - `.env.example` with the database URL.
2. **City config:** `cities/berlin.toml` with the Geofabrik URL, the boundary relation (Berlin `admin_level=4`), timezone `Europe/Berlin`, country `DE`, and the category list from the design. Nothing Berlin-specific in code.
3. **Schema** (one `schema.sql`, applied by a command):
   - `places`: OSM type+id, name, category, point geometry, address, cuisine (array), attributes as yes/no/unknown columns (wifi, outdoor_seating, vegan, vegetarian, wheelchair), raw `opening_hours`, `open_bits bit(672)`, `hours_state`, freshness date, raw tags (jsonb), content hash.
   - `areas`: name, level (9 district / 10 neighborhood), polygon.
   - `anchors`: normalized name, display name, kind (station / kiez / street), cluster number, geometry (point or merged line).
   - Spatial indexes on the geometries.
4. **Ingest command** (e.g. `uv run python -m cityscout.ingest berlin`):
   - Download the extract if missing (into `data/`).
   - One pyosmium pass, as in the spike. Clip to the city boundary.
   - Normalize attributes and cuisine as described in the design.
   - Hours: `clean()` fallback, fixed reference week, after-midnight fix, `hours_state`.
   - Anchors: station merge rule, kiez points, street clustering.
   - Upsert by OSM id; skip places whose content hash hasn't changed; delete places that disappeared. Print counts (inserted / updated / unchanged / deleted).
5. **Coverage report** (e.g. `uv run python -m cityscout.report berlin`): writes `docs/reports/berlin-coverage.md` with place counts by category, hours coverage and `hours_state` split, attribute coverage, area and anchor counts, freshness buckets. The numbers should roughly match spike 1.

## Done when

- `docker compose up -d`, then ingest, then report works from a clean clone, following a short "Getting started" section you add to `README.md`.
- A second ingest run reports almost everything as unchanged.
- These SQL checks give sensible results (put them in `docs/reports/berlin-coverage.md` or a `sql/checks.sql`):
  - cafés in Kreuzberg open on Sunday at 10:30;
  - places within 500 m of the "warschauer strasse" station anchor;
  - how many street clusters "hauptstrasse" has.
- The few tests pass.

## Output

Your final message: under 300 words with what was built, the coverage numbers, anything that differed from the spike, and open questions. I will paste it back into the main session.
