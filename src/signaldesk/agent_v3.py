import re
from dataclasses import dataclass

from signaldesk.agent import AccountFacts, SignalFact, check_text, offer_text
from signaldesk.llm import LLMClient

NARRATIVE_WORDS = 90
PARAGRAPH_WORDS = 60
MAX_SUBJECT_TITLE = 70
CLOSING = "Would you be open to a brief conversation to see if this is relevant?"

NARRATIVE_SYSTEM = (
    "You help a sales rep decide whether to call a company about security-compliance "
    "software. Write a short note on why this company may be worth a call. The facts list "
    "each job post separately. Attribute a standard or a role only to the post under which "
    "it is listed, and never combine items from different posts into one claim. A line "
    "marked 'title' is the post's title; a line marked 'excerpt' is text taken from the "
    "post, not its title. State ONLY what the facts say, close to their wording: which "
    "standard or role appears in which post, and when. Do not interpret what the postings "
    "say about the company's plans, priorities, focus or investment. Do not invent numbers, "
    "names, events, products or opinions. If a fact is missing, say nothing about it. "
    f"Maximum {NARRATIVE_WORDS} words. Plain text only: no markdown, no headings, no bullets."
)
EMAIL_SYSTEM = (
    "You write ONE paragraph for the middle of a first-touch email to the person "
    "responsible for security or compliance at a company. Code adds the subject, the "
    "greeting, our offer, the closing question and the sign-off, so write none of those. "
    "Start with 'I noticed'. Say only what the facts say about the company's public job "
    "posts. Attribute each standard or role only to the post under which it is listed and "
    "never combine items from different posts. A line marked 'title' is the post's title; "
    "a line marked 'excerpt' is text taken from the post, not its title. Do not interpret "
    "plans or priorities, do not describe our company or product, do not ask a question, "
    "no flattery, no numbers that are not in the facts. "
    f"Maximum {PARAGRAPH_WORDS} words, plain text."
)

GREETING = re.compile(r"^\s*(hi|hello|dear|hey)\b", re.IGNORECASE)
PLACEHOLDER = re.compile(r"\[(name|your name|your company)\]", re.IGNORECASE)

REQUIREMENT = re.compile(
    r"\b(requirement\w*|required|requires|mandatory|must[- ]have|obligat\w*)\b", re.IGNORECASE
)


@dataclass(frozen=True)
class PostFacts:
    url: str
    date: str
    signals: tuple[SignalFact, ...]


def group_posts(signals) -> list[PostFacts]:
    """Group evidence by job post (its URL). Evidence without a URL stays separate."""
    groups: dict[str, list[SignalFact]] = {}
    for index, signal in enumerate(signals):
        groups.setdefault(signal.evidence_url or f"no-url-{index}", []).append(signal)
    return [
        PostFacts(
            "" if key.startswith("no-url-") else key,
            max(s.detected_on for s in items),
            tuple(items),
        )
        for key, items in groups.items()
    ]


def facts_text_v3(f: AccountFacts, show_urls: bool = True) -> str:
    employees = f.employee_count if f.employee_count is not None else "unknown"
    lines = [
        f"Company: {f.name}",
        f"Website: {f.domain or 'unknown'}",
        f"Country: {f.country or 'unknown'}",
        f"Employees: {employees}",
        f"Score: {f.score}/100 ({f.reasons or 'no reasons recorded'})",
    ]
    posts = group_posts(f.signals)
    if not posts:
        lines.append("Job posts: none recorded")
    for number, post in enumerate(posts, start=1):
        where = f" {post.url}" if post.url and show_urls else ""
        lines.append(f"Job post {number}, dated {post.date}{where}:")
        for s in post.signals:
            label = "title" if s.type == "security_role" else f"excerpt ({s.type})"
            lines.append(f'  - {label}: "{s.evidence_text}"')
    return "\n".join(lines)


def user_prompt_v3(f: AccountFacts) -> str:
    return f"Facts:\n{facts_text_v3(f, show_urls=False)}\n\nWrite it now."


def build_subject(facts: AccountFacts) -> str:
    """Built in code from the first role title, so the model cannot overclaim in it."""
    for post in group_posts(facts.signals):
        for s in post.signals:
            title = " ".join((s.evidence_text or "").split())
            if s.type == "security_role" and title:
                if len(title) <= MAX_SUBJECT_TITLE:
                    return f"Your {title} job post"
                return "Your recent job post"
    return "Your recent job post"


def assemble_email(subject: str, paragraph: str, offer: str) -> str:
    body = " ".join(paragraph.split())
    return (
        f"Subject: {subject}\n\nHi [Name],\n\n{body}\n\n{offer}\n\n{CLOSING}\n\n"
        "Best,\n[Your name]\n[Your company]"
    )


def requirement_problems(text: str, facts: AccountFacts) -> list[str]:
    facts_lower = facts_text_v3(facts).lower()
    for match in REQUIREMENT.finditer(text):
        if match.group(0).lower() not in facts_lower:
            return [f"calls something '{match.group(0)}' but the facts only show an excerpt"]
    return []


def check_paragraph(text: str, facts: AccountFacts) -> list[str]:
    """Grounding check against the facts only: the offer line is NOT an allowed source here."""
    problems = check_text(text, facts, PARAGRAPH_WORDS, facts_text_v3(facts))
    if "?" in text:
        problems.append("contains a question; the closing question is added by code")
    if GREETING.match(text) or text.lower().lstrip().startswith("subject:"):
        problems.append("contains a greeting or a subject line; code adds those")
    if PLACEHOLDER.search(text):
        problems.append("contains a placeholder; code adds those")
    return problems + requirement_problems(text, facts)


def generate_checked_v3(llm: LLMClient, system: str, facts: AccountFacts, check, max_tokens=400):
    """One answer, checked; if it fails, one retry that lists the problems."""
    user = user_prompt_v3(facts)
    text = llm.complete(system, user, max_tokens=max_tokens)
    problems = check(text)
    if problems:
        listed = "\n".join(f"- {p}" for p in problems)
        retry = (
            f"{user}\n\nYour previous answer had these problems:\n{listed}\n"
            "Write it again, fixing every problem and using only the facts above."
        )
        text = llm.complete(system, retry, max_tokens=max_tokens)
        problems = check(text)
    return text, problems


def generate_note(llm: LLMClient, facts: AccountFacts) -> tuple[str, list[str]]:
    def check(text: str) -> list[str]:
        problems = check_text(text, facts, NARRATIVE_WORDS, facts_text_v3(facts))
        return problems + requirement_problems(text, facts)

    return generate_checked_v3(llm, NARRATIVE_SYSTEM, facts, check)


def generate_email(
    llm: LLMClient, facts: AccountFacts, offer: str | None = None
) -> tuple[str, list[str]]:
    paragraph, problems = generate_checked_v3(
        llm, EMAIL_SYSTEM, facts, lambda t: check_paragraph(t, facts)
    )
    return assemble_email(build_subject(facts), paragraph, offer or offer_text()), problems