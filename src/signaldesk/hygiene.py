import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    name: str
    pattern: re.Pattern[str]
    severity: str  # "high": fix or rotate. "review": a person decides.


def _rule(name: str, pattern: str, severity: str = "high", flags: int = 0) -> Rule:
    return Rule(name, re.compile(pattern, flags), severity)


RULES = [
    _rule(
        "database URL with a real-looking password",
        r"postgres(?:ql)?(?:\+\w+)?://[^\s:@/]+:[^\s@/]{12,}@[^\s/]+",
    ),
    _rule("Telegram bot token", r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    _rule("Groq API key", r"\bgsk_[A-Za-z0-9]{20,}"),
    _rule("Anthropic API key", r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    _rule("OpenAI-style API key", r"\bsk-[A-Za-z0-9]{32,}"),
    _rule("Salesforce consumer key", r"\b3MVG9[A-Za-z0-9._-]{30,}"),
    _rule("private key block", r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    _rule("AWS access key", r"\bAKIA[0-9A-Z]{16}\b"),
    _rule("Kaggle key", r"(?i)kaggle_key\s*[:=]\s*['\"]?[0-9a-f]{32}\b"),
    _rule(
        "quoted secret assignment",
        r"(?i)\b(?:secret|token|password|api[_-]?key)\w*\s*[:=]\s*['\"][A-Za-z0-9_\-./+]{20,}['\"]",
        "review",
    ),
    _rule("long hex string", r"\b[0-9a-fA-F]{64}\b", "review"),
    _rule(
        "personal email address",
        r"\b[A-Za-z0-9._%+-]+@(?:gmail|googlemail|outlook|hotmail|yahoo|icloud|proton(?:mail)?)"
        r"\.(?:com|me)\b",
        "review",
        re.IGNORECASE,
    ),
    _rule(
        "Salesforce username", r"[\w.+-]+@(?:agentforce\.com|orgfarm\.salesforce\.com)", "review"
    ),
    _rule("Salesforce org URL", r"[\w-]+(?:\.develop)?\.my\.salesforce\.com", "review"),
    _rule(
        "Neon host",
        r"\bep-[a-z]+-[a-z]+-[a-z0-9]{6,}[a-z0-9.-]*\.neon\.tech",
        "review",
    ),
]

RISKY_SUFFIXES = (".xlsx", ".jsonl", ".npz", ".pem", ".key", ".p12", ".sqlite", ".db")


def redact(text: str) -> str:
    """Show enough to recognise a match without exposing it."""
    return f"{text[:4]}... ({len(text)} chars)"


def scan_line(line: str) -> list[tuple[Rule, str]]:
    hits = []
    for rule in RULES:
        match = rule.pattern.search(line)
        if match:
            hits.append((rule, redact(match.group(0))))
    return hits


def is_risky_path(path: str) -> str | None:
    """A reason this file should never have been committed, or None."""
    name = path.rsplit("/", 1)[-1]
    if path.startswith("data/"):
        return "inside data/, where raw text and workbooks live"
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return "environment file"
    if name == "kaggle.json":
        return "Kaggle credentials file"
    if name.startswith("predictions_"):
        return "model predictions (contain quotes from posts)"
    if name.endswith(RISKY_SUFFIXES):
        return f"file type {name[name.rfind('.'):]}"
    return None


SHINGLE = 8


def tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def shingles(text: str, size: int = SHINGLE) -> set[str]:
    words = tokens(text)
    return {" ".join(words[i : i + size]) for i in range(len(words) - size + 1)}


def overlap(line: str, corpus: set[str], size: int = SHINGLE) -> bool:
    """True when the line repeats a run of `size` consecutive words found in the corpus."""
    words = tokens(line)
    return any(" ".join(words[i : i + size]) in corpus for i in range(len(words) - size + 1))