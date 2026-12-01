"""Q4 attribute coverage, Q7 text for vibe search, Q8 freshness."""
import json, random, sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
D = Path(__file__).resolve().parents[2] / "data" / "spike01"
CORE = {"cafe","restaurant","bar","pub","fast_food","biergarten","ice_cream"}
P = [p for p in (json.loads(l) for l in open(D / "places.jsonl", encoding="utf-8")) if p["cat"] in CORE]
N = len(P)
print(f"== Q4 attributes (n={N})")
for k in ["internet_access", "internet_access:fee", "wifi", "outdoor_seating", "indoor_seating", "diet:vegan", "diet:vegetarian",
          "diet:halal", "diet:gluten_free", "wheelchair", "toilets:wheelchair", "cuisine", "smoking", "takeaway", "delivery",
          "reservation", "website", "contact:website", "phone", "contact:phone", "payment:cards", "level", "check_date", "check_date:opening_hours"]:
    vals = Counter(p["tags"][k] for p in P if k in p["tags"])
    n = sum(vals.values())
    top = ", ".join(f"{v}={c}" for v, c in vals.most_common(8 if k != "cuisine" else 15))
    print(f"{k:26} {n:6} {n/N:6.1%}   {top}  [{len(vals)} distinct]")
# cuisine messiness
cu = Counter()
for p in P:
    for v in p["tags"].get("cuisine", "").split(";"):
        if v: cu[v.strip()] += 1
odd = [v for v in cu if v != v.lower() or " " in v or "," in v or "-" in v]
print(f"cuisine: {len(cu)} distinct tokens after ';' split; multi-valued: {sum(';' in p['tags'].get('cuisine','') for p in P)}")
print("  odd tokens:", odd[:25])
print("  top tokens:", cu.most_common(25))
print("  long tail (count==1):", sum(1 for v in cu.values() if v == 1))
print("vegan by cat:", {c: f"{sum(1 for p in P if p['cat']==c and p['tags'].get('diet:vegan') in ('yes','only'))}/{sum(1 for p in P if p['cat']==c)}" for c in CORE})
wifi_yes = sum(1 for p in P if p["tags"].get("internet_access") in ("wlan", "yes", "wifi") or p["tags"].get("wifi") in ("yes", "free"))
print(f"cafes with wifi positive: {sum(1 for p in P if p['cat']=='cafe' and (p['tags'].get('internet_access') in ('wlan','yes','wifi')))} / {sum(1 for p in P if p['cat']=='cafe')}; all wifi positive {wifi_yes}")

print("\n== Q7 text")
TEXTKEYS = Counter()
for p in P:
    for k in p["tags"]:
        if any(k.startswith(x) for x in ("description", "note", "fixme", "name:", "alt_name", "old_name", "brand", "operator", "official_name", "short_name", "website", "comment")):
            TEXTKEYS[k.split(":")[0] if not k.startswith("name:") else "name:*"] += 1
print("text-ish keys (count of places):", TEXTKEYS.most_common(15))
desc = [p for p in P if any(k.startswith("description") for k in p["tags"])]
print(f"with description*: {len(desc)} ({len(desc)/N:.1%}); avg len {sum(len(p['tags'].get('description','')) for p in desc)/max(1,len(desc)):.0f} chars")
print("description samples:", [p["tags"].get("description", "")[:90] for p in random.Random(1).sample(desc, 6)])
ntags = [len(p["tags"]) for p in P]
print(f"tags per place: mean {sum(ntags)/N:.1f}, median {sorted(ntags)[N//2]}")
SKIP = ("addr:", "contact:", "website", "phone", "check_date", "source", "survey", "wikidata", "ref:", "opening_hours", "email", "fax", "payment:", "operator:")
def doc(p):
    t = p["tags"]
    parts = [t.get("name", "(no name)"), p["cat"].replace("_", " ")]
    if "cuisine" in t: parts.append("cuisine: " + t["cuisine"].replace(";", ", ").replace("_", " "))
    flags = [k.replace("diet:", "") + "=" + v for k, v in t.items() if k.startswith("diet:")]
    for k in ("outdoor_seating", "internet_access", "wheelchair", "smoking", "takeaway"):
        if k in t: flags.append(f"{k}={t[k]}")
    if flags: parts.append("; ".join(flags))
    for k in ("description", "description:de", "description:en", "note"):
        if k in t: parts.append(t[k])
    if "addr:street" in t: parts.append(f"{t['addr:street']} {t.get('addr:housenumber','')}".strip())
    return " | ".join(parts)
print("5 random documents:")
for p in random.Random(7).sample(P, 5):
    print("  ", doc(p))
lens = sorted(len(doc(p)) for p in P)
print(f"doc length chars: median {lens[N//2]}, p90 {lens[int(N*.9)]}")

print("\n== Q8 freshness")
now = datetime(2026, 12, 1, tzinfo=timezone.utc)
ages = [(now - datetime.fromisoformat(p["ts"])).days / 365.25 for p in P if p["ts"]]
print(f"timestamp present: {len(ages)}/{N}")
for lo, hi in [(0, 1), (1, 3), (3, 5), (5, 100)]:
    c = sum(lo <= a < hi for a in ages); print(f"  edited {lo}-{hi}y ago: {c} ({c/len(ages):.1%})")
hp = [p for p in P if "opening_hours" in p["tags"]]
cd = sum(1 for p in hp if "check_date:opening_hours" in p["tags"] or "check_date" in p["tags"])
print(f"places with hours that also have check_date(:opening_hours): {cd}/{len(hp)}")
vs = Counter(min(p["v"], 10) for p in P); print("versions (10=10+):", sorted(vs.items()))
