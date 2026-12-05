from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select

from signaldesk.db.models import Account, Score, Signal
from signaldesk.transform.score import compute_score, score_all, top_reasons

TODAY = date(2026, 12, 5)


def test_signals_plus_recency():
    r = compute_score("acme", {"tisax": TODAY, "iso27001": TODAY}, today=TODAY)
    assert r.score == 70  # 30 + 30 + 10 recency
    assert [x["rule"] for x in r.reasons][:2] == ["iso27001", "tisax"]


def test_security_role_size_and_dach():
    r = compute_score("acme", {"security_role": TODAY}, 100, "DE", TODAY)
    assert r.score == 60  # 25 + 10 recency + 15 size + 10 DACH


def test_eu_but_not_dach_gets_less():
    assert compute_score("acme", {"tisax": TODAY}, country="FR", today=TODAY).score == 45


def test_large_company_is_penalised():
    assert compute_score("acme", {"tisax": TODAY}, 5000, today=TODAY).score == 30


def test_score_is_capped_at_100():
    everything = {t: TODAY for t in ("iso27001", "tisax", "soc2", "security_role", "isms", "nis2")}
    assert compute_score("acme", everything, today=TODAY).score == 100


def test_recency_decays_then_stops():
    half = compute_score("acme", {"tisax": TODAY - timedelta(days=15)}, today=TODAY)
    assert half.score == 35  # 30 + 5
    old = compute_score("acme", {"tisax": TODAY - timedelta(days=40)}, today=TODAY)
    assert old.score == 30  # no recency points


def test_vendor_scores_zero_with_reason():
    r = compute_score("kertos", {"iso27001": TODAY}, today=TODAY)
    assert r.score == 0
    assert r.reasons[0]["rule"] == "vendor"


def test_top_reasons_text():
    r = compute_score("acme", {"tisax": TODAY, "soc2": TODAY, "nis2": TODAY}, today=TODAY)
    assert top_reasons(r.reasons) == "mentions TISAX, mentions SOC 2, mentions NIS2"
    assert top_reasons(r.reasons, n=1) == "mentions TISAX"


def _account(session, name):
    acc = Account(signaldesk_id=name, name=name, name_norm=name)
    session.add(acc)
    session.flush()
    return acc


def _signal(session, acc, sig_type, detected, n):
    session.add(
        Signal(
            account_id=acc.id,
            type=sig_type,
            source="test",
            strength=1,
            dedupe_key=f"{acc.id}-{sig_type}-{n}",
            detected_at=detected,
        )
    )


def test_score_all_is_idempotent_and_counts_each_type_once(session):
    now = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
    acme = _account(session, "acme")
    _signal(session, acme, "tisax", now, 1)
    _signal(session, acme, "tisax", now - timedelta(days=3), 2)  # same type, older post
    kertos = _account(session, "kertos")
    _signal(session, kertos, "iso27001", now, 1)
    _account(session, "sunny bakery")  # no signals: never scored
    session.commit()

    assert score_all(session, now=now) == 2
    assert score_all(session, now=now) == 0
    assert session.scalar(select(func.count()).select_from(Score)) == 2

    scores = {s.account_id: s.score for s in session.scalars(select(Score))}
    assert scores[acme.id] == 40  # one TISAX (30) + recency (10)
    assert scores[kertos.id] == 0