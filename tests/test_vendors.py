import pytest

from signaldesk.transform.normalize import normalize_name
from signaldesk.transform.score import VENDORS


@pytest.mark.parametrize(
    "name", ["Condukt", "Forvis Mazars", "StackWorks AG", "sustaind GmbH", "IG&H", "Kertos"]
)
def test_labelled_vendors_are_blocked(name):
    assert normalize_name(name) in VENDORS