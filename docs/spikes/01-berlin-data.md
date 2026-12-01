# Spike 1: What does Berlin's OpenStreetMap data really contain?

**Handoff doc for a fresh session.** Read `docs/design.md` first for the project. This spike answers data questions with numbers before we build anything.

## Context (short)

CityScout answers questions like "quiet café open now in Kreuzberg with Wi-Fi" or "vegan dinner near Warschauer Str. open at 22:30". Decisions already made:
- OpenStreetMap only (no Overture for now). No H3; PostGIS does geo.
- Areas = OSM neighborhood polygons. "Near X" = a station/stop or a **street** plus a radius.
- Opening hours become a 672-bit week (7 days × 96 quarter-hours).
- Python runs **natively on Windows** (Python 3.13 and uv are installed; Docker Desktop is available for Postgres later, but this spike shouldn't need it).

## Rules

- Timebox: about half a day. Stop early if the answers are clear.
- Throwaway code: scripts only, no package structure, no tests, no abstractions.
- Put scripts in `spikes/01_data/`. Put downloads in `data/` (add `data/` to `.gitignore`).
- Keep things light and readable. Don't build ingest, a database or a UI.
- Don't commit or push; the main session handles git.

## Questions to answer

1. **Tooling on Windows.** Can we read the Geofabrik Berlin `.osm.pbf` natively?
   - Try `osmium` (pyosmium) first. If it won't install or run, try one alternative (e.g. `pyrosm`, or DuckDB's spatial `ST_ReadOSM`) and say which one works.
   - Which `opening_hours` parser works on Windows? Try `opening-hours-py` first; note any alternative you tried.
2. **Places.** How many food and drink places are there (amenity = cafe, restaurant, bar, pub, fast_food, biergarten, ice_cream; plus anything else worth including)? Count nodes vs. ways (buildings), since ways need a centroid.
3. **Opening hours.**
   - How many places have `opening_hours`?
   - How many does the parser handle? Group the failures (top ~10 patterns) with an example of each.
   - How many use things a weekly bitset can't express (`PH`, `SH`, months/dates, `sunrise`, `week`)? Can we still fill a sensible week for them?
   - Write a tiny function: opening_hours string → 672-bit week. Check it by hand on ~10 varied examples, including one that crosses midnight (e.g. `Fr-Sa 18:00-02:00`). Print the examples and the result in a readable form.
4. **Attributes.** Coverage (count and %) of the filterable tags among food and drink places: `internet_access` (and its values), `outdoor_seating`, `diet:vegan`, `diet:vegetarian`, `wheelchair`, `cuisine`. Note messy values that need cleanup.
5. **Areas.** Are Berlin's neighborhoods (Ortsteile, `admin_level=10`) in the extract as polygons? How many? Do Kreuzberg, Neukölln and Friedrichshain resolve cleanly by name? Note any name clashes (e.g. district vs. neighborhood with the same name).
6. **"Near X" anchors.**
   - Stations/stops: how many named `railway=station`/`public_transport=station`/`stop_position` etc.? Does "Warschauer Straße" resolve to one sensible point, or several (U-Bahn, S-Bahn, tram)? How would we pick or merge them?
   - Streets: how many named `highway=*` ways? A street is many ways with the same name; does merging by name work for "Warschauer Str." (abbreviation `Str.` vs `Straße`)? Are there same-name streets in different places in Berlin?
7. **Text for "vibe" search.** For an average place, what text do we actually have (name, cuisine, `description`, `note`, others)? How many places have a `description`? Show 5 random places as the document we'd embed. A one-line verdict: is vector search on this text likely to help?
8. **Freshness.** Is the last-edit timestamp available per element? Rough distribution (how many edited in the last 1, 3, 5+ years)?

## Output

1. Write `docs/spikes/01-berlin-data-results.md`: one short section per question with the numbers, the examples and a one-line recommendation. End with:
   - **Libraries to use** (OSM reading, opening hours).
   - **Surprises / design changes** to `docs/design.md`, if any.
   - **Open questions** for the main session.
2. Your final message: a summary of under 300 words with the key numbers and recommendations, which I will paste back into the main session.
