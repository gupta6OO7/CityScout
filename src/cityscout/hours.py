"""OSM opening_hours -> 672-bit week (7 days x 96 quarter-hours), via opening-hours-py.

The string is evaluated over one fixed reference week (Monday 00:00 to next Monday 00:00 in the
city's timezone, chosen without holidays or a DST change). Bit d*96+q is set when the place is
open at the start of quarter-hour q on day d (Monday = 0). Midnight wrap, months and sun times are
handled by the parser because it evaluates real calendar time; only public-holiday rules are lost.
"""
import re
from datetime import timedelta

import opening_hours as oh

Q = timedelta(minutes=15)
SLOTS = 7 * 96
DAYS = "Mo Tu We Th Fr Sa Su".split()
EARLY = sum(((1 << 24) - 1) << (d * 96) for d in range(7))  # 00:00-06:00 on every day


def to_week(s, start, coords, country):
    """Return (open_bits, unknown_bits) as ints. Raises if the string doesn't parse.

    `start` is a tz-aware Monday 00:00; `coords` is (lat, lon) for sun times.
    """
    o = oh.OpeningHours(s, timezone=start.tzinfo, country=country, coords=coords, max_interval_days=366)
    end = start + SLOTS * Q
    open_bits = unk_bits = 0
    for a, b, state, _comment in o.intervals(start, end):
        a, b = max(a, start), min(b, end)
        i = -(-(a - start) // Q)  # first slot whose start is >= a
        j = -(-(b - start) // Q)  # first slot whose start is >= b
        if j <= i:
            continue
        mask = ((1 << (j - i)) - 1) << i
        if state == oh.State.OPEN:
            open_bits |= mask
        elif state == oh.State.UNKNOWN:
            unk_bits |= mask
    return open_bits, unk_bits


_D = r"(?:Mo|Tu|We|Th|Fr|Sa|Su|PH)"


def clean(s):
    """Light fixes for common mapper slips; only used when the raw string fails to parse."""
    s = s.replace("\n", " ")
    s = re.sub(r"\bSo\b", "Su", s)
    s = re.sub(r"\+(?=Su|Sa)", ",", s)                                  # Sa+So
    s = re.sub(r"\s*-\s*", "-", s)                                      # 'We - Fr', '17:00 - 02:00'
    s = re.sub(r"\s*,\s*", ",", s)
    s = re.sub(rf"({_D})(\d)", r"\1 \2", s)                             # Mo-Su11:00
    s = re.sub(r"(\d{2}:\d{2}|\+),(?=" + _D + ")", r"\1; ", s)          # '...-24:00,Fr-Sa ...' -> rule break
    s = re.sub(r"(?<=\d)(\d{2})(?=\D|$)", r":\1", s) if re.search(r"\d{4}(?!-)", s) else s
    s = re.sub(r"\b(\d):(\d{2})", r"0\1:\2", s)                          # 0:00 -> 00:00
    return re.sub(r"\s+", " ", s).strip()


def spill_fix(s, bits, start, coords, country):
    """OR each ';' rule's own 00:00-06:00 bits back in.

    Under the spec a later rule ('Su 12:00-22:00') replaces the whole day, including the spill-over
    from 'Sa 11:00-01:00'. Mappers almost always mean 'open until 01:00 Saturday night'.
    """
    rules = [r for r in s.split(";") if r.strip()]
    if len(rules) < 2:
        return bits
    for r in rules:
        try:
            bits |= to_week(r, start, coords, country)[0] & EARLY
        except Exception:
            pass
    return bits


def week_bits(raw, start, coords, country):
    """Return (open_bits or None, hours_state) for a raw opening_hours value.

    hours_state: 'ok' (some open time), 'unknown' (parsed but no time range, e.g. 'off' or a
    comment), 'unparsed' (fails even after clean()).
    """
    for s in (raw, clean(raw)):
        try:
            bits, _ = to_week(s, start, coords, country)
        except Exception:
            continue
        bits = spill_fix(s, bits, start, coords, country)
        return (bits, "ok") if bits else (None, "unknown")
    return None, "unparsed"


def to_bitstring(bits):
    """Postgres bit(672) literal: leftmost char is bit 0."""
    return "".join("1" if bits >> i & 1 else "0" for i in range(SLOTS))


def show(bits):
    """Readable: per day, the open ranges, e.g. 'Mo 08:00-18:00 | Tu - | ...'."""
    out = []
    for d in range(7):
        day = (bits >> (d * 96)) & ((1 << 96) - 1)
        ranges, k = [], 0
        while k < 96:
            if day >> k & 1:
                s = k
                while k < 96 and day >> k & 1:
                    k += 1
                ranges.append(f"{s // 4:02}:{s % 4 * 15:02}-{k // 4:02}:{k % 4 * 15:02}")
            else:
                k += 1
        out.append(f"{DAYS[d]} " + (",".join(ranges) or "-"))
    return " | ".join(out)
