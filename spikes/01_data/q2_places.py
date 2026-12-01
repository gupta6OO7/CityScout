"""Q2: food & drink place counts, node vs way vs relation."""
import json
from collections import Counter
from pathlib import Path
D = Path(__file__).resolve().parents[2] / "data" / "spike01"
P = [json.loads(l) for l in open(D / "places.jsonl", encoding="utf-8")]
c = Counter((p["cat"], p["kind"]) for p in P)
cats = sorted({p["cat"] for p in P}, key=lambda k: -sum(v for (a, _), v in c.items() if a == k))
print(f"{'category':24}{'node':>7}{'way':>7}{'rel':>5}{'total':>7}")
for k in cats:
    n, w, r = c[(k, 'node')], c[(k, 'way')], c[(k, 'relation')]
    print(f"{k:24}{n:7}{w:7}{r:5}{n+w+r:7}")
core = [p for p in P if p["cat"] in {"cafe","restaurant","bar","pub","fast_food","biergarten","ice_cream"}]
print("core total", len(core), Counter(p["kind"] for p in core))
print("all total", len(P), Counter(p["kind"] for p in P))
print("named:", sum('name' in p['tags'] for p in core), "/", len(core))
C = json.load(open(D / "counters.json", encoding="utf-8"))
print("open (unclosed) way places:", C["open_way_places"])
food_like = ["food_court","nightclub","canteen","community_centre","juice_bar","hookah_lounge","social_centre","restaurant;cafe","cafe;restaurant","internet_cafe","shisha_bar","vending_machine","marketplace","kiosk"]
print("other amenity node/way:", {k:(C['amenity_node'].get(k,0),C['amenity_way'].get(k,0)) for k in food_like})
print("shop food-ish:", {k:C['shop_food'].get(k,0) for k in ["bakery","coffee","pastry","confectionery","deli","tea","chocolate","kiosk","beverages","wine","convenience"]})
# disused / lifecycle prefixes
