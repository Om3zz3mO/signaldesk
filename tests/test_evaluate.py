import pytest

from signaldesk.evaluate import (
    confusion,
    evaluate_flags,
    evaluate_predictions,
    signal_breakdown,
    standard_agreement,
    wilson,
)


def make_data(flagged_pos, flagged_n, other_pos, other_n):
    key, labels = {}, []
    for i in range(flagged_n + other_n):
        job_id = f"j{i}"
        flagged = i < flagged_n
        index = i if flagged else i - flagged_n
        positive = index < (flagged_pos if flagged else other_pos)
        signal_types = ("tisax;soc2" if i == 0 else "tisax") if flagged else ""
        key[job_id] = {
            "job_id": job_id,
            "rule_flagged": int(flagged),
            "stratum": "flagged" if flagged else "unflagged",
            "signal_types": signal_types,
        }
        labels.append(
            {
                "job_id": job_id,
                "label": "strong" if positive else "none",
                "strict": int(positive),
                "inclusive": int(positive),
            }
        )
    return key, labels


def test_wilson_basics():
    lo, hi = wilson(0, 100)
    assert lo == pytest.approx(0.0, abs=1e-9)
    assert hi == pytest.approx(0.037, abs=0.001)
    assert wilson(0, 0) == (0.0, 1.0)
    lo, hi = wilson(50, 100)
    assert lo == pytest.approx(0.404, abs=0.002)
    assert hi == pytest.approx(0.596, abs=0.002)


def test_precision_and_recall_with_a_fully_labelled_flagged_group():
    key, labels = make_data(6, 10, 2, 20)
    r = evaluate_flags(labels, key, {"flagged_total": 10, "unflagged_total": 100}, "strict")
    assert r["precision"] == 0.6
    assert r["tp_estimate"] == 6
    assert r["fn_estimate"] == pytest.approx(10)  # 2/20 positives scaled to 100 posts
    assert r["recall"] == pytest.approx(6 / 16)
    assert r["recall_ci"][0] < r["recall"] < r["recall_ci"][1]


def test_no_misses_found_still_leaves_recall_uncertain():
    key, labels = make_data(5, 10, 0, 50)
    r = evaluate_flags(labels, key, {"flagged_total": 10, "unflagged_total": 500}, "strict")
    assert r["recall"] == 1.0
    assert r["recall_ci"][1] == 1.0
    assert r["recall_ci"][0] < 0.5


def test_a_sampled_flagged_group_is_scaled_to_its_population():
    key, labels = make_data(5, 10, 0, 10)
    sampling = {"flagged_total": 40, "unflagged_total": 10}
    r = evaluate_flags(labels, key, sampling, "strict")
    assert r["tp_estimate"] == pytest.approx(20)


def test_strict_and_inclusive_use_different_positives():
    key = {
        "a": {"job_id": "a", "rule_flagged": 1, "stratum": "flagged", "signal_types": "tisax"},
        "b": {"job_id": "b", "rule_flagged": 1, "stratum": "flagged", "signal_types": "tisax"},
    }
    labels = [
        {"job_id": "a", "label": "strong", "strict": 1, "inclusive": 1},
        {"job_id": "b", "label": "maybe", "strict": 0, "inclusive": 1},
    ]
    sampling = {"flagged_total": 2, "unflagged_total": 0}
    assert evaluate_flags(labels, key, sampling, "strict")["precision"] == 0.5
    assert evaluate_flags(labels, key, sampling, "inclusive")["precision"] == 1.0
    with pytest.raises(ValueError):
        evaluate_flags(labels, key, sampling, "loose")


def test_signal_breakdown_counts_flagged_posts_per_type():
    key, labels = make_data(2, 4, 0, 3)
    assert signal_breakdown(labels, key) == {
        "tisax": {"flagged": 4, "strict": 2, "inclusive": 2},
        "soc2": {"flagged": 1, "strict": 1, "inclusive": 1},
    }

SAMPLING = {
    "flagged_total": 10, "sampled_flagged": 10,
    "unflagged_total": 100, "sampled_unflagged": 20,
}


def flag_preds(key):
    return {j: "strong" if i["stratum"] == "flagged" else "none" for j, i in key.items()}


def test_predictions_reproduce_the_rule_evaluation():
    key, labels = make_data(6, 10, 2, 20)
    r = evaluate_predictions(labels, flag_preds(key), key, SAMPLING, "strict", n_boot=200)
    assert r["precision"] == pytest.approx(0.6)
    assert r["recall"] == pytest.approx(6 / 16)
    lo, hi = r["recall_ci"]
    assert 0 <= lo <= hi <= 1


def test_flagging_everything_gives_perfect_recall_and_low_precision():
    key, labels = make_data(6, 10, 2, 20)
    preds = {j: "strong" for j in key}
    r = evaluate_predictions(labels, preds, key, SAMPLING, "strict", n_boot=50)
    assert r["recall"] == 1.0
    assert r["precision"] == pytest.approx(16 / 110)


def test_parse_errors_count_as_negative_predictions():
    key, labels = make_data(6, 10, 2, 20)
    preds = {j: "parse_error" for j in key}
    r = evaluate_predictions(labels, preds, key, SAMPLING, "strict", n_boot=50)
    assert r["precision"] is None
    assert r["recall"] == 0.0
    assert r["precision_ci"] is None


def test_maybe_predictions_count_only_under_the_inclusive_definition():
    key = {
        "a": {"job_id": "a", "rule_flagged": 1, "stratum": "flagged", "signal_types": ""},
        "b": {"job_id": "b", "rule_flagged": 1, "stratum": "flagged", "signal_types": ""},
    }
    labels = [
        {"job_id": "a", "label": "strong", "strict": 1, "inclusive": 1},
        {"job_id": "b", "label": "strong", "strict": 1, "inclusive": 1},
    ]
    sampling = {
        "flagged_total": 2, "sampled_flagged": 2,
        "unflagged_total": 0, "sampled_unflagged": 0,
    }
    preds = {"a": "maybe", "b": "strong"}
    strict = evaluate_predictions(labels, preds, key, sampling, "strict", n_boot=20)
    inclusive = evaluate_predictions(labels, preds, key, sampling, "inclusive", n_boot=20)
    assert (strict["precision"], strict["recall"]) == (1.0, 0.5)
    assert (inclusive["precision"], inclusive["recall"]) == (1.0, 1.0)


def test_confusion_and_standard_agreement():
    labels = [
        {"job_id": "a", "label": "strong", "standard": "ISO 27001; NIS2"},
        {"job_id": "b", "label": "strong", "standard": ""},
        {"job_id": "c", "label": "none", "standard": ""},
    ]
    preds = {"a": "strong", "b": "maybe", "c": "none"}
    assert confusion(labels, preds) == {
        ("strong", "strong"): 1, ("strong", "maybe"): 1, ("none", "none"): 1,
    }
    standards = {"a": "NIS2", "b": "", "c": ""}
    assert standard_agreement(labels, standards) == {
        "strong_posts": 2, "exact_match": 1, "overlap": 2,
    }