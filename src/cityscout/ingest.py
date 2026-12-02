"""Ingest a city's OpenStreetMap extract into Postgres.

Run: uv run python -m cityscout.ingest berlin

One pyosmium pass collects places, the city boundary, admin areas, stations, kiez names and named
streets. Postgres then clips everything to the boundary, merges stations, clusters streets and
upserts places by OSM id (unchanged content hash -> skipped; gone from the extract -> deleted).
"""
import hashlib
import json
import sys
import time
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

import osmium
from psycopg.types.json import Jsonb

from . import hours, normalize as nz
from .db import ROOT, apply_schema, connect, load_city

ROAD = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
        "living_street", "pedestrian", "motorway_link", "trunk_link", "primary_link",
        "secondary_link", "tertiary_link"}   # no 'service': mostly allotment paths and driveways
STATION_MERGE_M = 500   # same-name stations closer than this become one anchor
STREET_GAP_M = 400      # same-name street ways closer than this belong to one cluster
STREET_MIN_M = 100      # shorter street clusters are stubs, not useful anchors

PLACE_COLS = ["osm_type", "osm_id", "name", "category", "address", "cuisine", "wifi", "outdoor_seating",
              "vegan", "vegetarian", "wheelchair", "opening_hours", "open_bits", "hours_state",
              "fresh_date", "tags", "content_hash"]


def download(cfg):
    path = ROOT / "data" / cfg["extract_url"].rsplit("/", 1)[1]
    if not path.exists():
        path.parent.mkdir(exist_ok=True)
        print(f"downloading {cfg['extract_url']} ...")
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(cfg["extract_url"], tmp)
        tmp.rename(path)
    return path


class Reader(osmium.SimpleHandler):
    """Collects raw features; geometry as WKT (lon/lat), clipping happens in PostGIS."""

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.amenity = set(cfg["categories"].get("amenity", []))
        self.shop = set(cfg["categories"].get("shop", []))
        self.levels = {str(cfg["district_level"]), str(cfg["neighborhood_level"])}
        self.wkt = osmium.geom.WKTFactory()
        self.places, self.areas, self.stations, self.kiez, self.streets = [], [], [], [], []
        self.boundary = None

    def category(self, t):
        if t.get("amenity") in self.amenity:
            return t["amenity"]
        if t.get("shop") in self.shop:
            return t["shop"]
        return None

    def feature(self, otype, oid, t, wkt, latlon, edited):
        cat = self.category(t)
        if cat:
            self.places.append((otype, oid, cat, t, wkt, latlon, edited))
        name = t.get("name")
        if not name:
            return
        if t.get("railway") in ("station", "halt") or t.get("public_transport") == "station":
            self.stations.append((name, wkt))
        if t.get("place") in ("neighbourhood", "quarter"):
            self.kiez.append((name, wkt))

    def node(self, n):
        if not n.tags:
            return
        t = {tag.k: tag.v for tag in n.tags}
        loc = n.location
        self.feature("n", n.id, t, self.wkt.create_point(n), (loc.lat, loc.lon), n.timestamp.date())

    def way(self, w):
        t = w.tags
        if t.get("highway") in ROAD and "name" in t:
            try:
                self.streets.append((t["name"], self.wkt.create_linestring(w)))
            except Exception:
                pass  # degenerate way (fewer than two distinct locations)

    def area(self, a):
        t = {tag.k: tag.v for tag in a.tags}
        from_way = a.from_way()
        oid = a.orig_id()
        is_admin = t.get("boundary") == "administrative" and not from_way
        is_boundary = is_admin and oid == self.cfg["boundary_relation"]
        anchor = "name" in t and (t.get("railway") in ("station", "halt") or t.get("public_transport") == "station"
                                  or t.get("place") in ("neighbourhood", "quarter"))
        wanted = (is_boundary or (is_admin and t.get("admin_level") in self.levels and "name" in t)
                  or self.category(t) or anchor)
        if not wanted:
            return
        try:
            wkt = self.wkt.create_multipolygon(a)
        except Exception:
            return
        if is_boundary:
            self.boundary = wkt
            return
        if is_admin and t.get("admin_level") in self.levels and "name" in t:
            self.areas.append((t["name"], int(t["admin_level"]), oid, wkt))
            return
        ring = next(iter(a.outer_rings()))
        lat = sum(nd.lat for nd in ring) / len(ring)
        lon = sum(nd.lon for nd in ring) / len(ring)
        self.feature("w" if from_way else "r", oid, t, wkt, (lat, lon), a.timestamp.date())


def place_rows(cfg, raw):
    """Normalize raw places into rows for `places` (plus their WKT geometry)."""
    start = datetime.fromisoformat(cfg["reference_week"]).replace(tzinfo=ZoneInfo(cfg["timezone"]))
    assert start.weekday() == 0, "reference_week must be a Monday"
    for otype, oid, cat, t, wkt, latlon, edited in raw:
        oh = t.get("opening_hours")
        bits, state = hours.week_bits(oh, start, latlon, cfg["country"]) if oh else (None, None)
        row = {
            "osm_type": otype, "osm_id": oid, "name": t.get("name"), "category": cat,
            "address": nz.address(t), "cuisine": nz.cuisine(t), "wifi": nz.wifi(t),
            "outdoor_seating": nz.outdoor_seating(t), "vegan": nz.diet(t, "vegan"),
            "vegetarian": nz.diet(t, "vegetarian"), "wheelchair": nz.wheelchair(t),
            "opening_hours": oh, "open_bits": hours.to_bitstring(bits) if bits else None,
            "hours_state": state, "fresh_date": nz.fresh_date(t, edited), "tags": t,
        }
        # Hash every stored value, so a change in tags, geometry or our own normalization counts.
        blob = json.dumps({**row, "geom": wkt}, sort_keys=True, default=str, ensure_ascii=False)
        row["content_hash"] = hashlib.sha1(blob.encode()).hexdigest()
        row["tags"] = Jsonb(t)
        yield [row[c] for c in PLACE_COLS] + [wkt]


def copy(cur, table, cols, rows):
    with cur.copy(f"COPY {table} ({', '.join(cols)}) FROM STDIN") as cp:
        for r in rows:
            cp.write_row(r)


def metric_srid(cfg):
    lat, lon = cfg["center"]
    return (32600 if lat >= 0 else 32700) + int((lon + 180) // 6) + 1   # UTM zone


def load(conn, cfg, r):
    city, srid = cfg["slug"], metric_srid(cfg)
    cur = conn.cursor()

    # Boundary, subdivided so point-in-polygon tests stay fast.
    cur.execute("CREATE TEMP TABLE boundary ON COMMIT DROP AS "
                "SELECT ST_Subdivide(ST_GeomFromText(%s, 4326), 256) AS geom", (r.boundary,))
    cur.execute("CREATE INDEX ON boundary USING gist (geom)")
    inside = "EXISTS (SELECT 1 FROM boundary b WHERE ST_Intersects(b.geom, {}))"

    # Places: stage, clip, upsert, delete what's gone.
    cur.execute("CREATE TEMP TABLE stage (LIKE places INCLUDING DEFAULTS, wkt text) ON COMMIT DROP")
    cur.execute("ALTER TABLE stage ALTER COLUMN geom DROP NOT NULL, ALTER COLUMN city DROP NOT NULL")
    copy(cur, "stage", PLACE_COLS + ["wkt"], place_rows(cfg, r.places))
    cur.execute("UPDATE stage SET city = %s, geom = ST_PointOnSurface(ST_GeomFromText(wkt, 4326))", (city,))
    cur.execute(f"DELETE FROM stage s WHERE NOT {inside.format('s.geom')}")
    cur.execute("SELECT count(*) FROM stage")
    total = cur.fetchone()[0]
    cols = PLACE_COLS + ["city", "geom"]
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in ("osm_type", "osm_id"))
    cur.execute(f"""
        INSERT INTO places ({', '.join(cols)}) SELECT {', '.join(cols)} FROM stage
        ON CONFLICT (osm_type, osm_id) DO UPDATE SET {updates}
        WHERE places.content_hash IS DISTINCT FROM EXCLUDED.content_hash
        RETURNING (xmax = 0)""")
    flags = [f for (f,) in cur.fetchall()]
    inserted = sum(flags)
    updated = len(flags) - inserted
    cur.execute("""DELETE FROM places p WHERE p.city = %s AND NOT EXISTS
                   (SELECT 1 FROM stage s WHERE s.osm_type = p.osm_type AND s.osm_id = p.osm_id)""", (city,))
    deleted = cur.rowcount

    # Areas: admin polygons whose interior point lies in the city.
    cur.execute("DELETE FROM areas WHERE city = %s", (city,))
    cur.execute("CREATE TEMP TABLE stage_areas (name text, level int, osm_id bigint, wkt text) ON COMMIT DROP")
    copy(cur, "stage_areas", ["name", "level", "osm_id", "wkt"], r.areas)
    cur.execute(f"""
        INSERT INTO areas (city, name, level, osm_id, geom)
        SELECT %s, name, level, osm_id, g FROM
          (SELECT *, ST_Multi(ST_GeomFromText(wkt, 4326)) g FROM stage_areas) a
        WHERE {inside.format('ST_PointOnSurface(a.g)')}""", (city,))

    # Anchors: stations (merged by name + distance), kiez points, street clusters.
    cur.execute("DELETE FROM anchors WHERE city = %s", (city,))
    cur.execute("CREATE TEMP TABLE stage_anchors (kind text, name text, norm text, wkt text) ON COMMIT DROP")
    copy(cur, "stage_anchors", ["kind", "name", "norm", "wkt"],
         [(kind, name, nz.norm_name(name), wkt)
          for kind, feats in (("station", r.stations), ("kiez", r.kiez), ("street", r.streets))
          for name, wkt in feats])
    cur.execute("ALTER TABLE stage_anchors ADD COLUMN geom geometry")
    cur.execute("UPDATE stage_anchors SET geom = ST_GeomFromText(wkt, 4326)")
    cur.execute("UPDATE stage_anchors SET geom = ST_PointOnSurface(geom) WHERE kind <> 'street'")
    cur.execute(f"DELETE FROM stage_anchors a WHERE norm = '' OR NOT {inside.format('a.geom')}")
    gap = {"station": STATION_MERGE_M, "kiez": 0, "street": STREET_GAP_M}
    cur.execute(f"""
        INSERT INTO anchors (city, norm_name, display_name, kind, cluster, geom)
        SELECT %s, norm, (array_agg(name ORDER BY length(name), name))[1], kind,
               row_number() OVER (PARTITION BY kind, norm ORDER BY sum(ST_Length(geom::geography)) DESC,
                                  min(ST_X(ST_StartPoint(ST_Envelope(geom))))),
               CASE WHEN kind = 'street' THEN ST_LineMerge(ST_Collect(geom)) ELSE ST_Centroid(ST_Collect(geom)) END
        FROM (SELECT *, ST_ClusterDBSCAN(ST_Transform(geom, {srid}),
                        CASE kind WHEN 'station' THEN {gap['station']} WHEN 'street' THEN {gap['street']} ELSE 0 END,
                        1) OVER (PARTITION BY kind, norm) AS cid
              FROM stage_anchors) c
        GROUP BY kind, norm, cid
        HAVING kind <> 'street' OR sum(ST_Length(geom::geography)) >= {STREET_MIN_M}""", (city,))
    cur.execute("SELECT kind, count(*) FROM anchors WHERE city = %s GROUP BY kind ORDER BY kind", (city,))
    anchors = dict(cur.fetchall())
    cur.execute("SELECT level, count(*) FROM areas WHERE city = %s GROUP BY level ORDER BY level", (city,))
    areas = dict(cur.fetchall())
    conn.commit()
    return {"places": total, "inserted": inserted, "updated": updated, "unchanged": total - inserted - updated,
            "deleted": deleted, "areas": areas, "anchors": anchors}


def main(slug):
    sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_city(slug)
    pbf = download(cfg)
    t0 = time.time()
    r = Reader(cfg)
    r.apply_file(str(pbf), locations=True, idx="flex_mem")
    if r.boundary is None:
        sys.exit(f"boundary relation {cfg['boundary_relation']} not found in {pbf.name}")
    print(f"read {pbf.name} in {time.time() - t0:.0f}s: {len(r.places)} places, {len(r.stations)} stations, "
          f"{len(r.kiez)} kiez, {len(r.streets)} street ways, {len(r.areas)} admin areas")
    t0 = time.time()
    with connect() as conn:
        apply_schema(conn)
        c = load(conn, cfg, r)
        conn.execute("DELETE FROM plan_cache")   # a new data load changes answers
    print(f"loaded in {time.time() - t0:.0f}s")
    print(f"places in {cfg['name']}: {c['places']} (inserted {c['inserted']}, updated {c['updated']}, "
          f"unchanged {c['unchanged']}, deleted {c['deleted']})")
    print(f"areas by level: {c['areas']}; anchors: {c['anchors']}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "berlin")
