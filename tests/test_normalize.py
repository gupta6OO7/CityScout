import pytest

from cityscout.normalize import cuisine, norm_name


@pytest.mark.parametrize("raw", [
    "Warschauer Straße", "S+U Warschauer Straße", "S Warschauer Straße", "U Warschauer Str.",
    "Warschauer Str", "warschauer strasse", "S Warschauer Straße (Berlin)",
])
def test_station_and_street_variants_match(raw):
    assert norm_name(raw) == "warschauer strasse"


def test_norm_name_other_cases():
    assert norm_name("Karl-Marx-Str.") == norm_name("Karl-Marx-Straße") == "karl marx strasse"
    assert norm_name("Hauptstr.") == "hauptstrasse"
    assert norm_name("Strausberger Platz") == "strausberger platz"   # 'Str' inside a word stays
    assert norm_name("U Kottbusser Tor [U1]") == "kottbusser tor"
    assert norm_name("Neukölln") == "neukölln"


def test_cuisine():
    assert cuisine({"cuisine": "Italian;pizza; banh mi"}) == ["italian", "pizza", "banh_mi"]
    assert cuisine({"cuisine": "Ein_mittagessen_täglich_wechselnd_und_mehr"}) == []
    assert cuisine({}) == []
