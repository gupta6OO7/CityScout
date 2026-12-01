"""Generate evals/generated.jsonl: query plans whose correct answers follow from the data.

uv run python -m cityscout.testset berlin

Relevance is computed here in Python from raw columns, independently of retrieve()'s SQL.
Three kinds: filters (no soft text), cuisine (soft text from the handwritten synonyms below),
name (a place's name, partial or with a typo, plus its neighborhood).
"""
import json
import random
import re
import sys
from collections import defaultdict

from . import db
from .plan import ATTRS, DAYS, KIND_ORDER, OpenAt

SEED = 42
OUT = db.ROOT / "evals" / "generated.jsonl"
N_FILTERS, N_CUISINE, N_NAME = 100, 150, 50

# target -> (cuisine tags that count as relevant, phrasings: tag word, English dish, German word)
CUISINES = {
    "italian":     ({"italian", "italian_pizza"}, ["italian", "risotto", "Italiener"]),
    "pizza":       ({"pizza", "italian_pizza"}, ["pizza", "margherita", "Pizzeria"]),
    "kebab":       ({"kebab"}, ["kebab", "döner", "Dönerbude"]),
    "vietnamese":  ({"vietnamese"}, ["vietnamese", "pho", "bánh mì", "vietnamesisch"]),
    "burger":      ({"burger"}, ["burger", "cheeseburger", "Burgerladen"]),
    "sushi":       ({"sushi"}, ["sushi", "maki rolls", "Sushibar"]),
    "japanese":    ({"japanese", "sushi", "ramen"}, ["japanese", "udon", "japanisches Essen"]),
    "ramen":       ({"ramen"}, ["ramen", "tonkotsu", "Ramen-Bar"]),
    "indian":      ({"indian"}, ["indian", "chicken tikka masala", "indisches Restaurant"]),
    "chinese":     ({"chinese"}, ["chinese", "dim sum", "chinesisch"]),
    "thai":        ({"thai"}, ["thai", "pad thai", "thailändisch"]),
    "korean":      ({"korean"}, ["korean", "bibimbap", "koreanisch"]),
    "greek":       ({"greek"}, ["greek", "gyros", "griechisch"]),
    "turkish":     ({"turkish"}, ["turkish", "lahmacun", "türkisch"]),
    "mexican":     ({"mexican"}, ["mexican", "tacos", "mexikanisch"]),
    "german":      ({"german", "regional"}, ["german", "schnitzel", "deutsche Küche"]),
    "french":      ({"french"}, ["french", "croque monsieur", "französisch"]),
    "spanish":     ({"spanish", "tapas"}, ["spanish", "paella", "spanisch"]),
    "lebanese":    ({"lebanese", "arab", "syrian"}, ["lebanese", "hummus", "libanesisch"]),
    "falafel":     ({"falafel"}, ["falafel", "falafel wrap", "Falafel-Imbiss"]),
    "breakfast":   ({"breakfast", "brunch"}, ["breakfast", "brunch", "Frühstück"]),
    "cake":        ({"cake", "pastry", "dessert"}, ["cake", "cheesecake", "Kuchen"]),
    "ice_cream":   ({"ice_cream"}, ["ice cream", "gelato", "Eisdiele"]),
    "sandwich":    ({"sandwich"}, ["sandwich", "club sandwich", "belegte Brötchen"]),
    "chicken":     ({"chicken"}, ["chicken", "fried chicken", "Hähnchen"]),
    "sausage":     ({"sausage"}, ["sausage", "currywurst", "Wurst"]),
    "steak_house": ({"steak_house"}, ["steakhouse", "rib eye steak", "Steakhaus"]),
    "bubble_tea":  ({"bubble_tea"}, ["bubble tea", "boba", "Bubble-Tea-Laden"]),
    "seafood":     ({"seafood", "fish"}, ["seafood", "grilled fish", "Fischrestaurant"]),
    "georgian":    ({"georgian"}, ["georgian", "khachapuri", "georgisch"]),
    "african":     ({"african", "sudanese", "ethiopian", "eritrean"}, ["african", "injera", "afrikanisch"]),
    "mediterranean": ({"mediterranean"}, ["mediterranean", "mezze", "mediterran"]),
}
FILTER_CATS = ["cafe", "restaurant", "bar", "pub", "fast_food", "bakery", "ice_cream", "biergarten"]
GENERIC = {"cafe", "café", "restaurant", "bar", "pub", "imbiss", "bistro", "pizzeria", "bäckerei", "eis",
           "berlin", "the", "und", "and", "der", "die", "das", "zum", "zur", "kaffee", "coffee", "grill",
           "döner", "kebab", "sushi", "asia", "pizza", "eiscafé", "backshop", "café", "bakery", "kiosk"}


def load(conn, city):
    places = {}
    for r in conn.execute(
            f"""SELECT p.osm_type || p.osm_id, p.name, p.category, p.cuisine, p.hours_state,
                       p.open_bits::text, {', '.join('p.' + a for a in ATTRS)}, nb.name
                FROM places p
                LEFT JOIN LATERAL (SELECT name FROM areas a WHERE a.city = p.city AND a.level = 10
                                   AND ST_Covers(a.geom, p.geom) LIMIT 1) nb ON true
                WHERE p.city = %s""", (city,)):
        places[r[0]] = dict(name=r[1], cat=r[2], cuisine=set(r[3]), hours=r[4], bits=r[5],
                            attrs=dict(zip(ATTRS, r[6:11])), nb=r[11])
    # Unambiguous station / kiez anchors: top kind for their name, and a single cluster of it.
    by_norm = defaultdict(list)
    for aid, norm, disp, kind in conn.execute(
            "SELECT id, norm_name, display_name, kind FROM anchors WHERE city = %s", (city,)):
        by_norm[norm].append((aid, disp, kind))
    anchors = []
    for rows in by_norm.values():
        best = min(KIND_ORDER.index(k) for _, _, k in rows)
        top = [r for r in rows if KIND_ORDER.index(r[2]) == best]
        if len(top) == 1 and top[0][2] in ("station", "kiez"):
            anchors.append(top[0])
    return places, anchors


def near_sets(conn, anchors, radii):
    """{(anchor_id, radius): set of place ids}."""
    out = defaultdict(set)
    ids = [a[0] for a in anchors]
    for r in radii:
        for aid, pid in conn.execute(
                """SELECT a.id, p.osm_type || p.osm_id FROM anchors a JOIN places p
                   ON p.city = a.city AND ST_DWithin(p.geom::geography, a.geom::geography, %s)
                   WHERE a.id = ANY(%s)""", (r, ids)):
            out[(aid, r)].add(pid)
    return out


def passes(p, plan, confirmed):
    """Hard filters. confirmed=True: hours and attributes must be known yes (relevance);
    confirmed=False: only exclude confirmed closed / 'no' (the candidate set retrieve() sees)."""
    if plan.get("categories") and p["cat"] not in plan["categories"]:
        return False
    if plan.get("open_at"):
        i = OpenAt(**plan["open_at"]).bit()
        if p["hours"] == "ok":
            if p["bits"][i] != "1":
                return False
        elif confirmed:
            return False
    for a in plan.get("must_have", []):
        v = p["attrs"][a]
        if v == "no" or (confirmed and v != "yes"):
            return False
    return True


def random_time(rng, cat):
    lo, hi = {"bar": (17, 23), "pub": (17, 23), "nightclub": (21, 23), "cafe": (8, 18),
              "bakery": (7, 17), "biergarten": (12, 21)}.get(cat, (11, 21))
    return {"day": rng.choice(DAYS), "time": f"{rng.randint(lo, hi):02}:{rng.choice([0, 15, 30, 45]):02}"}


def typo(rng, word):
    i = rng.randrange(1, len(word) - 1)
    op = rng.choice(["drop", "swap", "double"])
    if op == "drop":
        return word[:i] + word[i + 1:]
    if op == "swap":
        return word[:i] + word[i + 1] + word[i] + word[i + 2:]
    return word[:i] + word[i] + word[i:]


def generate(conn, city):
    rng = random.Random(SEED)
    places, anchors = load(conn, city)
    anchors.sort()
    radii = (500, 800, 1000)
    near = near_sets(conn, anchors, radii)
    by_nb = defaultdict(set)
    for pid, p in places.items():
        if p["nb"]:
            by_nb[p["nb"]].add(pid)
    nbs = sorted(by_nb)

    def random_geo():
        if rng.random() < 0.5:
            nb = rng.choice(nbs)
            return {"area": nb}, by_nb[nb]
        aid, disp, _ = rng.choice(anchors)
        r = rng.choice(radii)
        return {"near": disp, "radius_m": r}, near[(aid, r)]

    items = []
    # --- filters
    while sum(i["kind"] == "filters" for i in items) < N_FILTERS:
        where, pool = random_geo()
        cats = [rng.choice(FILTER_CATS)] + ([rng.choice(FILTER_CATS)] if rng.random() < 0.2 else [])
        cats = sorted(set(cats))
        plan = {"where": where, "categories": cats, "open_at": random_time(rng, cats[0]),
                "must_have": rng.sample(ATTRS, rng.choice([0, 0, 1, 1, 2]))}
        rel = [pid for pid in pool if passes(places[pid], plan, True)]
        if rel:
            items.append({"kind": "filters", "plan": plan, "relevant": sorted(rel)})

    # --- cuisine: cycle through (cuisine, phrasing) pairs so all are covered evenly
    pairs = [(c, ph) for c, (_, phs) in CUISINES.items() for ph in phs]
    rng.shuffle(pairs)
    tries = 0
    while sum(i["kind"] == "cuisine" for i in items) < N_CUISINE:
        target, phrase = pairs[len([i for i in items if i["kind"] == "cuisine"]) % len(pairs)]
        tags = CUISINES[target][0]
        where, pool = random_geo()
        plan = {"where": where, "soft": phrase}
        if rng.random() < 0.3:
            plan["categories"] = ["restaurant", "fast_food"] if target not in ("cake", "ice_cream", "bubble_tea") else ["cafe", "ice_cream", "bakery"]
        if rng.random() < 0.3:
            plan["open_at"] = random_time(rng, "restaurant")
        if rng.random() < 0.3:
            plan["must_have"] = [rng.choice(ATTRS)]
        cands = [pid for pid in pool if passes(places[pid], plan, False)]
        # Relevant = has the cuisine and isn't excluded; 'confirmed' = also every filter known yes.
        rel = [pid for pid in cands if places[pid]["cuisine"] & tags]
        conf = [pid for pid in rel if passes(places[pid], plan, True)]
        tries += 1
        if rel and len(cands) >= 20 and len(cands) >= 3 * len(rel):   # ranking must matter
            items.append({"kind": "cuisine", "target": target, "plan": plan, "relevant": sorted(rel),
                          "confirmed": sorted(conf)})
        if tries > 200_000:
            raise RuntimeError("cannot generate cuisine queries")

    # --- name: unique name in its neighborhood; partial (a distinctive word) or a one-letter typo
    named = sorted(pid for pid, p in places.items() if p["name"] and len(p["name"]) >= 5 and p["nb"])
    while sum(i["kind"] == "name" for i in items) < N_NAME:
        pid = rng.choice(named)
        p = places[pid]
        others = [places[o]["name"].lower() for o in by_nb[p["nb"]] if o != pid and places[o]["name"]]
        if p["name"].lower() in others:
            continue
        words = [w for w in re.findall(r"[\w'&.-]+", p["name"]) if w.lower().strip(".") not in GENERIC]
        long_words = [w for w in words if len(w) >= 5]
        if len(words) >= 2 and rng.random() < 0.5:
            w = rng.choice([w for w in words if len(w) >= 4] or [None])
            if not w or any(w.lower() in o for o in others):
                continue
            soft, how = w, "partial"
        elif long_words:
            w = rng.choice(long_words)
            soft, how = p["name"].replace(w, typo(rng, w), 1), "typo"
        else:
            continue
        items.append({"kind": "name", "how": how, "name": p["name"],
                      "plan": {"where": {"area": p["nb"]}, "soft": soft}, "relevant": [pid]})

    for n, it in enumerate(items):
        it["id"] = n
    return items


if __name__ == "__main__":
    slug = sys.argv[1] if len(sys.argv) > 1 else "berlin"
    with db.connect() as conn:
        items = generate(conn, db.load_city(slug)["slug"])
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="\n") as f:
        for it in items:
            f.write(json.dumps({"id": it.pop("id"), **it}, ensure_ascii=False) + "\n")
    print(f"wrote {len(items)} queries to {OUT}")
