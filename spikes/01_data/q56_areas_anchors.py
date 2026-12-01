"""Q5 neighborhoods, Q6 stations/stops and streets."""
import json, math, re, sys
from collections import Counter, defaultdict
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
D = Path(__file__).resolve().parents[2] / "data" / "spike01"
A = [json.loads(l) for l in open(D / "areas.jsonl", encoding="utf-8")]
C = json.load(open(D / "counters.json", encoding="utf-8"))

def dist(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[1], a[0], b[1], b[0]))
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 2*6371000*math.asin(math.sqrt(h))

print("== Q5 areas")
print("admin boundary relations by admin_level:", C["boundary_admin"])
adm = [a for a in A if a["tags"].get("boundary") == "administrative"]
print("assembled admin polygons by level:", Counter(a["tags"].get("admin_level") for a in adm))
for lvl in ("9", "10"):
    names = sorted(a["tags"].get("name") for a in adm if a["tags"].get("admin_level") == lvl)
    print(f" level {lvl} ({len(names)}):", names if lvl == "9" else names[:12] + ["..."])
for q in ("Kreuzberg", "Neukölln", "Friedrichshain", "Mitte", "Prenzlauer Berg", "Schöneberg", "Wedding"):
    hits = [(a["kind"], a["tags"].get("admin_level") or "place=" + a["tags"].get("place", "?"), a["tags"]["name"], a["id"]) for a in A
            if a["tags"].get("name") == q or q in a["tags"].get("name", "").split("-")]
    print(f"  {q!r}: {hits}")
pl = Counter((a["kind"], a["tags"].get("place")) for a in A if "place" in a["tags"])
print("place=* features:", pl.most_common(12))
print("place=quarter/neighbourhood names sample:", [a["tags"]["name"] for a in A if a["tags"].get("place") in ("quarter", "neighbourhood")][:20])
lvl10 = {a["tags"]["name"] for a in adm if a["tags"].get("admin_level") == "10"}
lvl9 = {a["tags"]["name"] for a in adm if a["tags"].get("admin_level") == "9"}
print("same name at 9 and 10:", sorted(lvl9 & lvl10))
dup10 = [n for n, c in Counter(a["tags"]["name"] for a in adm if a["tags"].get("admin_level") == "10").items() if c > 1]
print("duplicate level-10 names:", dup10)

print("\n== Q6 stations/stops")
N = [json.loads(l) for l in open(D / "anchors.jsonl", encoding="utf-8")]
def typ(t):
    for k in ("railway", "public_transport", "highway"):
        if k in t: return f"{k}={t[k]}"
print("named anchors by first tag:", Counter(typ(a["tags"]) for a in N).most_common(12))
stations = [a for a in N if a["tags"].get("railway") in ("station", "halt") or a["tags"].get("public_transport") == "station"]
print(f"stations (railway=station/halt or PT=station): {len(stations)}; distinct names {len({a['tags']['name'] for a in stations})}")
print("station kinds:", Counter((a["tags"].get("station") or a["tags"].get("subway") and "subway" or a["tags"].get("railway"), a["kind"]) for a in stations).most_common(10))
def norm(s):
    s = s.lower().replace("ß", "ss")
    s = re.sub(r"\bstr\.?(?=\s|$)", "strasse", s); s = re.sub(r"str\.?$", "strasse", s); s = re.sub(r"str\.(?=\s|$)", "strasse", s)
    s = re.sub(r"^(s\+u|s|u)\s+", "", s); s = re.sub(r"\s*\((berlin|bln)\)", "", s)
    s = re.sub(r"\s*\[.*?\]", "", s)
    return re.sub(r"[^a-z0-9äöü]+", " ", s).strip()
for q in ("Warschauer Str.", "Alexanderplatz", "Hermannplatz", "Kottbusser Tor"):
    hits = [a for a in N if norm(a["tags"]["name"]) == norm(q)]
    c = Counter(typ(a["tags"]) for a in hits)
    sts = [a for a in hits if a in stations]
    pts = [a["lonlat"] for a in hits]
    spread = max((dist(p, r) for p in pts for r in pts), default=0)
    print(f"  {q!r} -> {len(hits)} features, max spread {spread:.0f} m; {dict(c)}")
    for s in sts:
        print(f"      station {s['id']} {s['tags']['name']!r} station={s['tags'].get('station')} subway={s['tags'].get('subway')} light_rail={s['tags'].get('light_rail')} tram={s['tags'].get('tram')}")
names_all = Counter(norm(a["tags"]["name"]) for a in N)
print("raw name variants for warschauer:", Counter(a["tags"]["name"] for a in N if "warschauer" in a["tags"]["name"].lower()).most_common(8))
# stop_area relations? we did not extract relations as anchors; count via counters not possible -> note
far = defaultdict(list)
for a in stations:
    far[norm(a["tags"]["name"])].append(a["lonlat"])
clash = {n: round(max(dist(p, r) for p in v for r in v)) for n, v in far.items() if len(v) > 1 and max(dist(p, r) for p in v for r in v) > 1500}
print(f"station names whose features are >1.5 km apart (true clashes): {len(clash)}", list(clash.items())[:8])

print("\n== Q6 streets")
S = [json.loads(l) for l in open(D / "streets.jsonl", encoding="utf-8")]
print("named highway ways:", len(S), "by type:", Counter(s["highway"] for s in S).most_common(10))
road = {"residential","primary","secondary","tertiary","unclassified","living_street","pedestrian","trunk","primary_link","secondary_link","tertiary_link","service","motorway","trunk_link","motorway_link"}
R = [s for s in S if s["highway"] in road]
by = defaultdict(list)
for s in R: by[s["name"]].append(s)
print(f"road ways {len(R)}, distinct names {len(by)}, avg ways/name {len(R)/len(by):.1f}")
w = by.get("Warschauer Straße", [])
print(f"'Warschauer Straße': {len(w)} ways, total {sum(s['len_m'] for s in w)} m, postal codes {Counter(s['tags'].get('postal_code') for s in w)}")
print("name contains 'Str.' abbreviation:", sum(1 for n in by if re.search(r"Str\.", n)), [n for n in by if re.search(r"Str\.", n)][:5])
print("norm('Warschauer Str.') == norm('Warschauer Straße'):", norm("Warschauer Str.") == norm("Warschauer Straße"))
# clustering same-name ways into components by 300 m chaining on midpoints
def clusters(ways, gap=400):
    pts = [s["mid"] for s in ways]; n = len(pts); seen = [False]*n; out = []
    for i in range(n):
        if seen[i]: continue
        stack, comp = [i], []
        seen[i] = True
        while stack:
            k = stack.pop(); comp.append(k)
            for j in range(n):
                if not seen[j] and dist(pts[k], pts[j]) < gap + ways[k]["len_m"]/2 + ways[j]["len_m"]/2:
                    seen[j] = True; stack.append(j)
        out.append(comp)
    return out
multi = {}
for name, ways in by.items():
    if len(ways) > 400: continue
    cl = clusters(ways)
    if len(cl) > 1: multi[name] = len(cl)
print(f"street names with >1 separate cluster (likely different streets): {len(multi)} of {len(by)} ({len(multi)/len(by):.1%})")
print("  e.g.", sorted(multi.items(), key=lambda kv: -kv[1])[:12])
for n in ("Hauptstraße", "Bahnhofstraße", "Dorfstraße", "Berliner Straße", "Karl-Marx-Straße"):
    if n in by: print(f"  {n}: {len(by[n])} ways -> {len(clusters(by[n]))} clusters")
