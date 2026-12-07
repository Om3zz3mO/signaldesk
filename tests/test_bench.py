import random
from datetime import UTC, datetime

import pytest

from signaldesk.bench import (
    HOT_WORDS,
    build_posts,
    check_bench_url,
    fmt_duration,
    make_names,
    make_variant,
    time_limited,
)
from signaldesk.transform.dedupe import pick_match
from signaldesk.transform.normalize import normalize_name
from signaldesk.transform.signals import extract_signals

NOW = datetime(2026, 12, 7, tzinfo=UTC)


def test_names_are_unique_after_normalisation():
    names = make_names(2000, random.Random(1))
    assert len({normalize_name(n) for n in names}) == 2000


def test_hot_first_words_make_up_a_realistic_share():
    names = make_names(3000, random.Random(2))
    hot = sum(n.split()[0].lower() in HOT_WORDS for n in names)
    assert 0.03 < hot / len(names) < 0.10


def test_variants_keep_the_first_word_and_match_the_original():
    rng = random.Random(3)
    for name in make_names(300, rng):
        original = normalize_name(name)
        variant = normalize_name(make_variant(name, rng))
        assert variant.split()[0] == original.split()[0]
        assert variant == original or pick_match(variant, [(1, original)]) == 1


def test_posts_are_deterministic_and_all_carry_a_signal():
    first = build_posts(200, seed=3, now=NOW)
    assert first == build_posts(200, seed=3, now=NOW)
    assert all(extract_signals(p.title, p.description) for p in first)


def test_roughly_a_fifth_of_posts_repeat_a_company():
    posts = build_posts(1000, seed=4, now=NOW)
    unique = len({normalize_name(p.company_name) for p in posts})
    assert 800 <= unique <= 930


def test_time_limited_stops_when_the_budget_runs_out():
    ticks = iter([0.0, 0.5, 1.5, 2.5, 3.5, 4.5])
    items = list(time_limited(range(10), 2.0, clock=lambda: next(ticks)))
    assert items == [0, 1]


def test_check_bench_url_accepts_only_local_bench_databases():
    local = "postgresql://postgres:bench@localhost:5433/signaldesk_bench"
    assert check_bench_url(local).startswith("postgresql+psycopg://")
    assert check_bench_url("postgresql+psycopg://u:p@127.0.0.1/x_bench").endswith("x_bench")
    with pytest.raises(ValueError, match="localhost"):
        check_bench_url("postgresql://u:p@ep-x.aws.neon.tech/neondb")
    with pytest.raises(ValueError, match="bench"):
        check_bench_url("postgresql://postgres:pw@localhost/signaldesk")


def test_fmt_duration():
    assert fmt_duration(0.31) == "0.31s"
    assert fmt_duration(41.2) == "41s"
    assert fmt_duration(192) == "3.2min"
    assert fmt_duration(7300) == "2.0h"