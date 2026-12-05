from datetime import date, timedelta
from types import SimpleNamespace

from signaldesk.routing.router import is_available, pick_rep

TODAY = date(2026, 12, 5)


def rep(rep_id, countries, capacity=5, ooo=None):
    return SimpleNamespace(id=rep_id, countries=countries, capacity=capacity, ooo_until=ooo)


def test_out_of_office_dates():
    assert is_available(rep(1, []), TODAY)
    assert is_available(rep(1, [], ooo=TODAY - timedelta(days=1)), TODAY)
    assert not is_available(rep(1, [], ooo=TODAY), TODAY)
    assert not is_available(rep(1, [], ooo=TODAY + timedelta(days=3)), TODAY)


def test_prefers_country_match():
    reps = [rep(1, ["DE"]), rep(2, ["NL"]), rep(3, [])]
    assert pick_rep("NL", reps, {}, TODAY).id == 2


def test_least_loaded_wins_and_ties_go_to_lower_id():
    reps = [rep(1, ["DE"]), rep(2, ["DE"])]
    assert pick_rep("DE", reps, {1: 3, 2: 1}, TODAY).id == 2
    assert pick_rep("DE", reps, {}, TODAY).id == 1


def test_full_rep_overflows_to_global():
    reps = [rep(1, ["DE"], capacity=1), rep(3, [])]
    assert pick_rep("DE", reps, {1: 1}, TODAY).id == 3


def test_unknown_country_goes_to_global_only():
    reps = [rep(1, ["DE"]), rep(3, [])]
    assert pick_rep(None, reps, {}, TODAY).id == 3
    assert pick_rep("US", reps, {}, TODAY).id == 3
    assert pick_rep(None, [rep(1, ["DE"])], {}, TODAY) is None


def test_nobody_available():
    reps = [rep(1, ["DE"], ooo=TODAY), rep(2, [], capacity=0)]
    assert pick_rep("DE", reps, {}, TODAY) is None