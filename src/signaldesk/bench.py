import random
import re
import time
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from signaldesk.ingest.base import JobPost

SYLLABLES = (
    "ba ko lu me ri so ta ve na di fo gu ha je ki lo mu ne pa qu "
    "re si to ul vo wa xe yo ze an el in or us"
).split()
NOUNS = (
    "systems logistics software robotics energy mobility analytics cloud networks materials "
    "pharma foods capital medical automotive components solutions labs industries engineering "
    "payments security data devices textiles steel aviation marine retail consulting media "
    "telecom chemicals tools optics sensors drives controls packaging bio"
).split()
SUFFIXES = ("GmbH", "AG", "UG", "Ltd", "B.V.", "Inc.", "SE", "")
HOT_WORDS = ("global", "deutsche", "tech")
SUFFIX_PATTERN = re.compile(r"\s+(?:GmbH|AG|UG|Ltd|B\.V\.|Inc\.|SE)$")
LOCATIONS = ("Berlin", "München", "Wien", "Zürich", "Amsterdam", "Paris", "London", "Remote", None)

# (weight, title, description). Only the Security Lead template scores 60 or more.
TEMPLATES = (
    (35, "Security Engineer", "Join our platform team and build reliable software."),
    (35, "Backend Developer", "Wir bauen ISO 27001 auf und suchen Unterstützung."),
    (20, "Security Lead", "Aufbau von ISO 27001 und TISAX im Unternehmen."),
    (10, "Compliance Manager", "Preparing for SOC 2 Type II and NIS2 readiness."),
)


def make_names(n: int, rng: random.Random, hot_share: float = 0.06) -> list[str]:
    """n distinct company names. A few first words are 'hot': many companies share them."""
    names: list[str] = []
    seen: set[str] = set()
    while len(names) < n:
        if rng.random() < hot_share:
            base = f"{rng.choice(HOT_WORDS)} {''.join(rng.choices(SYLLABLES, k=5))}"
        else:
            base = f"{''.join(rng.choices(SYLLABLES, k=4))} {rng.choice(NOUNS)}"
        if base in seen:
            continue
        seen.add(base)
        names.append(f"{base.title()} {rng.choice(SUFFIXES)}".strip())
    return names


def make_variant(name: str, rng: random.Random) -> str:
    """Another spelling of the same company: new suffix, other case, or a typo in the last word."""
    kind = rng.choice(("suffix", "case", "typo"))
    base = SUFFIX_PATTERN.sub("", name)
    if kind == "case":
        return name.upper()
    if kind == "suffix":
        return f"{base} {rng.choice(SUFFIXES)}".strip()
    words = base.split()
    cut = len(words[-1]) // 2
    words[-1] = words[-1][:cut] + words[-1][cut + 1 :]
    return " ".join(words)


def build_posts(
    n: int, seed: int = 42, duplicate_share: float = 0.2, now: datetime | None = None
) -> list[JobPost]:
    """n synthetic job posts, each with at least one compliance signal."""
    rng = random.Random(seed)
    now = now or datetime.now(UTC)
    n_unique = min(n, max(1, round(n * (1 - duplicate_share))))
    names = make_names(n_unique, rng)
    companies = names + [make_variant(rng.choice(names), rng) for _ in range(n - n_unique)]
    rng.shuffle(companies)
    weights = [template[0] for template in TEMPLATES]
    posts = []
    for i, company in enumerate(companies):
        _, title, description = rng.choices(TEMPLATES, weights=weights)[0]
        posts.append(
            JobPost(
                source="synthetic",
                external_id=str(i),
                company_name=company,
                title=title,
                description=description,
                url=f"https://jobs.example/{i}",
                location=rng.choice(LOCATIONS),
                posted_at=now - timedelta(days=rng.randint(0, 60)),
            )
        )
    return posts


def time_limited(items: Iterable, seconds: float, clock=time.perf_counter) -> Iterator:
    """Yield items until the time budget runs out. The clock starts at the first item."""
    deadline = clock() + seconds
    for item in items:
        if clock() > deadline:
            return
        yield item


def check_bench_url(url: str) -> str:
    """Only a local database whose name ends in 'bench' is allowed: the benchmark drops tables."""
    parsed = urlparse(url)
    database = parsed.path.lstrip("/")
    if parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError(f"refusing to benchmark {parsed.hostname!r}: only localhost is allowed")
    if not database.endswith("bench"):
        raise ValueError(f"refusing database {database!r}: the name must end in 'bench'")
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def fmt_duration(seconds: float) -> str:
    if seconds < 10:
        return f"{seconds:.2f}s"
    if seconds < 120:
        return f"{seconds:.0f}s"
    if seconds < 7200:
        return f"{seconds / 60:.1f}min"
    return f"{seconds / 3600:.1f}h"