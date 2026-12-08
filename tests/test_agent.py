from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from signaldesk.agent import (
    AccountFacts,
    AgentError,
    SignalFact,
    approve_brief,
    build_brief,
    check_text,
    facts_text,
    gather_facts,
    generate_for_top,
    offer_text,
    pending_briefs,
    reject_brief,
    tidy_snippet,
)
from signaldesk.agent_v3 import assemble_email
from signaldesk.crm.fake import FakeCRM
from signaldesk.db.models import Account, OutreachEvent, Score, Signal
from signaldesk.llm import LLMError, StubLLM

NARRATIVE = "Acme GmbH posted a Security Lead role on 2026-12-01 that mentions ISO 27001 and TISAX."
PARAGRAPH = "I noticed a public job post whose excerpt mentions ISO 27001 and TISAX."
BAD = "Acme GmbH is preparing for SOC 2 and ISO 27001."
REASONS = [
    {"rule": "iso27001", "points": 30, "text": "mentions ISO 27001"},
    {"rule": "security_role", "points": 25, "text": "hiring a security role"},
]


def expected_email():
    return assemble_email("Your recent job post", PARAGRAPH, offer_text())


def responder(system, user):
    return PARAGRAPH if "ONE paragraph" in system else NARRATIVE


@pytest.fixture(autouse=True)
def default_offer(monkeypatch):
    monkeypatch.delenv("AGENT_OFFER", raising=False)

def make_account(session, name="Acme GmbH", crm_id="001A", crm_type="fake", score=78):
    acc = Account(
        signaldesk_id=f"id-{name}", name=name, name_norm=name.lower(), country="DE",
        employee_count=80, crm_id=crm_id, crm_type=crm_type,
    )
    session.add(acc)
    session.flush()
    session.add(Score(account_id=acc.id, score=score, rules_version="v1", reasons=REASONS))
    add_signal(session, acc, "iso27001", "Aufbau ISO 27001 und TISAX", 1)
    session.commit()
    return acc


def add_signal(session, acc, sig_type, text, day):
    session.add(
        Signal(
            account_id=acc.id, type=sig_type, source="t", strength=30, evidence_text=text,
            evidence_url="https://jobs.example/1", dedupe_key=f"{acc.name}-{sig_type}-{day}",
            detected_at=datetime(2026, 12, day, tzinfo=UTC),
        )
    )


def make_facts(**kwargs):
    base = {
        "account_id": 1, "name": "Acme GmbH", "domain": "acme.com", "country": "DE",
        "employee_count": 80, "score": 78, "reasons": "mentions ISO 27001",
        "signals": (
            SignalFact("iso27001", "Aufbau ISO 27001 und TISAX", "https://jobs.example/1",
                       "2026-12-01"),
        ),
    }
    base.update(kwargs)
    return AccountFacts(**base)


def kinds(session):
    return [e.type for e in session.scalars(select(OutreachEvent).order_by(OutreachEvent.id))]


class FlakyCRM(FakeCRM):
    def __init__(self):
        super().__init__()
        self.fail_next = True

    def create_note(self, crm_account_id, text):
        if self.fail_next:
            self.fail_next = False
            raise ConnectionError("CRM unavailable")
        return super().create_note(crm_account_id, text)


# ---- facts and checks ----

def test_gather_facts_uses_latest_score_and_newest_signal_per_type(session):
    acc = make_account(session)
    add_signal(session, acc, "iso27001", "newer ISO 27001 mention", 3)
    add_signal(session, acc, "tisax", "TISAX Label", 2)
    session.add(Score(account_id=acc.id, score=85, rules_version="v1", reasons=REASONS))
    session.commit()
    facts = gather_facts(session, acc.id)
    assert facts.score == 85
    assert facts.reasons == "mentions ISO 27001, hiring a security role"
    assert [(s.type, s.evidence_text) for s in facts.signals] == [
        ("iso27001", "newer ISO 27001 mention"), ("tisax", "TISAX Label"),
    ]
    assert gather_facts(session, 999) is None


def test_facts_text_is_deterministic_and_lists_the_evidence():
    text = facts_text(make_facts(domain=None))
    assert text == facts_text(make_facts(domain=None))
    assert "Website: unknown" in text
    assert "Employees: 80" in text
    assert '- [2026-12-01] iso27001: "Aufbau ISO 27001 und TISAX"' in text


def test_check_accepts_supported_text():
    text = "Acme GmbH mentions ISO 27001 and TISAX. Score 78 of 100, 80 employees."
    assert check_text(text, make_facts(), 90) == []


def test_check_flags_unsupported_standard_number_claim_and_length():
    facts = make_facts()
    assert any("SOC 2" in p for p in check_text("They are preparing for SOC 2.", facts, 90))
    assert any("250" in p for p in check_text("They have 250 employees.", facts, 90))
    assert any("breach" in p for p in check_text("It follows a breach.", facts, 90))
    assert any("too long" in p for p in check_text("word " * 100, facts, 90))


# ---- generating briefs ----

def test_build_brief_stores_one_event_and_is_idempotent(session):
    acc = make_account(session)
    llm = StubLLM([NARRATIVE, PARAGRAPH])
    first = build_brief(session, llm, acc.id)
    assert (first.created, first.status, first.problems) == (True, "ready", [])
    assert len(llm.calls) == 2
    again = build_brief(session, llm, acc.id)
    assert (again.created, again.event_id) == (False, first.event_id)
    assert len(llm.calls) == 2
    event = session.scalars(select(OutreachEvent)).one()
    assert event.type == "brief"
    assert event.payload["narrative"] == NARRATIVE
    assert event.payload["email"] == expected_email()


def test_new_evidence_creates_a_new_brief(session):
    acc = make_account(session)
    llm = StubLLM(responder=responder)
    build_brief(session, llm, acc.id)
    add_signal(session, acc, "tisax", "TISAX Label", 2)
    session.commit()
    second = build_brief(session, llm, acc.id)
    assert second.created
    assert kinds(session) == ["brief", "brief"]
    assert len(llm.calls) == 4


def test_a_problem_triggers_one_retry_that_names_it(session):
    acc = make_account(session)
    llm = StubLLM([BAD, NARRATIVE, PARAGRAPH])
    result = build_brief(session, llm, acc.id)
    assert (result.status, result.problems) == ("ready", [])
    assert len(llm.calls) == 3
    assert "SOC 2" in llm.calls[1][1]


def test_unresolved_problems_are_flagged_and_block_approval(session):
    acc = make_account(session)
    result = build_brief(session, StubLLM([BAD, BAD, PARAGRAPH]), acc.id)
    assert result.status == "needs_review"
    assert result.problems[0].startswith("note: ")
    crm = FakeCRM()
    with pytest.raises(AgentError, match="unresolved"):
        approve_brief(session, crm, result.event_id)
    assert crm.notes == []
    approve_brief(session, crm, result.event_id, allow_flagged=True)
    assert len(crm.notes) == 1


def test_llm_failure_stores_nothing(session):
    acc = make_account(session)
    with pytest.raises(LLMError):
        build_brief(session, StubLLM([LLMError("down")]), acc.id)
    assert kinds(session) == []


def test_unscored_account_is_an_error(session):
    acc = Account(signaldesk_id="x", name="No Score", name_norm="no score")
    session.add(acc)
    session.commit()
    with pytest.raises(AgentError, match="no score"):
        build_brief(session, StubLLM(), acc.id)


# ---- approval ----

def test_approve_writes_one_note_and_is_idempotent(session):
    acc = make_account(session)
    brief = build_brief(session, StubLLM([NARRATIVE, PARAGRAPH]), acc.id)
    crm = FakeCRM()
    first = approve_brief(session, crm, brief.event_id)
    assert first.already is False
    account_id, text = crm.notes[0]
    assert account_id == "001A"
    assert NARRATIVE in text
    assert "Job post 1, dated 2026-12-01" in text
    assert "Subject: Your recent job post" in text
    assert "DRAFT EMAIL (not sent)" in text
    again = approve_brief(session, crm, brief.event_id)
    assert (again.already, again.note_id) == (True, first.note_id)
    assert len(crm.notes) == 1
    assert kinds(session) == ["brief", "approved", "note_synced"]


def test_a_crm_failure_can_be_retried_without_losing_the_approval(session):
    acc = make_account(session)
    brief = build_brief(session, StubLLM([NARRATIVE, PARAGRAPH]), acc.id)
    crm = FlakyCRM()
    with pytest.raises(ConnectionError):
        approve_brief(session, crm, brief.event_id)
    assert kinds(session) == ["brief", "approved"]
    approve_brief(session, crm, brief.event_id)
    assert len(crm.notes) == 1
    assert kinds(session) == ["brief", "approved", "note_synced"]


def test_unsynced_account_cannot_be_approved(session):
    acc = make_account(session, crm_id=None, crm_type=None)
    brief = build_brief(session, StubLLM([NARRATIVE, PARAGRAPH]), acc.id)
    with pytest.raises(AgentError, match="not synced"):
        approve_brief(session, FakeCRM(), brief.event_id)


def test_reject_removes_from_pending_and_blocks_approval(session):
    first = make_account(session, "Acme GmbH")
    second = make_account(session, "Beta AG")
    llm = StubLLM(responder=responder)
    a = build_brief(session, llm, first.id)
    b = build_brief(session, llm, second.id)
    assert [e.id for e in pending_briefs(session)] == [a.event_id, b.event_id]
    reject_brief(session, a.event_id)
    approve_brief(session, FakeCRM(), b.event_id)
    assert pending_briefs(session) == []
    with pytest.raises(AgentError, match="rejected"):
        approve_brief(session, FakeCRM(), a.event_id)


def test_approving_an_unknown_brief_is_an_error(session):
    with pytest.raises(AgentError, match="no brief"):
        approve_brief(session, FakeCRM(), 999)


# ---- batches ----

def test_generate_for_top_takes_the_best_and_skips_cached(session):
    for name, score in (("Aaa", 90), ("Bbb", 80), ("Ccc", 70), ("Ddd", 50)):
        make_account(session, name, score=score)
    llm = StubLLM(responder=responder)
    first = generate_for_top(session, llm, top=2)
    assert (first.created, first.cached, first.failed) == (2, 0, 0)
    second = generate_for_top(session, llm, top=2)
    assert (second.created, second.cached) == (1, 2)  # Ddd scores below 60
    events = session.scalars(select(OutreachEvent))
    names = {session.get(Account, e.account_id).name for e in events}
    assert names == {"Aaa", "Bbb", "Ccc"}


def test_generate_for_top_stops_after_repeated_failures(session):
    for name, score in (("Aaa", 90), ("Bbb", 80), ("Ccc", 70)):
        make_account(session, name, score=score)

    def failing(system, user):
        raise LLMError("down")

    llm = StubLLM(responder=failing)
    summary = generate_for_top(session, llm, top=3, max_failures=2)
    assert (summary.created, summary.failed) == (0, 2)
    assert len(llm.calls) == 2


def test_tidy_snippet_trims_partial_edge_words_only_on_long_text():
    assert tidy_snippet("Senior  Security Engineer") == "Senior Security Engineer"
    cut = (
        "ng lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor, "
        "incididunt ut labore et dolore magna aliqua ut enim ad minim manag"
    )
    assert tidy_snippet(cut) == (
        "...lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor, "
        "incididunt ut labore et dolore magna aliqua ut enim ad minim..."
    )

def test_check_flags_interpretive_wording_unless_the_facts_use_it():
    facts = make_facts()
    problems = check_text("It shows a strong focus on security investment.", facts, 90)
    assert any("focus" in p for p in problems)
    assert any("investment" in p for p in problems)
    assert check_text("The post lists ISO 27001.", facts, 90) == []


def test_numbers_must_appear_as_whole_numbers_in_the_facts():
    # "20" occurs inside 2026 and 27001 in the facts, but never as a number of its own.
    assert any("20" in p for p in check_text("They employ 20 people.", make_facts(), 90))
    assert check_text("They employ 80 people.", make_facts(), 90) == []


def test_offer_text_counts_as_a_source_for_the_email_check():
    facts = make_facts(signals=(SignalFact("security_role", "Security Lead", "", "2026-12-01"),))
    text = "We help with NIS2 audits."
    assert any("NIS2" in p for p in check_text(text, facts, 90))
    assert check_text(text, facts, 90, extra_source="We help with NIS2 audits.") == []


def test_a_paragraph_that_is_a_whole_email_is_flagged(session):
    acc = make_account(session)
    whole = "Hi [Name], I noticed ISO 27001 work. Is it a priority? [Your name]"
    result = build_brief(session, StubLLM([NARRATIVE, whole, whole]), acc.id)
    assert result.status == "needs_review"
    assert any("greeting" in p for p in result.problems)


def test_account_without_evidence_gets_no_brief(session):
    acc = Account(signaldesk_id="x", name="No Evidence", name_norm="no evidence")
    session.add(acc)
    session.flush()
    session.add(Score(account_id=acc.id, score=70, rules_version="v1", reasons=REASONS))
    session.commit()
    with pytest.raises(AgentError, match="no evidence"):
        build_brief(session, StubLLM(), acc.id)
    summary = generate_for_top(session, StubLLM(), top=1)
    assert (summary.created, summary.failed) == (0, 1)


def test_the_offer_is_added_by_code_and_never_sent_to_the_model(session):
    acc = make_account(session)
    llm = StubLLM([NARRATIVE, PARAGRAPH])
    build_brief(session, llm, acc.id)
    assert all("Our offer" not in user for _, user in llm.calls)
    assert offer_text() not in llm.calls[1][1]
    event = session.scalars(select(OutreachEvent)).one()
    assert event.payload["email"].count(offer_text()) == 1