"""Spike 1: one pass over the Berlin PBF with pyosmium, dump what we need as JSON lines.

Run: .venv/Scripts/python extract.py
Writes data/spike01/{places,areas,anchors,streets}.jsonl and counters.json
"""
import json
import math
import time
from collections import Counter
from pathlib import Path

import osmium

ROOT = Path(__file__).resolve().parents[2]
PBF = ROOT / "data" / "berlin-latest.osm.pbf"
OUT = ROOT / "data" / "spike01"
OUT.mkdir(parents=True, exist_ok=True)

CORE = {"cafe", "restaurant", "bar", "pub", "fast_food", "biergarten", "ice_cream"}
EXTRA_AMENITY = {"food_court", "nightclub"}
EXTRA_SHOP = {"bakery", "coffee", "pastry", "confectionery", "deli", "tea", "chocolate"}
ANCHOR_KEYS = {
    "railway": {"station", "halt", "stop", "tram_stop", "subway_entrance"},
    "public_transport": {"station", "stop_position", "platform", "stop_area"},
    "highway": {"bus_stop"},
}


def tags_of(o):
    return {t.k: t.v for t in o.tags}


def ts(o):
    return o.timestamp.isoformat() if o.timestamp else None


def place_category(tags):
    a, s = tags.get("amenity"), tags.get("shop")
    if a in CORE or a in EXTRA_AMENITY:
        return a
    if s in EXTRA_SHOP:
        return "shop=" + s
    return None


def is_anchor(tags):
    return any(tags.get(k) in v for k, v in ANCHOR_KEYS.items())


def hav(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[1], a[0], b[1], b[0]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


class H(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.f = {n: open(OUT / f"{n}.jsonl", "w", encoding="utf-8") for n in ("places", "areas", "anchors", "streets")}
        self.c = {k: Counter() for k in ("amenity_node", "amenity_way", "amenity_rel", "shop_food", "highway_named", "boundary_admin")}
        self.open_way_places = 0

    def w(self, name, rec):
        self.f[name].write(json.dumps(rec, ensure_ascii=False) + "\n")

    def node(self, n):
        if not n.tags:
            return
        t = tags_of(n)
        if "amenity" in t:
            self.c["amenity_node"][t["amenity"]] += 1
        if "shop" in t:
            self.c["shop_food"][t["shop"]] += 1
        loc = [n.location.lon, n.location.lat]
        cat = place_category(t)
        if cat:
            self.w("places", {"id": f"n{n.id}", "kind": "node", "cat": cat, "lonlat": loc, "ts": ts(n), "v": n.version, "tags": t})
        if is_anchor(t) and "name" in t:
            self.w("anchors", {"id": f"n{n.id}", "kind": "node", "lonlat": loc, "tags": t})
        if "place" in t and "name" in t:
            self.w("areas", {"id": f"n{n.id}", "kind": "place_node", "lonlat": loc, "tags": t})

    def way(self, w):
        t = tags_of(w)
        if "amenity" in t:
            self.c["amenity_way"][t["amenity"]] += 1
            if not w.is_closed() and place_category(t):
                self.open_way_places += 1
        if "highway" in t and "name" in t:
            self.c["highway_named"][t["highway"]] += 1
            pts = [(nd.lon, nd.lat) for nd in w.nodes if nd.location.valid()]
            if pts:
                length = sum(hav(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
                mid = pts[len(pts) // 2]
                self.w("streets", {"id": f"w{w.id}", "name": t["name"], "highway": t["highway"],
                                   "mid": mid, "len_m": round(length), "tags": {k: t[k] for k in t if k in ("postal_code", "name:de", "alt_name", "old_name", "short_name")}})

    def relation(self, r):
        t = tags_of(r)
        if "amenity" in t:
            self.c["amenity_rel"][t["amenity"]] += 1
        if t.get("boundary") == "administrative":
            self.c["boundary_admin"][t.get("admin_level")] += 1

    def area(self, a):
        t = tags_of(a)
        kind = "way" if a.from_way() else "relation"
        oid = ("w" if a.from_way() else "r") + str(a.orig_id())
        cat = place_category(t)
        need = cat or (is_anchor(t) and "name" in t) or t.get("boundary") == "administrative" or ("place" in t and "name" in t)
        if not need:
            return
        rings = list(a.outer_rings())
        if not rings:
            return
        ring = [(nd.lon, nd.lat) for nd in rings[0]]
        c = [sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)]
        if cat:
            self.w("places", {"id": oid, "kind": kind, "cat": cat, "lonlat": c, "ts": ts(a), "v": a.version, "tags": t})
        if is_anchor(t) and "name" in t:
            self.w("anchors", {"id": oid, "kind": kind, "lonlat": c, "tags": t})
        if t.get("boundary") == "administrative" or ("place" in t and "name" in t):
            xs, ys = [p[0] for p in ring], [p[1] for p in ring]
            self.w("areas", {"id": oid, "kind": kind, "lonlat": c, "n_outer": len(rings), "ring_pts": len(ring),
                             "bbox": [min(xs), min(ys), max(xs), max(ys)], "tags": t})


t0 = time.time()
h = H()
h.apply_file(str(PBF), locations=True, idx="flex_mem")
for f in h.f.values():
    f.close()
json.dump({k: dict(v.most_common()) for k, v in h.c.items()} | {"open_way_places": h.open_way_places},
          open(OUT / "counters.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"done in {time.time() - t0:.0f}s")
for n in h.f:
    print(n, sum(1 for _ in open(OUT / f"{n}.jsonl", encoding="utf-8")))
