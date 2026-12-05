import pytest

from signaldesk.transform.normalize import account_key, normalize_domain, normalize_name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Acme GmbH", "acme"),
        ("Acme GmbH & Co. KG", "acme"),
        ("Müller Software AG", "muller software"),
        ("Example B.V.", "example"),
        ("  Acme   Inc.  ", "acme"),
        ("Acme Co. Ltd", "acme"),
        ("GmbH", "gmbh"),
    ],
)
def test_normalize_name(raw, expected):
    assert normalize_name(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://www.Acme.com/jobs?id=1", "acme.com"),
        ("careers.acme.co.uk", "acme.co.uk"),
        ("acme.de", "acme.de"),
        ("not a domain", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_domain(raw, expected):
    assert normalize_domain(raw) == expected


def test_account_key_is_stable_across_forms():
    assert account_key("Acme", "https://www.acme.com") == account_key("ACME GmbH", "acme.com")


def test_account_key_falls_back_to_name():
    assert account_key("Acme GmbH", None) == account_key("ACME", None)
    assert account_key("Acme", None) != account_key("Acme", "acme.com")