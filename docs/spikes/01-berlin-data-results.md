# Spike 1 results: Berlin OpenStreetMap data

Data: Geofabrik `berlin-latest.osm.pbf` (95.7 MB), downloaded 2026-12-01. Scripts are in `spikes/01_data/`; outputs (JSON lines, text dumps) are in `data/spike01/`.
"Core places" means amenity = cafe, restaurant, bar, pub, fast_food, biergarten, ice_cream. Percentages are of the 12,716 core places unless stated otherwise.

To re-run:
```
cd spikes/01_data
uv venv --python 3.13 .venv
uv pip install --python .venv osmium opening-hours-py tzdata
.venv/Scripts/python extract.py   # ~85 s, one pass, writes data/spike01/*.jsonl
.venv/Scripts/python q2_places.py   # and q3_hours.py, q3b_spill.py, q3c_clean.py, q478_attrs_text_fresh.py, q56_areas_anchors.py
```

---

## 1. Tooling on Windows

- **pyosmium (`osmium` 4.3.2)** installs from a prebuilt wheel under Python 3.13 and runs natively. One `SimpleHandler` pass with node locations (`idx="flex_mem"`) and multipolygon assembly (`area` callback) reads the whole file in **84 s**. It provides element timestamps and versions. I didn't need to try an alternative.
- **`opening-hours-py` 2.1.6** (Rust-based) also installs from a wheel and works. It parses all 8,406 strings and builds their weeks in **0.5 s**. Two gotchas: `timezone=` takes a `ZoneInfo` object, not a string, and Windows needs the `tzdata` package. It understands PH (via `country="DE"`), months, `week`, `sunrise`/`sunset` (with coordinates), `+` and comments.

**Recommendation:** use pyosmium for reading and opening-hours-py for hours.

## 2. Places

| category | node | way | rel | total |
|---|---:|---:|---:|---:|
| restaurant | 4,590 | 220 | 0 | 4,810 |
| fast_food | 2,555 | 347 | 0 | 2,902 |
| cafe | 2,565 | 82 | 1 | 2,648 |
| bar | 967 | 24 | 0 | 991 |
| pub | 872 | 20 | 0 | 892 |
| ice_cream | 340 | 9 | 0 | 349 |
| biergarten | 47 | 77 | 0 | 124 |
| **core total** | **11,936 (94%)** | **779** | **1** | **12,716** |

All mapped ways are closed, so a centroid works for each one. 12,548 of the 12,716 (98.7%) have a name.

Worth including as well: `shop=bakery` (1,256; many Berlin bakeries work as cafés), `amenity=nightclub` (138), `shop=deli` (160), `shop=coffee` (73), `shop=pastry`/`confectionery` (154) and `amenity=food_court` (17). Leave out `community_centre`, `canteen` (mostly non-public) and `vending_machine`.

**Recommendation:** ingest the core set plus bakery, nightclub and food_court (~14.1k places). For ways and relations, store the polygon centroid (or `ST_PointOnSurface`).

## 3. Opening hours

- **Coverage:** 8,406 of 12,716 (**66.1%**) have `opening_hours`. By category: restaurant 78%, cafe 69%, ice_cream 62%, biergarten 59%, pub 58%, fast_food 53%, bar 50%.
- **Parsed as-is:** 8,375 (**99.6%**). The 31 failures, grouped by hand (some strings have two problems, so the counts add up to more than 31):

| # | Pattern | Example |
|---:|---|---|
| 8 | comma instead of `;` between rules | `Su-Th 11:30-24:00,Fr-Sa 11:30-01:00; PH off` |
| 7 | spaces around `-` / double spaces | `Tu - Th 17:00 - 02:00; Fr, Sa 17:00 - 04:00` |
| 5 | no space between day and time | `Mo-Su11:00-24:00` |
| 5 | free text only | `bis auf Weiteres geschlossen`, `irregular`, `Öffnet Demnächst` |
| 3 | German `So`, `Sa+So` | `Mo-Fr 08:00-19:00; Sa+So 09:00-19:00` |
| 2 | `\|\|` fallback with a comment or free text | `Sa,Su,PH 11:00 - sunset \|\| Mo - Fr "Eiscreme"` |
| 2 | missing colon / 1-digit hour | `Sa 10:00-1600`, `We - Mo 10:00 - 0:00` |
| 1 | line break inside value | `Su-Th 11:00-23:00;\nFr-Sa 11:00-24:00` |
| 1 | `Dec 24,31 off` | `…; Mo off; Dec 24,31 off` |
| 1 | relative date ranges | `Mar Su[-1]-Oct Su[-1] - 1 day Mo-Su 14:00-17:00, …` |

  A ~10-line `clean()` (`hours.py`) runs only when the raw string fails. It recovers **20 of 31**, which brings the total to **8,395 / 8,406 (99.9%)**. The rest is free text: keep the raw string and treat the hours as unknown.
- **Constructs a weekly bitset can't express exactly** (share of parsed strings):

| Construct | Count | % |
|---|---:|---:|
| `PH` | 1,109 | 13.2% |
| months/dates | 139 | 1.7% |
| sunrise/sunset/dusk | 5 | 0.1% |
| `easter` | 2 | <0.1% |
| `SH`, `week N` | 0 | 0% |
| open end `+` | 647 | 7.7% |
| comments `"…"` | 100 | 1.2% |

  Only **1.7%** use months, dates, sun times or `week`. All of these still give a sensible week: each string is evaluated over a real reference week, so a summer week fills in the summer rules. A June week and a December week differ for **122 places (1.5%)**. PH is dropped because the reference week has no holidays.
- **Function:** `hours.to_week(s, start, coords) -> (open_bits, unknown_bits)` in `spikes/01_data/hours.py`. It calls `OpeningHours.intervals()` from Monday 00:00 to the next Monday 00:00 (Europe/Berlin, a week without holidays or a DST change). Bit `d*96 + q` is set when the place is open at the start of that quarter-hour. Hand-checked examples, abbreviated (full output in `data/spike01/hours_examples.txt`):

```
Fr-Sa 18:00-02:00              Fr 18:00-24:00 | Sa 00:00-02:00,18:00-24:00 | Su 00:00-02:00   ✓ crosses midnight
Mo-Fr 07:30-19:00; Sa 09:00-16:00; Su off   Mo–Fr 07:30-19:00 | Sa 09:00-16:00 | Su -   ✓
Tu-Su 12:00-15:00,17:30-22:30; Mo off      Mo - | Tu–Su 12:00-15:00,17:30-22:30            ✓ split shift
Mo-Sa 10:00-20:00; PH off      Mo–Sa 10:00-20:00 | Su -                                    ✓ PH ignored
24/7 and Mo-Su 00:00-24:00     all 672 bits set                                           ✓
Apr-Sep Mo-Su 12:00-22:00; Oct-Mar Sa-Su 12:00-18:00
                               [Jun] daily 12:00-22:00   [Dec] Sa,Su 12:00-18:00           ✓ seasonal
Su 10:00-sunset                [Jun] Su 10:00-21:30      [Dec] Su 10:00-16:00              ✓ sun times
Mo-Fr 17:00+                   Mo–Fr 17:00-24:00  (open end → open until midnight)         ~ acceptable
We 18:00-24:00; week 2-52/2 Mo 10:00-12:00   [Jun] Mo 10-12 + We   [Dec] We only           ✓ even/odd week
Mo-Th 11:00-23:00; Fr-Sa 11:00-01:00; Su 12:00-22:00
                               Fr 11:00-24:00 | Sa 00:00-01:00,11:00-24:00 | Su 12:00-22:00  ⚠ see below
```

- ⚠ **Midnight spill can be cut by a later rule.** Under the OSM spec, a later `Su …` rule replaces all of Sunday, including the Saturday 00:00–01:00 spill-over. The parser follows the spec, but mappers almost always mean "open until 01:00 Saturday night". **191 strings (2.3%)** lose after-midnight slots this way. Bars and late restaurants are hit most, which hurts queries like "open at 00:30". Fix in ingest: OR in each `;` rule's own bits for 00:00–06:00 (`q3b_spill.py` already computes this).
- **"All closed" weeks:** 32 strings, e.g. `off`, `Mo off`, `PH off`, `closed "until June 2023"`. Treat a value with no time range as **unknown hours**, not as "always closed".

**Recommendation:** run `to_week` on one fixed reference week, with `clean()` as a fallback and the spill fix. Store `open_bits` and a separate `hours_state` (ok / unknown / unparsed) next to the raw string. Optionally refresh the bitset per season (only 1.5% change).

## 4. Attributes (n = 12,716 core places)

| Tag | Count | % | Values / notes |
|---|---:|---:|---|
| `internet_access` | 958 | **7.5%** | wlan 613, no 281, yes 61, `wlan (pw: …)` 1. Also `internet_access:fee` 369 (no 223, customers 141) and a stray `wifi=no` ×15 |
| `outdoor_seating` | 7,783 | **61.2%** | yes 6,310, no 995, plus 12 "type" values (sidewalk 335, pedestrian_zone, terrace, garden, patio…) that all mean yes |
| `diet:vegan` | 2,370 | **18.6%** | yes 1,815, only 103, no 440, limited 12 |
| `diet:vegetarian` | 3,478 | **27.4%** | yes 3,238, only 92, no 136, limited 12 |
| `wheelchair` | 7,893 | **62.1%** | yes 3,007, no 2,882, limited 1,996 (+ `yes;used`, `limited;yes`) |
| `cuisine` | 7,186 | **56.5%** | 1,387 multi-valued (`;`); 287 distinct tokens after splitting, 125 used once. Messy: free text (`Ein_mittagessen_täglich_wechselnd`), capitals (`Nigerian`, `Swiss`), spaces (`banh mi`), `coffee_shop` |
| also: `smoking` 27%, `takeaway` 14%, `indoor_seating` 53%, `check_date` 35%, `check_date:opening_hours` 24%, `website`/`contact:website` 42% combined |

Cleanup needed:
- Map outdoor_seating types to yes.
- Map wlan/yes/wifi to Wi-Fi.
- Split `cuisine` on `;`, lowercase it, map space→`_`, drop tokens longer than ~25 characters.
- `delivery` sometimes holds opening hours.
- Only 348 of 2,648 cafés (13%) are tagged with Wi-Fi.

**Recommendation:** store each filter as three values: yes / no / unknown. For Wi-Fi, treat "unknown" as a soft match. Otherwise "café with Wi-Fi" drops 87% of cafés, so the answer must say "Wi-Fi confirmed for N places".

## 5. Areas

- `admin_level=10` (Ortsteile): 98 relations in the file, **97 assembled as polygons**. That matches Berlin's 97 Ortsteile; the one that failed is a clipped relation outside the city. No duplicate names at level 10.
- `admin_level=9` (Bezirke): 42 relations, 14 assembled: the 12 Berlin Bezirke plus Gosen and Schönerlinde (Brandenburg). The rest are clipped Brandenburg relations. So the extract reaches **beyond Berlin's border**; clip to the `admin_level=4` Berlin polygon during ingest.
- **Kreuzberg** and **Friedrichshain** resolve cleanly: one level-10 polygon each, and the Bezirk is named `Friedrichshain-Kreuzberg`. **Neukölln** clashes: it exists at level 9 (Bezirk) and at level 10 (Ortsteil). Six names clash this way: **Lichtenberg, Mitte, Neukölln, Pankow, Reinickendorf, Spandau**. Each also has `place=suburb`/`borough` nodes with the same name.
- Informal neighborhoods (Kieze) exist only as points: 336 `place=neighbourhood` nodes and 213 `place=quarter` nodes (e.g. Scheunenviertel, Rixdorf, Spandauer Vorstadt), plus 70 neighbourhood ways/relations.

**Recommendation:** use level-10 polygons as "areas". When a name exists at both level 9 and level 10, default to the Ortsteil and mention the Bezirk ("Neukölln (Ortsteil); say 'Bezirk Neukölln' for the whole district"). Treat Kiez names as "near X" point anchors.

## 6. "Near X" anchors

- **Stations/stops** (named): stop_position 6,585, bus_stop 1,834, tram_stop 915, railway=stop 831, platforms ~1,226, subway_entrance 598, `railway=station` 287, halt 69, `public_transport=station` 52. **455 station features, 416 distinct names.**
- **"Warschauer Str."** matches **25 features within 449 m**: 2 `railway=station` nodes (S-Bahn `station=light_rail`, U-Bahn `station=subway`) plus tram stops, platforms and stop positions. Names vary: `Warschauer Straße`, `S+U Warschauer Straße`, `S Warschauer Straße` and intersection-style names (`Grünberger Straße/Warschauer Straße`). Alexanderplatz looks the same (2 stations, 32 features, 348 m).
- **Merge rule:** use only `railway=station|halt` and `public_transport=station` as station anchors. Normalize the name (strip `S `/`U `/`S+U `, ß→ss, `Str.`→`strasse`). Merge stations with the same normalized name within ~500 m into one anchor at their centroid. Use bus and tram stops only when no station matches. Only 2 normalized station names are >1.5 km apart (`hauptbahnhof`, `friedrichshagen`).
- **Streets:** 109,263 named `highway=*` ways; road types account for 97,120 ways and **10,568 distinct names** (9.2 ways per name). `Warschauer Straße` = 48 ways, 3.6 km. OSM never uses `Str.` in street names (0 cases), so only the query side needs normalizing; it then matches `Warschauer Straße`.
- **Same-name streets:** **953 names (9.0%)** form more than one separate cluster when grouped by distance. Examples: Hauptstraße 11 clusters, Berliner Straße 16, Bahnhofstraße 11, Dorfstraße 11, Goethestraße 16, Lindenstraße 15, and Karl-Marx-Straße 8 (the clustering is rough). These are the old villages merged into Berlin.

**Recommendation:** each anchor = (normalized name, cluster) → a merged geometry (`ST_Union` of the ways for a street, a centroid for a station). When a name has several clusters, ask the user or rank by the area mentioned. Prefer a station over a street when both match ("Warschauer Str." is both).

## 7. Text for "vibe" search

- Only **354 places (2.8%)** have any `description*`, averaging 42 characters, and much of it is operational ("Minimum 20 € für Kartenzahlung"). `note` 147, `alt_name` 134, `brand` 1,222 (chains).
- A place has 13 tags on average, but most are address and contact tags. The document we would embed has a median length of **87 characters** (p90 145):

```
Milchmädchen | cafe | outdoor_seating=yes; internet_access=wlan; wheelchair=no; smoking=outside; takeaway=yes | Grimmstraße 30
Ristorante I Due Amici | restaurant | cuisine: italian, pizza, mediterranean | Erich-Thilo-Straße 12
Come Và Và | restaurant | cuisine: italian, pizza | outdoor_seating=yes | Danziger Straße 144
(no name) | restaurant | cuisine: vietnamese
Big Sub | fast food | cuisine: burger, american | halal=yes; vegan=no; vegetarian=yes; outdoor_seating=terrace; wheelchair=yes
```

**Verdict:** vector search on this text will add little beyond the structured filters and name/cuisine keyword search. It may help with fuzzy cuisine terms ("ramen" → japanese, "brunch" → breakfast/cafe). Keep it in the plan as an eval row, but expect "quiet" or "cozy" to be unanswerable from OSM alone.

## 8. Freshness

- A timestamp and version are available for **every** element (12,716 / 12,716).
- Last edit: **47.7%** within 1 year, **37.0%** 1–3 years ago, **10.3%** 3–5 years ago, **5.0%** 5+ years ago.
- A better signal for hours: `check_date:opening_hours` or `check_date` exists on **4,225 of 8,406 (50%)** places that have hours. The element timestamp also changes for unrelated edits, so it overstates freshness.

**Recommendation:** confidence = `check_date:opening_hours` → `check_date` → element timestamp, in that order. Flag hours as stale when the chosen date is >3 years old.

---

## Libraries to use

- **OSM reading:** `osmium` (pyosmium) 4.3.x, `SimpleHandler` with `locations=True, idx="flex_mem"` and an `area` callback.
- **Opening hours:** `opening-hours-py` 2.1.x (`import opening_hours`), plus `tzdata` on Windows. Pass `timezone=ZoneInfo("Europe/Berlin"), country="DE", coords=(lat, lon)`.

## Surprises / design changes for `docs/design.md`

1. **Bitset section:** add a `hours_state` (ok / unknown / unparsed) column. A rule with no time range (`off`, `Mo off`) means unknown, not closed. Add the after-midnight spill fix (2.3% of strings, mostly late venues). Document the reference-week method, which handles seasonal rules better than "drop them"; only PH really gets dropped.
2. **Attributes are three-valued.** Wi-Fi coverage is 7.5%, so Wi-Fi can't be a hard filter without returning almost nothing. Outdoor seating (61%) and wheelchair (62%) are fine as hard filters; vegan (19%) is borderline.
3. **The extract goes beyond Berlin:** clip to the `admin_level=4` boundary. Adding a city also needs the city's own boundary relation, not just the Geofabrik extract.
4. **Area name clashes** (6 Bezirk/Ortsteil names) and **street name clashes** (9% of names): "anchor ambiguous → ask" will happen in practice, especially for Hauptstraße, Berliner Straße and similar.
5. **Kiez names** are point features, so treat them as "near" anchors, not areas.
6. **Freshness** should use `check_date:opening_hours` first (50% of places with hours have a check date).
7. **Category set:** add `shop=bakery` (1.3k), `nightclub` and `food_court`.

## Open questions for the main session

1. Wi-Fi: treat "unknown" as a soft match with a visible caveat, or as a strict filter? (The recommendation above is soft.)
2. Reference week: one fixed summer week, or recompute the bitset per season or month (1.5% of places change)?
3. `+` open end (7.7%) currently means "open until midnight". OK, or cap it at e.g. +3 h?
4. Bezirk vs Ortsteil with the same name: default to the Ortsteil, or ask?
5. Should bakeries count as "café" for queries like "café open now"?
6. Do we need a point-in-polygon count of places outside Berlin's border before ingest? (Not measured here; the extract clearly spills over.)
