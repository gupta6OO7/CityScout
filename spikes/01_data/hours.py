"""opening_hours string -> 672-bit week (7 days x 96 quarter-hours), via opening-hours-py.

Strategy: evaluate the rule over a fixed reference week (Mon 00:00 .. next Mon 00:00, Berlin time,
no public/school holidays). Bit i = open at the START of quarter i. Midnight wrap, months, sunrise
etc. are handled by the parser because it evaluates real calendar time.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import opening_hours as oh

TZ = ZoneInfo("Europe/Berlin")
BERLIN = (52.52, 13.405)
SUMMER = datetime(2026, 6, 8, tzinfo=TZ)   # Mon, no holidays
WINTER = datetime(2026, 11, 30, tzinfo=TZ)  # Mon, no holidays, no DST change
Q = timedelta(minutes=15)
DAYS = "Mo Tu We Th Fr Sa Su".split()


def parse(s, coords=BERLIN):
    return oh.OpeningHours(s, timezone=TZ, country="DE", coords=coords, max_interval_days=366)


def to_week(s, start=SUMMER, coords=BERLIN):
    """Return (open_bits:int, unknown_bits:int). Raises SyntaxError if unparseable."""
    o = parse(s, coords)
    end = start + 7 * 24 * 4 * Q
    open_bits = unk_bits = 0
    for a, b, state, _comment in o.intervals(start, end):
        a, b = max(a, start), min(b, end)
        i = -(-(a - start) // Q)          # first slot whose start is >= a
        j = -(-(b - start) // Q)          # first slot whose start is >= b
        if j <= i:
            continue
        mask = ((1 << (j - i)) - 1) << i
        if state == oh.State.OPEN:
            open_bits |= mask
        elif state == oh.State.UNKNOWN:
            unk_bits |= mask
    return open_bits, unk_bits


def show(bits):
    """Readable: per day, the open ranges."""
    out = []
    for d in range(7):
        day = (bits >> (d * 96)) & ((1 << 96) - 1)
        ranges, k = [], 0
        while k < 96:
            if day >> k & 1:
                s = k
                while k < 96 and day >> k & 1:
                    k += 1
                ranges.append(f"{s//4:02}:{s%4*15:02}-{k//4:02}:{k%4*15:02}")
            else:
                k += 1
        out.append(f"{DAYS[d]} " + (",".join(ranges) or "-"))
    return " | ".join(out)


if __name__ == "__main__":
    examples = [
        "Mo-Fr 08:00-18:00",
        "Fr-Sa 18:00-02:00",
        "Mo-Su 00:00-24:00",
        "24/7",
        "Mo-Fr 07:30-19:00; Sa 09:00-16:00; Su off",
        "Tu-Su 12:00-15:00,17:30-22:30; Mo off",
        "Mo-Sa 10:00-20:00; PH off",
        "Apr-Sep Mo-Su 12:00-22:00; Oct-Mar Sa-Su 12:00-18:00",
        "Mo-Fr 17:00+",
        "Su 10:00-sunset",
        "Mo-Th 11:00-23:00; Fr-Sa 11:00-01:00; Su 12:00-22:00",
        "We 18:00-24:00; week 2-52/2 Mo 10:00-12:00",
        "Mo-Fr 09:00-17:00 \"nach Vereinbarung\"",
    ]
    for s in examples:
        for label, ref in (("Jun", SUMMER), ("Dec", WINTER)):
            o, u = to_week(s, ref)
            print(f"{s!r:60} [{label}] open : {show(o)}")
            if u:
                print(f"{'':60} [{label}] unknown: {show(u)}")


_D = r"(?:Mo|Tu|We|Th|Fr|Sa|Su|PH)"


def clean(s):
    """Light fixes for common mapper slips; only used when the raw string fails to parse."""
    import re
    s = s.replace("\n", " ")
    s = re.sub(r"\bSo\b", "Su", s)
    s = re.sub(r"\+(?=Su|Sa)", ",", s)                      # Sa+So
    s = re.sub(r"\s*-\s*", "-", s)                         # 'We - Fr', '17:00 - 02:00'
    s = re.sub(r"\s*,\s*", ",", s)
    s = re.sub(rf"({_D})(\d)", r"\1 \2", s)               # Mo-Su11:00
    s = re.sub(r"(\d{2}:\d{2}|\+),(?=" + _D + ")", r"\1; ", s)   # '...-24:00,Fr-Sa ...' -> rule break
    s = re.sub(r"(?<=\d)(\d{2})(?=\D|$)", r":\1", s) if re.search(r"\d{4}(?!-)", s) else s
    s = re.sub(r"\b(\d):(\d{2})", r"0\1:\2", s)            # 0:00 -> 00:00
    s = re.sub(r"\s+", " ", s).strip()
    return s


def to_week_lenient(s, start=SUMMER, coords=BERLIN):
    try:
        return to_week(s, start, coords), "raw"
    except Exception:
        return to_week(clean(s), start, coords), "cleaned"
