-- Sanity checks over the ingested data. The coverage report runs each block and shows the result.
-- Bit index for a time: day*96 + hour*4 + minute/15, Monday = day 0.

-- name: Cafés in Kreuzberg open on Sunday at 10:30
SELECT p.name, p.opening_hours
FROM places p
JOIN areas a ON a.city = p.city AND a.level = 10 AND a.name = 'Kreuzberg' AND ST_Covers(a.geom, p.geom)
WHERE p.category = 'cafe' AND p.hours_state = 'ok'
  AND get_bit(p.open_bits, 6*96 + 10*4 + 2) = 1
ORDER BY p.name;

-- name: Places within 500 m of the "warschauer strasse" station anchor, by category
SELECT p.category, count(*) AS places
FROM anchors a
JOIN places p ON ST_DWithin(p.geom::geography, a.geom::geography, 500)
WHERE a.kind = 'station' AND a.norm_name = 'warschauer strasse'
GROUP BY p.category
ORDER BY places DESC;

-- name: Street clusters named "hauptstrasse"
SELECT a.cluster, round(ST_Length(a.geom::geography)) AS length_m, ar.name AS neighborhood
FROM anchors a
LEFT JOIN LATERAL (
    SELECT name FROM areas WHERE level = 10 AND city = a.city
    ORDER BY geom <-> ST_PointOnSurface(a.geom) LIMIT 1) ar ON true
WHERE a.kind = 'street' AND a.norm_name = 'hauptstrasse'
ORDER BY a.cluster;
