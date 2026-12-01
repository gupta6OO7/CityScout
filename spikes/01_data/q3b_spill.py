"""Q3b: list all failures; measure after-midnight spill lost to a later same-day rule; look at all-closed weeks."""
import json, re, sys
from pathlib import Path
from hours import to_week, SUMMER, show
sys.stdout.reconfigure(encoding="utf-8")
D = Path(__file__).resolve().parents[2] / "data" / "spike01"
for f in json.load(open(D / "oh_failures.json", encoding="utf-8")):
    print("FAIL", repr(f["oh"]))
CORE = {"cafe","restaurant","bar","pub","fast_food","biergarten","ice_cream"}
P = [json.loads(l) for l in open(D / "places.jsonl", encoding="utf-8")]
H = [p["tags"]["opening_hours"] for p in P if p["cat"] in CORE and "opening_hours" in p["tags"]]
EARLY = 0
for d in range(7):
    EARLY |= ((1 << 24) - 1) << (d * 96)   # 00:00-06:00 every day
lost, examples, closed = 0, [], []
for s in H:
    try:
        full, _ = to_week(s)
    except Exception:
        continue
    if full == 0:
        closed.append(s)
    rules = [r for r in s.split(";") if r.strip()]
    if len(rules) < 2:
        continue
    union = 0
    for r in rules:
        try:
            union |= to_week(r)[0]
        except Exception:
            pass
    missing = union & EARLY & ~full
    if missing:
        lost += 1
        if len(examples) < 3:
            examples.append((s, show(missing)))
print(f"\nstrings losing after-midnight spill to a later rule: {lost} / {len(H)} ({lost/len(H):.1%})")
for s, m in examples:
    print("  ", s, "\n     lost:", m)
print(f"\nall-closed in reference week: {len(closed)}; e.g.", closed[:10])
