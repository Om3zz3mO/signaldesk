import hashlib
import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class DetectedSignal:
    type: str
    strength: int
    evidence_text: str
    matched: str


def _p(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# A topic word and a certification word near each other. "Zertifizierung" alone is far too
# generic (any job can mention a certificate), so it only counts next to a security topic.
_TOPIC = (
    r"(?:iso(?:[\s/\-]*iec)?[\s\-]*27\d{3}"
    r"|tisax\b|soc[\s\-]?2\b"
    r"|informationssicherheit\w*|information\s+security\b)"
)

_CERT = r"(?:zertifizier\w*|certif\w*)"
_NEAR = r"\W+(?:\w+\W+){0,4}?"

# (signal type, strength, pattern). Strengths line up with the scoring table in the plan.
RULES: list[tuple[str, int, re.Pattern[str]]] = [
    ("iso27001", 30, _p(r"(?<!\d)27001(?!\d)")),
    ("tisax", 30, _p(r"\btisax\b")),
    ("soc2", 25, _p(r"\bsoc[\s\-]?2\b")),
    ("nis2", 15, _p(r"\bnis[\s\-]?2\b")),
    ("isms", 20, _p(r"\bisms\b")),
    (
        "security_role",
        25,
        _p(
            r"\bciso\b"
            r"|\bchief\s+information\s+security\s+officer\b"
            r"|\b(?:informations|it[\s\-]?)sicherheitsbeauftragte[rn]?\b"
            r"|\b(?:information\s+|it\s+|cyber[\s\-]?)?security\s+"
            r"(?:engineer|lead|manager|officer|architect|analyst)\b"
        ),
    ),
    ("certification", 10, _p(rf"\b{_CERT}{_NEAR}{_TOPIC}|\b{_TOPIC}{_NEAR}{_CERT}")),
]


def _snippet(text: str, start: int, end: int, width: int = 70) -> str:
    chunk = text[max(0, start - width) : end + width]
    return re.sub(r"\s+", " ", chunk).strip()


TITLE_ONLY = {"security_role"}


def extract_signals(title: str, description: str) -> list[DetectedSignal]:
    """Return at most one signal per type, with a short evidence snippet."""
    title_text = unicodedata.normalize("NFKC", title)
    text = unicodedata.normalize("NFKC", f"{title}\n{description}")
    found: list[DetectedSignal] = []
    for signal_type, strength, pattern in RULES:
        source = title_text if signal_type in TITLE_ONLY else text
        match = pattern.search(source)
        if match:
            found.append(
                DetectedSignal(
                    type=signal_type,
                    strength=strength,
                    evidence_text=_snippet(source, match.start(), match.end()),
                    matched=match.group(0),
                )
            )
    return found


def make_dedupe_key(source: str, external_id: str, signal_type: str) -> str:
    """Stable key so re-running the pipeline never inserts the same signal twice."""
    return hashlib.sha256(f"{source}|{external_id}|{signal_type}".encode()).hexdigest()