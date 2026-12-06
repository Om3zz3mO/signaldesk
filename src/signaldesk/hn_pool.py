import random
import re
from collections.abc import Iterable
from datetime import UTC, datetime

from signaldesk.ingest.base import JobPost
from signaldesk.transform.normalize import normalize_name
from signaldesk.transform.signals import extract_signals

BROAD = re.compile(
    r"security|compliance|\bsoc ?2\b|\biso\b|gdpr|privacy|audit|infosec|\bciso\b|governance"
    r"|\brisk\b|hipaa|\bpci\b|\bnis2?\b|tisax|isms|certif",
    re.IGNORECASE,
)


def _when(post: JobPost) -> datetime:
    return post.posted_at or datetime.min.replace(tzinfo=UTC)


def post_key(post: JobPost) -> str:
    """Identity for repost detection: the normalised company, else the start of the text."""
    name = normalize_name(post.company_name) if post.company_name else ""
    if name:
        return f"c:{name}"
    return "t:" + " ".join(post.description.casefold().split())[:120]


def dedupe_latest(posts: Iterable[JobPost]) -> list[JobPost]:
    """Companies repost near-identical text every month: keep only the newest post of each."""
    newest: dict[str, JobPost] = {}
    for post in posts:
        key = post_key(post)
        current = newest.get(key)
        if current is None or _when(post) >= _when(current):
            newest[key] = post
    return sorted(newest.values(), key=lambda p: (_when(p), p.external_id))


def drop_gold_companies(
    posts: Iterable[JobPost], gold_companies: Iterable[str]
) -> tuple[list[JobPost], list[JobPost]]:
    """Leak guard: remove posts from any company that appears in the gold set."""
    blocked = {n for n in (normalize_name(c) for c in gold_companies) if n}
    kept: list[JobPost] = []
    dropped: list[JobPost] = []
    for post in posts:
        name = normalize_name(post.company_name) if post.company_name else ""
        (dropped if name and name in blocked else kept).append(post)
    return kept, dropped


def is_broad(post: JobPost) -> bool:
    text = f"{post.title}\n{post.description}"
    return bool(BROAD.search(text)) or bool(extract_signals(post.title, post.description))


def select_pool(
    posts: list[JobPost], seed: int = 42, max_random: int = 800
) -> list[tuple[JobPost, str]]:
    """Every security-related post, plus an equal-sized random sample of the rest."""
    broad = [p for p in posts if is_broad(p)]
    rest = [p for p in posts if not is_broad(p)]
    rng = random.Random(seed)
    chosen = rng.sample(rest, min(len(rest), len(broad), max_random))
    selected = [(p, "broad") for p in broad] + [(p, "random") for p in chosen]
    rng.shuffle(selected)
    return selected