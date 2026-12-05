import pytest

from signaldesk.transform.signals import extract_signals, make_dedupe_key


def types(title: str, description: str = "") -> set[str]:
    return {s.type for s in extract_signals(title, description)}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Erfahrung mit ISO 27001", "iso27001"),
        ("ISO/IEC 27001 certified", "iso27001"),
        ("ISO-27001 Audit", "iso27001"),
        ("TISAX Label erforderlich", "tisax"),
        ("SOC 2 Type II report", "soc2"),
        ("SOC2 compliance", "soc2"),
        ("Umsetzung der NIS2-Richtlinie", "nis2"),
        ("NIS-2 readiness", "nis2"),
        ("Aufbau eines ISMS", "isms"),
        ("Wir suchen einen CISO", "security_role"),
        ("Chief Information Security Officer (m/w/d)", "security_role"),
        ("Informationssicherheitsbeauftragte/r gesucht", "security_role"),
        ("IT-Sicherheitsbeauftragter", "security_role"),
        ("Security Lead (m/w/d)", "security_role"),
        ("Senior Security Engineer", "security_role"),
        ("Vorbereitung auf die TISAX-Zertifizierung", "certification"),
        ("Zertifizierung nach ISO 27001", "certification"),
    ],
)
def test_detects_signal(text, expected):
    assert expected in types(text)


@pytest.mark.parametrize(
    "text",
    [
        "Wir sind ein Cisco Partner",
        "Order 1270011 shipped",
        "Denis 2 days ago",
        "Zertifizierung als Fachinformatiker",
        "social 2 days",
        "Freundliches Team, Obstkorb, Homeoffice",
        "The path to ISO 9001 certification",
        "",
    ],
)
def test_no_false_positives(text):
    assert types(text) == set()


def test_one_signal_per_type_with_evidence():
    found = extract_signals(
        "Security Lead",
        "Wir bauen TISAX auf. TISAX ist Pflicht. <b>ISO\u00a027001</b> von Vorteil.",
    )
    by_type = {s.type: s for s in found}
    assert len(found) == len(by_type)
    assert "TISAX" in by_type["tisax"].evidence_text
    assert by_type["iso27001"].strength == 30
    assert by_type["security_role"].strength == 25


def test_dedupe_key_is_stable_and_distinct():
    a = make_dedupe_key("arbeitnow", "job-1", "tisax")
    assert a == make_dedupe_key("arbeitnow", "job-1", "tisax")
    assert a != make_dedupe_key("arbeitnow", "job-1", "soc2")
    assert len(a) <= 128

def test_security_role_only_counts_in_title():
    assert "security_role" not in types("Backend Developer", "Work with the CISO daily")
    assert "security_role" in types("Security Engineer", "")