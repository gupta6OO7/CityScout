"""Turn raw OSM tags into clean columns: names, yes/no/unknown attributes, cuisine, address, freshness."""
import re
from datetime import date


def norm_name(s):
    """Normalize a station/street/kiez name for matching: 'S+U Warschauer Str.' -> 'warschauer strasse'."""
    s = s.lower().replace("ß", "ss")
    s = re.sub(r"^(s\+u|s|u)\s+", "", s)            # transit prefixes
    s = re.sub(r"\s*[(\[].*?[)\]]", "", s)           # '(Berlin)', '[U2]'
    s = re.sub(r"str\b\.?", "strasse", s)            # 'Str.', 'Hauptstr'
    return re.sub(r"[\W_]+", " ", s).strip()


def _first(v):
    return v.split(";")[0].strip().lower() if v else None


def wifi(t):
    v = _first(t.get("internet_access"))
    if v is None:
        v = _first(t.get("wifi"))
    if v is None:
        return "unknown"
    if v.startswith("wlan") or v in ("yes", "wifi"):
        return "yes"
    return "no" if v == "no" else "unknown"


def outdoor_seating(t):
    v = _first(t.get("outdoor_seating"))
    if v is None:
        return "unknown"
    return "no" if v == "no" else "yes"   # yes, terrace, sidewalk, garden, ... all mean yes


def diet(t, key):
    v = _first(t.get(f"diet:{key}"))
    if v in ("yes", "only", "limited"):
        return "yes"
    return "no" if v == "no" else "unknown"


def wheelchair(t):
    v = _first(t.get("wheelchair"))
    return v if v in ("yes", "no") else "unknown"   # 'limited' -> unknown: ranks after yes, not excluded


def cuisine(t):
    out = []
    for tok in re.split(r"[;,]", t.get("cuisine", "")):
        tok = re.sub(r"\s+", "_", tok.strip().lower())
        if tok and len(tok) <= 25 and tok not in out:
            out.append(tok)
    return out


def address(t):
    street = " ".join(x for x in (t.get("addr:street"), t.get("addr:housenumber")) if x)
    return ", ".join(x for x in (street, t.get("addr:postcode")) if x) or None


def parse_date(v):
    """'2023-05-12' or '2023-05' -> date; anything else -> None."""
    m = re.match(r"^\s*(\d{4})-(\d{2})(?:-(\d{2}))?", v or "")
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3] or 1))
    except ValueError:
        return None


def fresh_date(t, edited):
    """check_date:opening_hours -> check_date -> element edit date."""
    return parse_date(t.get("check_date:opening_hours")) or parse_date(t.get("check_date")) or edited
