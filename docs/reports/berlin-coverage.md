# Berlin coverage

Generated 2026-12-01 by `uv run python -m cityscout.report berlin`. 13,986 places. Percentages are of all places unless stated otherwise.

## Places by category

| category | places | named % | has hours % | usable hours % |
|---|---|---|---|---|
| restaurant | 4,753 | 99.5 | 78.1 | 77.7 |
| fast_food | 2,875 | 97.9 | 52.7 | 52.3 |
| cafe | 2,620 | 98.8 | 69 | 68.6 |
| bakery | 1,241 | 98.6 | 74 | 73.7 |
| bar | 987 | 98.8 | 49.9 | 49.6 |
| pub | 891 | 99 | 57.8 | 57.7 |
| ice_cream | 345 | 95.4 | 61.7 | 61.4 |
| nightclub | 138 | 99.3 | 39.9 | 39.1 |
| biergarten | 119 | 88.2 | 58.8 | 58 |
| food_court | 17 | 76.5 | 47.1 | 47.1 |
| **total** | 13,986 | 98.7 | 66.5 | 66.2 |

## Opening hours

`hours_state`: **ok** = parsed with some open time; **unknown** = parsed but no time range (`off`, comments); **unparsed** = fails even after `clean()`; empty = no `opening_hours` tag.

| hours_state | places | % |
|---|---|---|
| ok | 9,258 | 66.2 |
| (no tag) | 4,680 | 33.5 |
| unknown | 35 | 0.3 |
| unparsed | 13 | 0.1 |

## Attributes

| attribute | yes | no | known % |
|---|---|---|---|
| cuisine | 7,130 |  | 51 |
| wifi | 702 | 321 | 7.3 |
| wheelchair | 3,477 | 3,164 | 47.5 |
| vegan | 1,938 | 435 | 17 |
| outdoor_seating | 7,193 | 1,224 | 60.2 |
| vegetarian | 3,343 | 135 | 24.9 |

Wi-Fi among cafés: 443 of 2620 (16.9%) tagged.

Top cuisines:

| cuisine | places |
|---|---|
| italian | 838 |
| kebab | 672 |
| pizza | 644 |
| coffee_shop | 552 |
| asian | 501 |
| burger | 457 |
| vietnamese | 422 |
| german | 401 |
| turkish | 275 |
| sushi | 272 |
| indian | 261 |
| chinese | 205 |
| regional | 196 |
| cake | 190 |
| ice_cream | 181 |

## Areas and anchors

| type | kind | count | names |
|---|---|---|---|
| anchor | kiez | 611 | 561 |
| anchor | station | 397 | 395 |
| anchor | street | 11,496 | 10,143 |
| area | district (level 9) | 12 | 12 |
| area | neighborhood (level 10) | 97 | 97 |

Names at both district and neighborhood level: Lichtenberg, Mitte, Neukölln, Pankow, Reinickendorf, Spandau.

Street names with more than one cluster: 754 of 10143. Most clusters:

| street | clusters |
|---|---|
| hauptweg | 25 |
| rosenweg | 16 |
| wiesenweg | 15 |
| grenzweg | 12 |
| waldstrasse | 12 |
| berliner strasse | 11 |
| lindenstrasse | 11 |
| schwarzer weg | 11 |

## Freshness

Date = `check_date:opening_hours` → `check_date` → last edit of the element. Hours are stale when that date is more than 3 years old.

| bucket | places | % | with usable hours |
|---|---|---|---|
| < 1 year | 5,759 | 41.2 | 4,174 |
| 1-3 years | 5,685 | 40.6 | 3,764 |
| 3-5 years | 1,790 | 12.8 | 1,062 |
| 5+ years | 752 | 5.4 | 258 |

## SQL checks

From `sql/checks.sql`.

### Cafés in Kreuzberg open on Sunday at 10:30

```sql
SELECT p.name, p.opening_hours
FROM places p
JOIN areas a ON a.city = p.city AND a.level = 10 AND a.name = 'Kreuzberg' AND ST_Covers(a.geom, p.geom)
WHERE p.category = 'cafe' AND p.hours_state = 'ok'
  AND get_bit(p.open_bits, 6*96 + 10*4 + 2) = 1
ORDER BY p.name;
```

| name | opening_hours |
|---|---|
| 19grams Schlesi | Mo-Fr 08:00-17:00; Sa-Su 10:00-17:00 |
| 42 Inspiring Coffee | Tu-Fr 08:00-17:00; Sa,Su 08:00-17:00 |
| 44 Brekkie | Mo-Fr 08:00-18:00; Sa,Su,PH 09:00-18:00 |
| Akin Simit Frühstückshaus | Mo-Su 06:00-20:00 |
| Akkurat | Mo-Fr 08:30-16:00; Sa-Su 10:00-16:00 |
| Annelies | We-Mo 10:00-16:00 |
| antep baklava | Mo-Su 09:00-23:30 |
| Atelier 22 Coffee & Art | Mo off; Tu-Fr 09:00-17:30; Sa-Su 10:00-17:00 |
| Backyard | Mo, Th-Su 10:00-17:00 |
| bagel coffee culture | Mo-Fr 08:00-18:00; Sa 08:30-18:30; Su 09:00-18:00 |
| Barcomi's Café & Kaffeerösterei | Mo-Th 10:00-18:00; Fr-Su,PH 10:00-19:00; Dec 24 "bis 16:00"; Dec 25-26 off; Dec 31 "bis 18:00"; Jan 01 "ab 11:00" |
| Baretto | Mo-Fr 08:00-18:00; Sa,Su,PH 09:00-18:00 |
| Bar Italia | Mo-Su,PH 08:00-18:00 |
| Bonanza | Mo-Fr 09:00-18:00; Sa,Su 10:00-18:00 |
| Bonjour | Mo-Fr 05:30-20:00; Sa-Su 08:00-20:00 |

…and 83 more (98 rows).

### Places within 500 m of the "warschauer strasse" station anchor, by category

```sql
SELECT p.category, count(*) AS places
FROM anchors a
JOIN places p ON ST_DWithin(p.geom::geography, a.geom::geography, 500)
WHERE a.kind = 'station' AND a.norm_name = 'warschauer strasse'
GROUP BY p.category
ORDER BY places DESC;
```

| category | places |
|---|---|
| fast_food | 34 |
| restaurant | 26 |
| nightclub | 14 |
| cafe | 10 |
| bakery | 6 |
| pub | 6 |
| bar | 4 |
| ice_cream | 2 |

### Street clusters named "hauptstrasse"

```sql
SELECT a.cluster, round(ST_Length(a.geom::geography)) AS length_m, ar.name AS neighborhood
FROM anchors a
LEFT JOIN LATERAL (
    SELECT name FROM areas WHERE level = 10 AND city = a.city
    ORDER BY geom <-> ST_PointOnSurface(a.geom) LIMIT 1) ar ON true
WHERE a.kind = 'street' AND a.norm_name = 'hauptstrasse'
ORDER BY a.cluster;
```

| cluster | length_m | neighborhood |
|---|---|---|
| 1 | 5,765 | Rummelsburg |
| 2 | 5,662 | Blankenfelde |
| 3 | 5,376 | Schöneberg |
| 4 | 3,695 | Rosenthal |
| 5 | 1,741 | Französisch Buchholz |
| 6 | 1,283 | Alt-Hohenschönhausen |
| 7 | 700 | Staaken |
| 8 | 698 | Heinersdorf |
| 9 | 64 | Blankenfelde |
| 10 | 8 | Mariendorf |
