import json, sys
from pathlib import Path
from hours import clean, to_week
sys.stdout.reconfigure(encoding="utf-8")
D = Path(__file__).resolve().parents[2] / "data" / "spike01"
F = json.load(open(D / "oh_failures.json", encoding="utf-8"))
ok = 0
for f in F:
    c = clean(f["oh"])
    try:
        to_week(c); ok += 1; print("FIXED ", repr(f["oh"]), "->", repr(c))
    except Exception:
        print("STILL ", repr(f["oh"]), "->", repr(c))
print(f"recovered {ok}/{len(F)}")
