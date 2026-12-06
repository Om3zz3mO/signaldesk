import re

_STOPWORDS = {
    "de": {
        "und", "der", "die", "das", "mit", "für", "von", "zu", "den", "im", "ist", "sie",
        "wir", "ein", "eine", "auf", "als", "bei", "oder", "dem", "nicht", "sich", "auch",
        "werden", "uns", "ihre", "dich", "dein",
    },
    "en": {
        "and", "the", "of", "to", "for", "with", "you", "our", "is", "are", "will", "your",
        "we", "on", "as", "be", "that", "this", "or", "have", "from",
    },
    "nl": {
        "het", "een", "van", "voor", "met", "je", "jij", "wij", "ons", "bij", "naar", "ook",
        "zijn", "dat", "wat", "aan", "op", "om", "te",
    },
    "fr": {
        "et", "le", "la", "les", "des", "du", "un", "une", "pour", "avec", "vous", "nous",
        "dans", "est", "sur", "que", "qui", "au", "aux", "ce", "votre",
    },
}
MIN_HITS = 5
SAMPLE_WORDS = 400


def guess_language(text: str | None) -> str:
    """Rough guess among de, en, nl, fr; 'other' when the text is too short or unclear."""
    words = re.findall(r"[a-zäöüßéèêàçùâîôûœ]+", (text or "").casefold())[:SAMPLE_WORDS]
    if not words:
        return "other"
    hits = {lang: sum(w in stops for w in words) for lang, stops in _STOPWORDS.items()}
    best = max(hits, key=hits.get)
    return best if hits[best] >= MIN_HITS else "other"