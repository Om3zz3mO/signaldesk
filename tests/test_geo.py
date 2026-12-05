import pytest

from signaldesk.transform.geo import guess_country


@pytest.mark.parametrize(
    ("location", "expected"),
    [
        ("Berlin", "DE"),
        ("München", "DE"),
        ("Frankfurt am Main", "DE"),
        ("Berlin, Germany", "DE"),
        ("Remote (Germany)", "DE"),
        ("Zürich, Schweiz", "CH"),
        ("Wien", "AT"),
        ("Hybrid - Wien", "AT"),
        ("Amsterdam", "NL"),
        ("Paris, France", "FR"),
        ("Remote", None),
        ("Atlantis", None),
        ("", None),
        (None, None),
    ],
)
def test_guess_country(location, expected):
    assert guess_country(location) == expected