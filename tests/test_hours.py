"""to_week / week_bits on the spike's hand-checked examples (reference week Mon 2026-06-08, Berlin)."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from cityscout.hours import clean, show, to_bitstring, week_bits

TZ = ZoneInfo("Europe/Berlin")
SUMMER = datetime(2026, 6, 8, tzinfo=TZ)
WINTER = datetime(2026, 11, 30, tzinfo=TZ)
BERLIN = (52.52, 13.405)


def week(s, start=SUMMER):
    bits, state = week_bits(s, start, BERLIN, "DE")
    return show(bits) if bits else state


@pytest.mark.parametrize("s, expected", [
    ("Mo-Fr 08:00-18:00",
     "Mo 08:00-18:00 | Tu 08:00-18:00 | We 08:00-18:00 | Th 08:00-18:00 | Fr 08:00-18:00 | Sa - | Su -"),
    # crosses midnight: Saturday night spills into Sunday morning
    ("Fr-Sa 18:00-02:00",
     "Mo - | Tu - | We - | Th - | Fr 18:00-24:00 | Sa 00:00-02:00,18:00-24:00 | Su 00:00-02:00"),
    ("Mo-Fr 07:30-19:00; Sa 09:00-16:00; Su off",
     "Mo 07:30-19:00 | Tu 07:30-19:00 | We 07:30-19:00 | Th 07:30-19:00 | Fr 07:30-19:00 | Sa 09:00-16:00 | Su -"),
    ("Tu-Su 12:00-15:00,17:30-22:30; Mo off",
     "Mo - | " + " | ".join(f"{d} 12:00-15:00,17:30-22:30" for d in "Tu We Th Fr Sa Su".split())),
    ("Mo-Sa 10:00-20:00; PH off",
     " | ".join(f"{d} 10:00-20:00" for d in "Mo Tu We Th Fr Sa".split()) + " | Su -"),
    # open end -> open until midnight
    ("Mo-Fr 17:00+",
     " | ".join(f"{d} 17:00-24:00" for d in "Mo Tu We Th Fr".split()) + " | Sa - | Su -"),
    # after-midnight fix: the later 'Su' rule must not wipe Saturday night's 00:00-01:00 spill
    ("Mo-Th 11:00-23:00; Fr-Sa 11:00-01:00; Su 12:00-22:00",
     " | ".join(f"{d} 11:00-23:00" for d in "Mo Tu We Th".split())
     + " | Fr 11:00-24:00 | Sa 00:00-01:00,11:00-24:00 | Su 00:00-01:00,12:00-22:00"),
])
def test_examples(s, expected):
    assert week(s) == expected


def test_always_open():
    assert week("24/7") == week("Mo-Su 00:00-24:00") == show((1 << 672) - 1)


def test_seasonal_rules_follow_reference_week():
    s = "Apr-Sep Mo-Su 12:00-22:00; Oct-Mar Sa-Su 12:00-18:00"
    assert week(s, SUMMER) == " | ".join(f"{d} 12:00-22:00" for d in "Mo Tu We Th Fr Sa Su".split())
    assert week(s, WINTER) == "Mo - | Tu - | We - | Th - | Fr - | Sa 12:00-18:00 | Su 12:00-18:00"


def test_states():
    assert week("off") == "unknown"            # no time range: unknown, not closed
    assert week("Mo off") == "unknown"
    assert week("bis auf Weiteres geschlossen") == "unparsed"


def test_clean_rescues_common_slips():
    assert clean("Mo-Su11:00-24:00") == "Mo-Su 11:00-24:00"
    assert week("Tu - Th 17:00 - 02:00; Fr, Sa 17:00 - 04:00").startswith("Mo - | Tu 17:00-24:00")
    assert week("Mo-Fr 08:00-19:00; Sa+So 09:00-19:00").endswith("Sa 09:00-19:00 | Su 09:00-19:00")


def test_bitstring_order():
    # Sunday 10:30 is slot 6*96 + 42; Postgres bit strings count from the left.
    bits, _ = week_bits("Su 10:00-11:00", SUMMER, BERLIN, "DE")
    b = to_bitstring(bits)
    assert len(b) == 672 and b[6 * 96 + 42] == "1" and b.count("1") == 4
