"""Q3: opening_hours coverage, parse failures grouped, unexpressible constructs, seasonal diff."""
import json, re, time
from collections import Counter, defaultdict
from pathlib import Path
from hours import to_week, SUMMER, WINTER

D = Path(__file__).resolve().parents[2] / "data" / "spike01"
CORE = {"cafe","restaurant","bar","pub","fast_food","biergarten","ice_cream"}
P = [json.loads(l) for l in open(D / "places.jsonl", encoding="utf-8")]
P = [p for p in P if p["cat"] in CORE]
H = [p for p in P if "opening_hours" in p["tags"]]
print(f"core places {len(P)}, with opening_hours {len(H)} ({len(H)/len(P):.1%})")
by_cat = Counter(p["cat"] for p in P); by_cat_h = Counter(p["cat"] for p in H)
print("by cat:", {k: f"{by_cat_h[k]}/{by_cat[k]} {by_cat_h[k]/by_cat[k]:.0%}" for k in by_cat})

def classify(s):
    """Heuristic bucket for an unparseable string."""
    if re.search(r"\d\s*(Uhr|h)\b", s, re.I): return "uses 'Uhr'/'h' suffix"
    if re.search(r"[–—]", s): return "en/em dash instead of '-'"
    if re.search(r"\b\d{1,2}\.\d{2}\b", s): return "dot as time separator (10.00)"
    if re.search(r"\b(Mo|Di|Mi|Do|Fr|Sa|So)\b", s) and re.search(r"\b(Di|Mi|Do|So)\b", s): return "German weekday abbrevs (Di/Mi/Do/So)"
    if re.search(r"(Montag|Dienstag|Mittwoch|Donnerstag|Freitag|Samstag|Sonntag|geschlossen|täglich|ab |bis )", s, re.I): return "German words"
    if re.search(r"(Monday|Tuesday|Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b", s): return "English day names"
    if re.search(r"(^|[\s,;-])\d{1,2}(-|$|,|;)", s) and not re.search(r"\d:\d", s): return "hours without minutes (Mo 9-18)"
    if re.search(r"\b\d{1,2}:\d{2}\s*-\s*\d{1,2}(?!:)\b", s) or re.search(r"(?<!\d)\d:\d{2}", s): return "malformed time (1-digit hour / missing minutes)"
    if re.search(r"\d{2}:\d{2}\s+\d{2}:\d{2}", s): return "missing '-' between times"
    if re.search(r"\b(Mo|Tu|We|Th|Fr|Sa|Su)\s*\d", s) is None and re.search(r"\d{2}:\d{2}", s) and re.search(r"[A-Z][a-z]\s*-\s*[A-Z][a-z]\s*:", s): return "colon after day range (Mo-Fr: 9:00)"
    if re.search(r"[A-Z][a-z]\s*:\s*\d", s): return "colon after day range (Mo-Fr: 9:00)"
    if ";" not in s and re.search(r"\d\s+[A-Z][a-z]", s) and "," not in s: return "rules not separated by ';'"
    if re.search(r"(off|closed)", s) and re.search(r"\(|\)", s): return "brackets / free text"
    if re.search(r"[a-z]{4,}", s): return "free text"
    return "other"

ok, fail = [], []
groups = defaultdict(list)
t0 = time.time()
for p in H:
    s = p["tags"]["opening_hours"]
    try:
        o, u = to_week(s, SUMMER, (p["lonlat"][1], p["lonlat"][0]))
        ok.append((p, s, o, u))
    except Exception as e:
        fail.append((p, s, e))
        groups[classify(s)].append(s)
print(f"parsed {len(ok)} ({len(ok)/len(H):.1%}), failed {len(fail)} in {time.time()-t0:.1f}s")
print("error types:", Counter(type(e).__name__ for *_, e in fail))
print("\nFailure groups:")
for g, ss in sorted(groups.items(), key=lambda kv: -len(kv[1])):
    print(f"  {len(ss):4}  {g:48} e.g. {ss[0]!r}")
other = groups.get("other", []) + groups.get("free text", [])
print("\n  sample of 'other'/'free text':", [x for x in other[:12]])

# constructs a weekly bitset can't express natively
pats = {"PH": r"\bPH\b", "SH": r"\bSH\b",
        "months/dates": r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b|\b20\d\d\b",
        "sunrise/sunset/dusk/dawn": r"sunrise|sunset|dusk|dawn", "week N": r"\bweek\b",
        "open end '+'": r"\d\+", "comment \"...\"": r'"', "unknown": r"\bunknown\b", "easter": r"easter"}
print("\nConstructs among PARSED strings:")
for k, rx in pats.items():
    n = sum(1 for _, s, *_ in ok if re.search(rx, s))
    print(f"  {k:28} {n:5} ({n/len(ok):.1%})")
nonweek = [x for x in ok if re.search(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b|\b20\d\d\b|sunrise|sunset|dusk|dawn|\bweek\b|\bSH\b|easter", x[1])]
print(f"  any of months/dates/sun/week/SH/easter: {len(nonweek)} ({len(nonweek)/len(ok):.1%})")

# results quality
empty = sum(1 for _, _, o, _ in ok if o == 0)
unk = sum(1 for _, _, _, u in ok if u)
full = sum(1 for _, _, o, _ in ok if o == (1 << 672) - 1)
print(f"\nall-closed week (Jun): {empty}, has unknown slots: {unk}, 24/7: {full}")
diff = []
for p, s, o, u in ok:
    o2, _ = to_week(s, WINTER, (p["lonlat"][1], p["lonlat"][0]))
    if o2 != o:
        diff.append(s)
print(f"Jun vs Dec week differ: {len(diff)} ({len(diff)/len(ok):.1%}); e.g. {diff[:4]}")
# Sunday override of Saturday spill (the spec quirk)
spill = [s for _, s, *_ in ok if re.search(r"Sa[^;]*\d{2}:\d{2}-0[0-6]:\d{2}", s) and re.search(r";\s*Su\b", s)]
print(f"Sat-past-midnight followed by own Su rule (spill gets overridden): {len(spill)}; e.g. {spill[:2]}")
json.dump([{"id": p["id"], "oh": s, "err": str(e)[:200]} for p, s, e in fail], open(D / "oh_failures.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
