import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from signaldesk.db.models import Account, AccountAlias, Base
from signaldesk.transform.dedupe import pick_match, resolve_account


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine, tables=[Account.__table__, AccountAlias.__table__])
    with Session(engine) as s:
        yield s


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def test_pick_match_accepts_close_variant():
    assert pick_match("acme logistics", [(1, "acme logistic"), (2, "other")]) == 1


def test_pick_match_rejects_different_companies():
    assert pick_match("acme logistics", [(1, "acme robotics")]) is None
    assert pick_match("sanovio", [(1, "sanavio")]) is None


def test_pick_match_skips_short_names():
    assert pick_match("ema", [(1, "ema")]) is None


def test_creates_then_reuses(session):
    first, created = resolve_account(session, "Acme GmbH", source="arbeitnow")
    again, created_again = resolve_account(session, "ACME Inc.", source="arbeitnow")
    assert created and not created_again
    assert first.id == again.id
    assert count(session, Account) == 1


def test_fuzzy_variant_is_merged_and_recorded_as_alias(session):
    first, _ = resolve_account(session, "Acme Logistics")
    second, created = resolve_account(session, "Acme Logistic", source="hn")
    assert not created and first.id == second.id
    aliases = session.scalars(select(AccountAlias)).all()
    assert [(a.alias, a.source) for a in aliases] == [("acme logistic", "hn")]


def test_domain_match_beats_different_name(session):
    first, _ = resolve_account(session, "Acme Corp", domain="acme.com")
    second, created = resolve_account(session, "Totally Different", domain="https://www.acme.com")
    assert not created and first.id == second.id
    assert session.scalar(select(AccountAlias.alias)) == "totally different"


def test_same_name_different_domains_stay_separate(session):
    a, _ = resolve_account(session, "Acme", domain="acme.com")
    b, created = resolve_account(session, "Acme", domain="acme.de")
    assert created and a.id != b.id
    assert count(session, Account) == 2


def test_domain_is_backfilled_and_id_stays_stable(session):
    first, _ = resolve_account(session, "Acme")
    original_id = first.signaldesk_id
    again, _ = resolve_account(session, "Acme", domain="acme.com")
    assert again.id == first.id
    assert again.domain == "acme.com"
    assert again.signaldesk_id == original_id


def test_empty_name_is_rejected(session):
    with pytest.raises(ValueError):
        resolve_account(session, "  !!  ")


def test_rerun_is_idempotent(session):
    names = ["Acme GmbH", "Acme Logistics", "Acme Logistic", "Mozilla", "mozilla Corporation"]
    for name in names:
        resolve_account(session, name, source="arbeitnow")
    accounts, aliases = count(session, Account), count(session, AccountAlias)
    for name in names:
        resolve_account(session, name, source="arbeitnow")
    assert (count(session, Account), count(session, AccountAlias)) == (accounts, aliases)
    assert accounts == 3