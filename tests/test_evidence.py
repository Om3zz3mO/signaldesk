import pytest

from signaldesk.evidence import match_level

TEXT = (
    "We own the security of our product and our customers’ data. "
    "Build ISO 27001 controls maintain evidence plans"
)


@pytest.mark.parametrize(
    "quote",
    [
        "customers' data",
        "Build ISO 27001 controls; maintain evidence plans",
        "We own the security ... customers' data",
    ],
)
def test_exact_ignores_punctuation_and_honours_ellipses(quote):
    assert match_level(quote, TEXT) == ("exact", 100)


def test_one_word_changed_is_close():
    text = "the team is responsible for the security of our platform and customer data"
    quote = "the team is responsible for the security of our platforms and customer data"
    assert match_level(quote, text)[0] == "close"


def test_unrelated_quote_is_missing():
    assert match_level("kubernetes cluster autoscaling experience", TEXT)[0] == "missing"


def test_partial_words_do_not_count_as_a_match():
    assert match_level("ai", "maintain evidence")[0] != "exact"


def test_empty_quote():
    assert match_level("", TEXT) == ("empty", 0)
    assert match_level(None, TEXT) == ("empty", 0)