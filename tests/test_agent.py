from datetime import datetime

from cityscout.agent import Answer, AttrClaim, PlaceAnswer, When, claim_check, resolve_when

NOW = datetime(2026, 12, 2, 15, 10)   # a Wednesday


def at(day, time):
    o = resolve_when(When(day=day, time=time), NOW)
    return o.day, o.time


def test_relative_times():
    assert at("today", "now") == ("We", "15:00")       # rounds down to the quarter
    assert at("today", "tonight") == ("We", "20:00")
    assert at("tomorrow", "lunch") == ("Th", "12:30")
    assert at("Su", "brunch") == ("Su", "11:00")
    assert at("today", "22:30") == ("We", "22:30")
    assert resolve_when(None, NOW) is None


def test_now_ignores_day():
    assert at("Sa", "now") == ("We", "15:00")


def rec(pid, open_at="yes", wifi="unknown", cuisine=("vietnamese",)):
    return {"id": pid, "name": pid, "category": "restaurant", "cuisine": list(cuisine), "open_at_time": open_at,
            "wifi": wifi, "outdoor_seating": "unknown", "vegan": "yes", "vegetarian": "unknown", "wheelchair": "unknown"}


PLAN = {"where": {"area": "Mitte"}, "open_at": {"day": "We", "time": "15:00"}, "must_have": ["wifi"]}
RECS = {"a": rec("a", wifi="yes"), "b": rec("b", open_at="unknown")}


def ans(*places):
    return Answer(intro="Places in Mitte:", places=list(places))


def good_a():
    return PlaceAnswer(place_id="a", sentence="A Vietnamese restaurant with Wi-Fi.", open="confirmed",
                       attributes=[AttrClaim(attribute="wifi", value="yes")], cuisine=["vietnamese"])


def test_clean_answer_passes():
    b = PlaceAnswer(place_id="b", sentence="A Vietnamese restaurant; Wi-Fi not confirmed.", open="unknown",
                    attributes=[AttrClaim(attribute="wifi", value="unknown")])
    assert claim_check(ans(good_a(), b), PLAN, RECS) == []


def test_unknown_id_and_wrong_facts():
    bad = PlaceAnswer(place_id="b", sentence="Great spot.", open="confirmed",
                      attributes=[AttrClaim(attribute="wifi", value="yes")], cuisine=["sushi"])
    errs = claim_check(ans(bad, PlaceAnswer(place_id="zzz", sentence="x")), PLAN, RECS)
    assert any("zzz" in e for e in errs)
    assert any("open must be 'unknown'" in e for e in errs)
    assert any("wifi claimed 'yes'" in e for e in errs)
    assert any("sushi" in e for e in errs)


def test_missing_must_have_and_open():
    p = PlaceAnswer(place_id="a", sentence="A restaurant.")
    errs = claim_check(ans(p), PLAN, RECS)
    assert any("must state wifi" in e for e in errs)
    assert any("open must be 'confirmed'" in e for e in errs)


def test_sentence_must_hedge_unknowns():
    p = PlaceAnswer(place_id="b", sentence="Open now, with fast Wi-Fi.", open="unknown",
                    attributes=[AttrClaim(attribute="wifi", value="unknown")])
    errs = claim_check(ans(p), PLAN, RECS)
    assert any("implies wifi" in e for e in errs) and any("implies open" in e for e in errs)


def test_sentence_cannot_claim_no_or_unasked():
    recs = {"c": rec("c", wifi="no")}
    p = PlaceAnswer(place_id="c", sentence="A Vietnamese spot with Wi-Fi, open late.")
    errs = claim_check(ans(p), {"where": {"area": "Mitte"}, "must_have": []}, recs)
    assert any("implies wifi" in e for e in errs) and any("implies open" in e for e in errs)
    ok = PlaceAnswer(place_id="c", sentence="An open-air Vietnamese spot.")
    assert claim_check(ans(ok), {"where": {"area": "Mitte"}, "must_have": []}, recs) == []


def test_empty_answer_fails():
    assert claim_check(ans(), PLAN, RECS) == ["no places in the answer"]


def test_plan_key_normalization():
    from cityscout.agent import plan_key
    from cityscout.plan import Where
    now = datetime(2026, 12, 2, 15, 10)
    kotti = Where("near", 42, "Kottbusser Tor (station)", 800)
    a = {"where": {"near": "Kotti", "radius_m": 800}, "categories": ["restaurant", "cafe"],
         "must_have": ["wifi", "vegan"], "soft": "  Ramen ", "soft_kind": "dish"}
    b = {"where": {"near": "Kottbusser Tor", "radius_m": 800}, "categories": ["cafe", "restaurant"],
         "must_have": ["vegan", "wifi"], "soft": "ramen", "soft_kind": "dish"}
    key = plan_key(a, kotti, "en", now)
    assert key == plan_key(b, kotti, "EN", now.replace(minute=14))           # same resolved anchor, same slot
    assert key != plan_key(b, kotti, "de", now)                               # another answer language
    assert key != plan_key(b, kotti, "en", now.replace(minute=15))            # another 15-minute slot
    assert key != plan_key({**b, "must_have": ["vegan", "wifi", "wheelchair"]}, kotti, "en", now)
    assert key != plan_key(b, Where("near", 42, "Kottbusser Tor (station)", 300), "en", now)   # radius
    assert key != plan_key({**b, "soft_kind": "vibe"}, kotti, "en", now)
