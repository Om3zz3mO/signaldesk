import pytest

from signaldesk.agent import AccountFacts, SignalFact, offer_text
from signaldesk.agent_cases_v3 import NEW_CASES
from signaldesk.agent_eval import CASES, forbidden_hit, mentions, run_eval, summarize
from signaldesk.agent_v3 import (
    CLOSING,
    assemble_email,
    build_subject,
    check_paragraph,
    facts_text_v3,
    generate_email,
    generate_note,
    group_posts,
    user_prompt_v3,
)
from signaldesk.llm import StubLLM

NOTE = (
    "Acme Logistik GmbH has a post dated 2026-12-05 with excerpts mentioning TISAX and "
    "ISO 27001 and the title Security Lead (m/w/d)."
)
PARAGRAPH = (
    "I noticed a public job post whose excerpts mention TISAX and ISO 27001 and whose "
    "title is Security Lead (m/w/d)."
)


@pytest.fixture(autouse=True)
def default_offer(monkeypatch):
    monkeypatch.delenv("AGENT_OFFER", raising=False)


def sig(kind, text, post, date="2026-12-05"):
    url = f"https://jobs.example/{post}" if post else ""
    return SignalFact(kind, text, url, date)


def make_facts(signals):
    return AccountFacts(1, "Acme GmbH", None, "DE", 80, 78, "mentions ISO 27001", tuple(signals))


def responder(system, user):
    return PARAGRAPH if "ONE paragraph" in system else NOTE


def test_group_posts_groups_by_url_and_keeps_urlless_signals_apart():
    posts = group_posts(
        [
            sig("soc2", "SOC 2 audit", 1, "2026-12-03"),
            sig("isms", "ISMS docs", 1, "2026-12-05"),
            sig("security_role", "Security Lead", 2),
            sig("nis2", "NIS2", None),
            sig("tisax", "TISAX", None),
        ]
    )
    assert [(p.url, p.date, len(p.signals)) for p in posts] == [
        ("https://jobs.example/1", "2026-12-05", 2),
        ("https://jobs.example/2", "2026-12-05", 1),
        ("", "2026-12-05", 1),
        ("", "2026-12-05", 1),
    ]


def test_facts_text_lists_each_post_with_title_and_excerpt_labels():
    facts = make_facts(
        [
            sig("iso27001", "Aufbau ISO 27001", 1, "2026-12-01"),
            sig("security_role", "Security Lead", 2, "2026-12-02"),
        ]
    )
    lines = facts_text_v3(facts).split("\n")
    assert lines[5:] == [
        "Job post 1, dated 2026-12-01 https://jobs.example/1:",
        '  - excerpt (iso27001): "Aufbau ISO 27001"',
        "Job post 2, dated 2026-12-02 https://jobs.example/2:",
        '  - title: "Security Lead"',
    ]


def test_facts_text_without_evidence_says_so():
    assert facts_text_v3(make_facts([])).endswith("Job posts: none recorded")


def test_subject_comes_from_a_title_or_a_neutral_fallback():
    titled = make_facts([sig("security_role", "Security  Lead (m/w/d)", 1)])
    assert build_subject(titled) == "Your Security Lead (m/w/d) job post"
    too_long = make_facts([sig("security_role", "x" * 71, 1)])
    assert build_subject(too_long) == "Your recent job post"
    assert build_subject(make_facts([sig("soc2", "SOC 2", 1)])) == "Your recent job post"


def test_assemble_email_is_built_from_fixed_parts():
    email = assemble_email("Your recent job post", "I noticed\na SOC 2 mention.", "OFFER LINE.")
    assert email == (
        "Subject: Your recent job post\n\nHi [Name],\n\nI noticed a SOC 2 mention.\n\n"
        f"OFFER LINE.\n\n{CLOSING}\n\nBest,\n[Your name]\n[Your company]"
    )


def test_check_paragraph_flags_structure_problems():
    facts = make_facts([sig("iso27001", "Aufbau ISO 27001", 1)])
    assert check_paragraph("I noticed a post that mentions ISO 27001.", facts) == []
    question = check_paragraph("I noticed ISO 27001. Is it urgent?", facts)
    assert any("question" in p for p in question)
    greeting = check_paragraph("Hi there, I noticed ISO 27001.", facts)
    assert any("greeting" in p for p in greeting)
    placeholder = check_paragraph("I noticed ISO 27001, [Name].", facts)
    assert any("placeholder" in p for p in placeholder)
    assert any("too long" in p for p in check_paragraph("word " * 61, facts))


def test_a_standard_that_only_the_offer_names_is_unsupported_in_the_paragraph():
    facts = make_facts([sig("iso27001", "Aufbau ISO 27001", 1)])
    problems = check_paragraph("I noticed ISO 27001 and TISAX work.", facts)
    assert any("TISAX" in p for p in problems)


def test_generate_email_lets_code_write_everything_except_the_paragraph():
    facts = make_facts(
        [sig("iso27001", "Aufbau ISO 27001", 1), sig("security_role", "Security Lead", 2)]
    )
    paragraph = "I noticed a Security Lead title and a post whose excerpt mentions ISO 27001."
    llm = StubLLM([paragraph])
    email, problems = generate_email(llm, facts)
    assert problems == []
    assert len(llm.calls) == 1
    assert email.startswith("Subject: Your Security Lead job post\n\nHi [Name],\n\n" + paragraph)
    assert email.count(offer_text()) == 1
    assert CLOSING in email
    assert "offer" not in llm.calls[0][1].lower()


def test_a_bad_paragraph_gets_one_retry_that_names_the_problem():
    facts = make_facts([sig("iso27001", "Aufbau ISO 27001", 1)])
    llm = StubLLM(["I noticed ISO 27001. Is it a priority?", "I noticed an ISO 27001 mention."])
    email, problems = generate_email(llm, facts)
    assert problems == []
    assert len(llm.calls) == 2
    assert "question" in llm.calls[1][1]
    assert "I noticed an ISO 27001 mention." in email


def test_note_prompt_shows_facts_grouped_by_post():
    facts = make_facts([sig("iso27001", "Aufbau ISO 27001", 1, "2026-12-01")])
    note = "Acme GmbH has a post dated 2026-12-01 whose excerpt mentions ISO 27001."
    llm = StubLLM([note])
    text, problems = generate_note(llm, facts)
    assert (text, problems) == (note, [])
    assert "Job post 1, dated 2026-12-01" in llm.calls[0][1]
    assert "'title'" in llm.calls[0][0]


def test_both_case_sets_are_unique_and_consistent_with_the_v3_facts():
    cases = CASES + NEW_CASES
    assert len({c.id for c in cases}) == len(cases) == 28
    for case in cases:
        text = facts_text_v3(case.facts)
        for term in case.must_mention:
            assert mentions(text, term), f"{case.id}: {term} is not in the facts"
        for term in case.forbidden:
            assert not forbidden_hit(text, term), f"{case.id}: {term} occurs in the facts"


def test_eval_runs_v3_through_the_same_harness():
    llm = StubLLM(responder=responder)
    note, email = run_eval(llm, [CASES[0]], sleep=lambda s: None, version="v3")
    assert (note.calls, note.problems, note.missing, note.forbidden) == (1, [], [], [])
    assert (email.calls, email.problems, email.missing, email.forbidden) == (1, [], [], [])
    assert email.text.startswith("Subject: Your Security Lead (m/w/d) job post")
    assert not (note.skipped or email.skipped)


def test_cases_without_evidence_are_skipped_by_design_in_v3():
    no_evidence = next(c for c in NEW_CASES if not c.facts.signals)
    llm = StubLLM([])
    note, email = run_eval(llm, [no_evidence], sleep=lambda s: None, version="v3")
    assert (note.skipped, email.skipped) == (True, True)
    assert llm.calls == []
    assert summarize([note, email])["note"]["skipped"] == 1


def test_requirement_wording_is_flagged_unless_the_facts_use_it():
    plain = make_facts([sig("soc2", "Experience with SOC 2", 1)])
    problems = check_paragraph("I noticed a post listing SOC 2 as a requirement.", plain)
    assert any("requirement" in p for p in problems)
    required = make_facts([sig("soc2", "SOC 2 is required for this role", 1)])
    assert check_paragraph("I noticed a post saying SOC 2 is required.", required) == []


def test_the_model_prompt_hides_urls_but_the_stored_facts_keep_them():
    facts = make_facts([sig("security_role", "Security Lead", 1)])
    assert "jobs.example" not in user_prompt_v3(facts)
    assert "Job post 1, dated 2026-12-05:" in user_prompt_v3(facts)
    assert "jobs.example/1" in facts_text_v3(facts)


def test_notes_are_checked_for_requirement_wording_too():
    facts = make_facts([sig("iso27001", "knowledge of frameworks such as ISO 27001", 1)])
    llm = StubLLM(["Post 1 lists ISO 27001 as required.", "Post 1 mentions ISO 27001."])
    text, problems = generate_note(llm, facts)
    assert (text, problems) == ("Post 1 mentions ISO 27001.", [])
    assert "required" in llm.calls[1][1]