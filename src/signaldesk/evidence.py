import re

from rapidfuzz import fuzz

CLOSE = 90


def loose(text: str | None) -> str:
    """Casefold and drop punctuation, so only the words are compared."""
    return " ".join(re.sub(r"\W+", " ", (text or "").casefold()).split())


def fragments(quote: str | None) -> list[str]:
    parts = re.split(r"\.\.\.|\u2026", quote or "")
    return [p for p in (loose(x) for x in parts) if p]


def match_level(quote: str | None, post_text: str | None) -> tuple[str, int]:
    """How well a model's evidence quote matches the post: exact, close, missing or empty."""
    parts = fragments(quote)
    if not parts:
        return "empty", 0
    text = loose(post_text)
    padded = f" {text} "
    if all(f" {p} " in padded for p in parts):
        return "exact", 100
    score = round(fuzz.partial_ratio(" ".join(parts), text))
    return ("close" if score >= CLOSE else "missing"), score