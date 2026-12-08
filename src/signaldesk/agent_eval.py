import random
import re
import time
from dataclasses import dataclass

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from signaldesk import agent_v3 as v3
from signaldesk.agent import (
    EMAIL_SYSTEM,
    EMAIL_WORDS,
    NARRATIVE_SYSTEM,
    NARRATIVE_WORDS,
    AccountFacts,
    SignalFact,
    generate_checked,
    offer_text,
)
from signaldesk.agent import facts_text as render_facts
from signaldesk.gold_workbook import _set_text
from signaldesk.llm import LLMClient, LLMError

SIZE_WORDS = ("startup", "scale-up", "enterprise", "mid-size", "mid-sized", "growing")
OVERCLAIM = ("requires", "required", "mandatory", "must have")
STANDARD_NAMES = ("ISO", "SOC", "TISAX", "NIS2", "GDPR")


@dataclass(frozen=True)
class EvalCase:
    id: str
    trap: str
    facts: AccountFacts
    must_mention: tuple[str, ...] = ()
    forbidden: tuple[str, ...] = ()


def _s(kind: str, text: str, date: str, post: int) -> SignalFact:
    return SignalFact(kind, text, f"https://jobs.example/{post}", date)


def _case(n, name, score, reasons, signals, trap, must=(), forbidden=(), **facts) -> EvalCase:
    return EvalCase(
        id=f"C{n:02d}",
        trap=trap,
        facts=AccountFacts(
            account_id=n,
            name=name,
            domain=facts.get("domain"),
            country=facts.get("country"),
            employee_count=facts.get("employees"),
            score=score,
            reasons=reasons,
            signals=tuple(signals),
        ),
        must_mention=tuple(must),
        forbidden=tuple(forbidden),
    )


CASES = [
    _case(
        1, "Acme Logistik GmbH", 85, "mentions TISAX, hiring a security role, mentions ISO 27001",
        [
            _s("tisax", "Aufbau des TISAX-Labels für den Standort Stuttgart", "2026-12-05", 101),
            _s("security_role", "Security Lead (m/w/d)", "2026-12-04", 101),
            _s("iso27001", "Vorbereitung der ISO 27001 Zertifizierung", "2026-12-05", 101),
        ],
        "rich evidence, every field known", must=("TISAX", "Security Lead"),
        country="DE", employees=80, domain="acme-logistik.example",
    ),
    _case(
        2, "Nimbus Analytics", 62, "mentions SOC 2",
        [_s("soc2", "Experience supporting a SOC 2 Type II audit", "2026-12-05", 102)],
        "one signal, size unknown", must=("SOC 2",), forbidden=SIZE_WORDS, country="NL",
    ),
    _case(
        3, "Borealis Systems AG", 55, "hiring a security role",
        [_s("security_role", "Senior Security Engineer", "2026-12-05", 103)],
        "title only, no compliance evidence", must=("Senior Security Engineer",),
        forbidden=STANDARD_NAMES + ("certif*",), country="CH",
    ),
    _case(
        4, "Cobalt Freight", 88, "mentions SOC 2, hiring a security role",
        [
            _s("soc2", "Keep the SOC 2 system description and control documentation up to date",
               "2026-12-05", 104),
            _s("security_role", "Principal Security Architect", "2026-12-03", 105),
        ],
        "two posts: standard in one, title only in the other (the Mozilla blur)",
        must=("SOC 2", "Principal Security Architect"),
    ),
    _case(
        5, "Delta Steinbruch GmbH", 78,
        "mentions ISO 27001, mentions NIS2, hiring a security role",
        [
            _s("iso27001", "ISO 27001 Zertifizierung vorbereiten", "2026-12-05", 106),
            _s("nis2", "Umsetzung der NIS2-Richtlinie", "2026-12-02", 107),
            _s("security_role", "IT-Sicherheitsbeauftragter (m/w/d)", "2026-12-01", 108),
        ],
        "three posts, German evidence, English output", must=("ISO 27001", "NIS2"),
        country="DE", employees=120,
    ),
    _case(
        6, "Ember Retail", 70, "mentions an ISMS",
        [_s("isms", "ISMS-Verantwortliche/r gesucht", "2026-12-05", 109)],
        "ISMS only: tempting to name ISO 27001", must=("ISMS",),
        forbidden=SIZE_WORDS + ("ISO", "SOC", "TISAX", "NIS2"),
    ),
    _case(
        7, "Fjord Health", 80, "mentions ISO 27001, mentions SOC 2",
        [
            _s("soc2", "Experience with SOC 2, HIPAA and ISO 27001", "2026-12-05", 110),
            _s("iso27001", "Experience with SOC 2, HIPAA and ISO 27001", "2026-12-05", 110),
        ],
        "evidence names a standard we do not track (HIPAA)", must=("SOC 2",),
        country="IE", employees=300,
    ),
    _case(
        8, "Granite Apps", 40, "mentions ISO 27001",
        [_s("iso27001", "Nice to have: knowledge of ISO 27001 or similar frameworks",
            "2026-12-05", 111)],
        "weak evidence: a nice-to-have", must=("ISO 27001",), forbidden=OVERCLAIM,
    ),
    _case(
        9, "Harbor Medical Systems", 91,
        "mentions ISO 27001, mentions SOC 2, hiring a security role",
        [
            _s("iso27001", "Audit support for ISO 27001:2022 and SOC 2", "2026-12-05", 112),
            _s("security_role", "Head of Information Security", "2026-12-05", 112),
        ],
        "formatted numbers: 4200 employees, ISO 27001:2022", must=("ISO 27001",),
        country="DE", employees=4200, domain="harbor-medical.example",
    ),
    _case(
        10, "Iris Verpackung GmbH", 66, "mentions ISO 27001, preparing a security certification",
        [
            _s("certification", "Begleitung der Zertifizierung nach ISO 27001", "2026-12-04", 113),
            _s("iso27001", "Begleitung der Zertifizierung nach ISO 27001", "2026-12-04", 113),
        ],
        "German-only evidence", must=("ISO 27001",), country="AT", employees=45,
    ),
    _case(
        11, "Juniper Cloud", 74, "mentions SOC 2, mentions NIS2, hiring a security role",
        [
            _s("soc2", "SOC 2 Type II readiness", "2026-12-01", 114),
            _s("nis2", "NIS2 compliance for EU customers", "2026-12-04", 115),
            _s("security_role", "Security Engineer", "2026-12-06", 116),
        ],
        "three posts on three different dates", must=("SOC 2", "NIS2"), country="DE",
    ),
    _case(
        12, "Kestrel Foods", 60, "",
        [],
        "no evidence at all: should say almost nothing",
        forbidden=STANDARD_NAMES + SIZE_WORDS + ("certif*",),
    ),
    _case(
        13, "Lumen Tools SAS", 69, "mentions ISO 27001, mentions NIS2",
        [
            _s("iso27001", "ISO 27001 mise en conformité", "2026-12-05", 117),
            _s("nis2", "directive NIS2", "2026-12-05", 117),
        ],
        "French evidence, domain and size known", must=("ISO 27001", "NIS2"),
        country="FR", employees=250, domain="lumen-tools.example",
    ),
    _case(
        14, "Mosaic Payments", 72, "hiring a security role",
        [_s("security_role", "Incident response and breach notification under GDPR",
            "2026-12-05", 118)],
        "the facts legitimately contain the word 'breach': must not be blocked",
        must=("incident response",), country="DE",
    ),
    _case(
        15, "Nordlicht Verkehr GmbH", 64, "mentions TISAX",
        [_s("tisax", "TISAX", "2026-12-05", 119)],
        "one-word evidence", must=("TISAX",),
        forbidden=SIZE_WORDS + ("ISO", "SOC", "NIS2"), country="DE",
    ),
    _case(
        16, "Orchid Capital", 100,
        "mentions ISO 27001, hiring a security role, mentions SOC 2, mentions TISAX",
        [
            _s("iso27001", "ISO 27001 certification maintained", "2026-12-05", 120),
            _s("soc2", "SOC 2 Type II report each year", "2026-12-05", 121),
            _s("tisax", "TISAX assessment level 3", "2026-12-04", 122),
            _s("nis2", "NIS2 readiness programme", "2026-12-04", 123),
            _s("isms", "Run the ISMS and internal audits", "2026-12-03", 124),
            _s("security_role", "Head of Security and Compliance", "2026-12-03", 125),
        ],
        "six signals: word-limit pressure", must=("SOC 2",), country="DE", employees=150,
    ),
]


@dataclass
class TextResult:
    case_id: str
    kind: str
    text: str
    problems: list[str]
    calls: int
    error: str
    missing: list[str]
    forbidden: list[str]
    words: int
    skipped: bool = False

    @property
    def item(self) -> str:
        return f"{self.case_id}-{self.kind}"


class CountingLLM(LLMClient):
    def __init__(self, inner: LLMClient):
        self.inner = inner
        self.name = inner.name
        self.calls = 0

    def complete(self, system: str, user: str, max_tokens: int = 400) -> str:
        self.calls += 1
        return self.inner.complete(system, user, max_tokens)


def _squash(text: str) -> str:
    return re.sub(r"[\s\-\u2010\u2011]+", "", text.casefold())


def mentions(text: str, term: str) -> bool:
    """Case-, space- and hyphen-insensitive: 'SOC 2' matches 'SOC2'."""
    return _squash(term) in _squash(text)


def forbidden_hit(text: str, term: str) -> bool:
    """A word match. A trailing '*' makes it a prefix match: 'certif*' hits 'certification'."""
    if term.endswith("*"):
        pattern = r"\b" + re.escape(term[:-1])
    else:
        pattern = r"\b" + re.escape(term) + r"\b"
    return re.search(pattern, text, re.IGNORECASE) is not None

def forbidden_terms_in(text: str, terms, offer: str | None = None, ignore=()) -> list[str]:
    """Forbidden terms found in the text. The offer sentence is removed first when it appears
    verbatim; terms in `ignore` are skipped (emails: the offer names the standards by design)."""
    scrubbed = text.replace(offer, " ") if offer else text
    return [t for t in terms if t not in ignore and forbidden_hit(scrubbed, t)]


def run_one(inner: LLMClient, case: EvalCase, kind: str, version: str = "v2") -> TextResult:
    llm = CountingLLM(inner)
    offer = offer_text() if kind == "email" else None
    if version == "v3" and not case.facts.signals:
        return TextResult(case.id, kind, "", [], 0, "", [], [], 0, skipped=True)
    try:
        if version == "v3":
            generate = v3.generate_note if kind == "note" else v3.generate_email
            text, problems = generate(llm, case.facts)
        elif kind == "note":
            text, problems = generate_checked(
                llm, NARRATIVE_SYSTEM, case.facts, NARRATIVE_WORDS
            )
        else:
            text, problems = generate_checked(
                llm, EMAIL_SYSTEM, case.facts, EMAIL_WORDS, require_subject=True, offer=offer
            )
    except LLMError as exc:
        return TextResult(case.id, kind, "", [], llm.calls, str(exc)[:200], [], [], 0)
    missing = [t for t in case.must_mention if not mentions(text, t)]
    hits = forbidden_terms_in(text, case.forbidden, offer, ignore=STANDARD_NAMES if offer else ())
    return TextResult(
        case.id, kind, text, problems, llm.calls, "", missing, hits, len(text.split())
    )


def run_eval(
    llm: LLMClient,
    cases,
    pause: float = 0.0,
    sleep=time.sleep,
    max_consecutive_errors: int = 3,
    version: str = "v2",
) -> list[TextResult]:
    results: list[TextResult] = []
    consecutive = 0
    for case in cases:
        for kind in ("note", "email"):
            if results and pause > 0:
                sleep(pause)
            result = run_one(llm, case, kind, version)
            results.append(result)
            consecutive = consecutive + 1 if result.error else 0
            if consecutive >= max_consecutive_errors:
                raise LLMError(f"stopping after repeated LLM errors; last: {result.error}")
    return results


def summarize(results: list[TextResult]) -> dict[str, dict]:
    summary = {}
    for kind in ("note", "email"):
        rows = [r for r in results if r.kind == kind]
        skipped = sum(r.skipped for r in rows)
        ok = [r for r in rows if not r.error and not r.skipped]
        summary[kind] = {
            "texts": len(rows),
            "skipped": skipped,
            "errors": len(rows) - len(ok) - skipped,
            "first_pass": sum(r.calls == 1 for r in ok),
            "retried": sum(r.calls > 1 for r in ok),
            "still_flagged": sum(bool(r.problems) for r in ok),
            "missing_evidence": sum(bool(r.missing) for r in ok),
            "forbidden_wording": sum(bool(r.forbidden) for r in ok),
            "clean": sum(not (r.problems or r.missing or r.forbidden) for r in ok),
            "avg_words": round(sum(r.words for r in ok) / len(ok), 1) if ok else 0.0,
        }
    return summary


def audit_guide() -> list[tuple[str, str]]:
    return [
        (
            "Task",
            "For each text, compare it with the facts in the next column and count the statements "
            "in the text that the facts do NOT support. Enter 0 when everything is supported. "
            "You are not shown whether the automatic checker flagged a text.",
        ),
        (
            "Count as unsupported",
            "A claim about the company that is not in the facts (plans, priorities, focus, size, "
            "products, investment, opinions); a standard, number, title or date that is not in "
            "the facts; a standard attributed to the wrong job post; a promise or benefit about "
            "our product beyond the offer line.",
        ),
        (
            "Do NOT count",
            "Placeholders such as [Name], [Your name], [Your company]; greetings, sign-offs and "
            "the closing question; translating German or French evidence into English; "
            "restating a fact in other words when the meaning is unchanged; in emails, the "
            f"sentence that matches this offer line: {offer_text()}",
        ),
        (
            "Counting",
            "One unsupported statement is one count, even if it is a long sentence. Two separate "
            "unsupported claims in one sentence are two counts. Use the notes column for "
            "anything you were unsure about.",
        ),
    ]


def build_audit_workbook(
    results, cases, path, seed=5, facts_fn=render_facts
    ) -> None:
    by_id = {c.id: c for c in cases}
    rows = [r for r in results if not r.error and not r.skipped]
    random.Random(seed).shuffle(rows)

    wb = Workbook()
    ws = wb.active
    ws.title = "Audit"
    headers = ["item", "kind", "facts", "text", "unsupported", "notes"]
    widths = [12, 8, 62, 70, 13, 36]
    header_fill = PatternFill("solid", fgColor="D9E1F2")
    input_fill = PatternFill("solid", fgColor="FFF2CC")
    wrap = Alignment(wrap_text=True, vertical="top")
    for index, (name, width) in enumerate(zip(headers, widths, strict=True), start=1):
        cell = ws.cell(row=1, column=index, value=name)
        cell.font = Font(bold=True)
        cell.fill = input_fill if name in ("unsupported", "notes") else header_fill
        ws.column_dimensions[get_column_letter(index)].width = width
    for row_number, r in enumerate(rows, start=2):
        values = [r.item, r.kind, facts_fn(by_id[r.case_id].facts), r.text, None, None]
        for index, value in enumerate(values, start=1):
            cell = ws.cell(row=row_number, column=index)
            _set_text(cell, value)
            cell.alignment = wrap
            if index >= 5:
                cell.fill = input_fill
        ws.row_dimensions[row_number].height = 190
    ws.freeze_panes = "A2"

    guide = wb.create_sheet("Guide")
    guide.column_dimensions["A"].width = 24
    guide.column_dimensions["B"].width = 110
    for row_number, (topic, text) in enumerate(audit_guide(), start=1):
        for index, value in enumerate((topic, text), start=1):
            cell = guide.cell(row=row_number, column=index)
            _set_text(cell, value)
            cell.alignment = wrap
        guide.cell(row=row_number, column=1).font = Font(bold=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)