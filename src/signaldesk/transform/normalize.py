import hashlib
import re
import unicodedata

import tldextract

# Use the bundled public-suffix snapshot so results are identical offline and in CI.
_extract = tldextract.TLDExtract(suffix_list_urls=())

LEGAL_TOKENS = {
    "gmbh", "mbh", "ag", "ug", "kg", "ohg", "se", "ltd", "limited", "llc", "inc",
    "corp", "corporation", "co", "bv", "nv", "sa", "sarl", "plc", "and",
}


def normalize_name(name: str) -> str:
    """Lowercase, drop accents and punctuation, strip trailing legal suffixes."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
    text = text.replace("&", " and ").replace(".", "")
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    tokens = text.split()
    stripped = list(tokens)
    while stripped and stripped[-1] in LEGAL_TOKENS:
        stripped.pop()
    return " ".join(stripped or tokens)


def normalize_domain(value: str | None) -> str | None:
    """Return the registrable domain (e.g. acme.co.uk) from a URL or hostname."""
    if not value or not value.strip():
        return None
    ext = _extract(value.strip())
    if not ext.domain or not ext.suffix:
        return None
    return f"{ext.domain}.{ext.suffix}".lower()


def account_key(name: str, domain: str | None) -> str:
    """Stable ID: hash of the normalized domain, else of the normalized name."""
    dom = normalize_domain(domain)
    basis = f"d:{dom}" if dom else f"n:{normalize_name(name)}"
    return hashlib.sha256(basis.encode()).hexdigest()[:16]