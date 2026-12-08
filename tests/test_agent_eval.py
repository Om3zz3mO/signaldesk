import pytest
from openpyxl import load_workbook

from signaldesk.agent import facts_text
from signaldesk.agent_eval import (
    CASES,
    TextResult,
    build_audit_workbook,
    forbidden_hit,
    forbidden_terms_in,
    mentions,
    run_eval,
    summarize,
)
from signaldesk.llm import LLMError, StubLLM

C01 = CASES[0]
GOOD_NOTE = (
    "Acme Logistik GmbH posted a Security Lead role on 2026-12-04 and a post on 2026-12-05 "
    "mentioning TISAX and ISO 27001."
)
GOOD_EMAIL = (
    "Subject: Your Security Lead role\n\nHi [Name],\n\nI saw the public post for a Security "
    "Lead that mentions TISAX and ISO 27001. We provide software that helps companies prepare "
    "for and keep up ISO 27001, TISAX, SOC 2 and NIS2 audits.\n\nIs this on your roadmap?\n\n"
    "[Your name]\n[Your company]"
)
BAD_NOTE = "Acme Logistik GmbH is preparing for SOC 2."


def result(case, kind, calls=1, problems=(), missing=(), forbidden=(), error="", words=50):
    return TextResult(
        case, kind, "text", list(problems), calls, error, list(missing), list(forbidden), words
    )


@pytest.fixture(autouse=True)
def default_offer(monkeypatch):
    monkeypatch.delenv("AGENT_OFFER", raising=False)


def test_cases_are_unique_and_consistent_with_their_own_facts():
    assert len({c.id for c in CASES}) == len(CASES) == 16
    for case in CASES:
        text = facts_text(case.facts)
        for term in case.must_mention:
            assert mentions(text, term), f"{case.id}: {term} is not in the facts"
        for term in case.forbidden:
            assert not forbidden_hit(text, term), f"{case.id}: {term} occurs in the facts"


def test_mentions_ignores_case_spaces_and_hyphens():
    assert mentions("We saw SOC2 and iso-27001 work", "SOC 2")
    assert mentions("We saw SOC2 and iso-27001 work", "ISO 27001")
    assert not mentions("We saw SOC 3", "SOC 2")


def test_forbidden_hit_uses_word_boundaries_and_optional_prefixes():
    assert forbidden_hit("Based on ISO 27001", "ISO")
    assert not forbidden_hit("an isolated team", "ISO")
    assert forbidden_hit("a certification path", "certif*")
    assert not forbidden_hit("uncertified", "certif*")


def test_run_eval_counts_calls_and_retries():
    llm = StubLLM([BAD_NOTE, GOOD_NOTE, GOOD_EMAIL])
    note, email = run_eval(llm, [C01], sleep=lambda s: None)
    assert (note.calls, note.problems, note.missing, note.forbidden) == (2, [], [], [])
    assert (email.calls, email.problems) == (1, [])
    assert note.item == "C01-note"
    assert len(llm.calls) == 3


def test_missing_evidence_is_reported():
    llm = StubLLM(["Acme Logistik GmbH posted a role on 2026-12-05.", GOOD_EMAIL])
    note, _ = run_eval(llm, [C01], sleep=lambda s: None)
    assert note.missing == ["TISAX", "Security Lead"]


def test_errors_are_recorded_without_stopping_the_run():
    note, email = run_eval(StubLLM([LLMError("down")]), [C01], sleep=lambda s: None)
    assert note.error == "down"
    assert email.error  # the stub then runs out of answers
    assert (note.text, note.words) == ("", 0)


def test_repeated_errors_stop_the_run():
    with pytest.raises(LLMError, match="repeated"):
        run_eval(StubLLM([]), CASES[:2], sleep=lambda s: None)


def test_summarize_counts_each_outcome():
    results = [
        result("C01", "note"),
        result("C02", "note", calls=2),
        result("C03", "note", calls=2, problems=["x"]),
        result("C04", "note", missing=["SOC 2"]),
        result("C05", "note", forbidden=["ISO"]),
        result("C06", "note", error="down"),
    ]
    note = summarize(results)["note"]
    assert note == {
        "texts": 6, "errors": 1, "first_pass": 3, "retried": 2, "still_flagged": 1,
        "missing_evidence": 1, "forbidden_wording": 1, "clean": 2, "avg_words": 50.0,
        "skipped": 0
    }
    assert summarize(results)["email"]["texts"] == 0


def test_audit_workbook_is_shuffled_blind_and_empty(tmp_path):
    results = [
        TextResult(c.id, kind, f"text for {c.id}", ["SECRET-PROBLEM"], 2, "", [], [], 10)
        for c in CASES
        for kind in ("note", "email")
    ]
    path = tmp_path / "audit.xlsx"
    build_audit_workbook(results, CASES, path)
    wb = load_workbook(path)
    assert wb.sheetnames == ["Audit", "Guide"]
    ws = wb["Audit"]
    assert [c.value for c in ws[1]] == ["item", "kind", "facts", "text", "unsupported", "notes"]
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    items = [r[0] for r in rows]
    assert len(rows) == 32
    assert items != sorted(items)
    assert all(r[4] is None and r[5] is None for r in rows)
    assert all("Company:" in r[2] for r in rows)
    everything = "\n".join(
        str(v) for sheet in wb.worksheets for row in sheet.iter_rows(values_only=True)
        for v in row if v
    )
    assert "SECRET-PROBLEM" not in everything
    assert not any(c.trap in everything for c in CASES)


def test_offer_line_standards_are_not_counted_as_forbidden_wording():
    offer = "We help with ISO 27001 and SOC 2 audits."
    email = f"Subject: Hi\n\nI saw your Security Engineer post. {offer}\n\nIs this relevant?"
    assert forbidden_terms_in(email, ("ISO", "SOC", "certif*"), offer) == []
    sloppy = email + " Many firms pursue ISO certification."
    assert forbidden_terms_in(sloppy, ("ISO", "SOC", "certif*"), offer) == ["ISO", "certif*"]
    assert forbidden_terms_in(email, ("ISO",), None) == ["ISO"]


def test_standard_names_are_ignored_for_emails_but_other_terms_still_count():
    offer = "We help with ISO 27001 and SOC 2 audits."
    text = "Subject: Hi\n\nWe do help with ISO 27001, and your startup looks promising."
    # the model rewrote the offer sentence, so exact removal cannot work
    assert forbidden_terms_in(text, ("ISO", "startup"), offer, ignore=("ISO",)) == ["startup"]
    assert forbidden_terms_in(text, ("ISO", "startup"), offer) == ["ISO", "startup"]