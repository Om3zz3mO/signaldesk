from datetime import UTC, datetime

from signaldesk.hn_pool import dedupe_latest, drop_gold_companies, is_broad, select_pool
from signaldesk.ingest.base import JobPost


def make(ext_id, company, text="Backend engineer, Python", day=1):
    return JobPost(
        source="hn",
        external_id=ext_id,
        company_name=company,
        title=text.split("\n")[0],
        description=text,
        posted_at=datetime(2026, 11, day, tzinfo=UTC),
    )


def pool(n_broad, n_rest):
    broad = [make(f"b{i}", f"B{i}", "Security engineer needed") for i in range(n_broad)]
    rest = [make(f"r{i}", f"R{i}", "React frontend developer") for i in range(n_rest)]
    return broad + rest


def test_dedupe_keeps_the_newest_post_per_company():
    posts = [make("1", "Acme Inc", day=1), make("2", "ACME", day=20), make("3", "Beta", day=5)]
    assert [p.external_id for p in dedupe_latest(posts)] == ["3", "2"]


def test_dedupe_without_a_company_uses_the_start_of_the_text():
    posts = [
        make("1", "", "Freelance engineers wanted for evaluation work", day=1),
        make("2", "", "Freelance  engineers wanted for evaluation work", day=2),
        make("3", "", "Totally different advert", day=3),
    ]
    assert [p.external_id for p in dedupe_latest(posts)] == ["2", "3"]


def test_gold_set_companies_are_removed_by_normalised_name():
    posts = [make("1", "Mozilla Corporation"), make("2", "Beta"), make("3", "")]
    kept, dropped = drop_gold_companies(posts, ["mozilla", "Spotify"])
    assert [p.external_id for p in kept] == ["2", "3"]
    assert [p.external_id for p in dropped] == ["1"]


def test_is_broad():
    assert is_broad(make("1", "A", "We use ISO 27001"))
    assert is_broad(make("2", "B", "Our SOC 2 report is due"))
    assert is_broad(make("3", "C", "Security engineer"))
    assert not is_broad(make("4", "D", "React frontend developer"))


def test_select_pool_keeps_every_broad_post_and_balances_with_random():
    selected = select_pool(pool(5, 20), seed=1)
    strata = [s for _, s in selected]
    assert strata.count("broad") == 5
    assert strata.count("random") == 5
    assert {p.external_id for p, s in selected if s == "broad"} == {f"b{i}" for i in range(5)}


def test_select_pool_is_reproducible_and_capped():
    first = select_pool(pool(5, 20), seed=3, max_random=2)
    again = select_pool(pool(5, 20), seed=3, max_random=2)
    assert [p.external_id for p, _ in first] == [p.external_id for p, _ in again]
    assert sum(s == "random" for _, s in first) == 2