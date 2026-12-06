import numpy as np
import pytest

from signaldesk.ml_eval import (
    best_f1_threshold,
    bootstrap_auc_ap,
    choose_c,
    cv_probabilities,
    hybrid_predictions,
    rule_post_score,
    score_report,
    top_fraction_threshold,
    weighted_auc_ap,
)


def make_data(n_pos=12, n_neg=60, dims=6, seed=0):
    rng = np.random.default_rng(seed)
    x = np.vstack([rng.normal(0, 1, (n_neg, dims)), rng.normal(2, 1, (n_pos, dims))])
    y = np.array([0] * n_neg + [1] * n_pos)
    return x, y


def test_rule_post_score_sums_points_once_per_type():
    assert rule_post_score("") == 0
    assert rule_post_score(None) == 0
    assert rule_post_score("iso27001;tisax") == 60
    assert rule_post_score("security_role;unknown_type") == 25


def test_weighted_auc_perfect_and_reversed():
    y = np.array([0, 0, 1, 1])
    s = np.array([0.1, 0.2, 0.8, 0.9])
    w = np.ones(4)
    assert weighted_auc_ap(y, s, w) == pytest.approx((1.0, 1.0))
    assert weighted_auc_ap(y, -s, w)[0] == pytest.approx(0.0)


def test_weights_change_the_auc():
    y = np.array([1, 0, 0, 1])
    s = np.array([0.9, 0.8, 0.1, 0.5])
    assert weighted_auc_ap(y, s, np.ones(4))[0] == pytest.approx(0.75)
    assert weighted_auc_ap(y, s, np.array([1, 3, 1, 1]))[0] == pytest.approx(0.625)


def test_single_class_returns_none():
    assert weighted_auc_ap(np.zeros(3, dtype=int), np.array([0.1, 0.2, 0.3]), np.ones(3)) is None


def test_best_f1_threshold_separates_clean_data():
    y = np.array([0, 0, 0, 1, 1])
    s = np.array([0.1, 0.2, 0.3, 0.8, 0.9])
    assert 0.3 < best_f1_threshold(y, s) <= 0.8


def test_bootstrap_interval_is_sane():
    rng = np.random.default_rng(0)
    y = np.array([0] * 40 + [1] * 10)
    s = np.concatenate([rng.normal(0, 1, 40), rng.normal(1.5, 1, 10)])
    strata = np.array(["a"] * 25 + ["b"] * 25)
    auc_ci, ap_ci = bootstrap_auc_ap(y, s, np.ones(50), strata, n_boot=200)
    assert 0 <= auc_ci[0] <= auc_ci[1] <= 1
    assert 0 <= ap_ci[0] <= ap_ci[1] <= 1


def test_score_report_includes_prevalence():
    y = np.array([0] * 40 + [1] * 10)
    s = np.concatenate([np.linspace(0, 0.5, 40), np.linspace(0.4, 1, 10)])
    strata = np.array(["a"] * 25 + ["b"] * 25)
    report = score_report(y, s, np.ones(50), strata, n_boot=100)
    assert report["prevalence"] == pytest.approx(0.2)
    assert report["auc"] > 0.9


def test_cv_probabilities_rank_positives_higher():
    x, y = make_data()
    p = cv_probabilities(x, y, c=1.0, folds=3, repeats=2)
    assert p.shape == (len(y),)
    assert ((p >= 0) & (p <= 1)).all()
    assert p[y == 1].mean() > p[y == 0].mean() + 0.3


def test_choose_c_returns_a_candidate_and_scores_all():
    x, y = make_data()
    best, results = choose_c(x, y, cs=(0.01, 1.0))
    assert best in (0.01, 1.0)
    assert set(results) == {0.01, 1.0}

def test_top_fraction_threshold_selects_that_share():
    scores = np.arange(100, dtype=float)
    threshold = top_fraction_threshold(scores, 0.05)
    assert (scores > threshold).sum() == 5


def test_hybrid_flags_rule_hits_plus_top_unflagged():
    ids = ["f1", "f2"] + [f"u{i}" for i in range(1, 9)]
    flagged = [True, True] + [False] * 8
    scores = [0.0, 100.0] + [float(i) for i in range(1, 9)]
    labels, tier2, threshold = hybrid_predictions(ids, flagged, scores, fraction=0.25)
    assert threshold == pytest.approx(6.25)  # computed from the unflagged scores only
    assert tier2.tolist() == [False] * 8 + [True, True]
    assert {j for j, label in labels.items() if label == "strong"} == {"f1", "f2", "u7", "u8"}


def test_hybrid_with_no_unflagged_posts_adds_nothing():
    labels, tier2, threshold = hybrid_predictions(["a", "b"], [True, True], [1.0, 2.0])
    assert not tier2.any()
    assert threshold == float("inf")
    assert set(labels.values()) == {"strong"}