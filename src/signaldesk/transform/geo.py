import re
import unicodedata

COUNTRY_WORDS = {
    "deutschland": "DE", "germany": "DE", "osterreich": "AT", "austria": "AT",
    "schweiz": "CH", "switzerland": "CH", "suisse": "CH", "netherlands": "NL",
    "the netherlands": "NL", "nederland": "NL", "belgium": "BE", "belgique": "BE",
    "france": "FR", "frankreich": "FR", "luxembourg": "LU", "spain": "ES",
    "italy": "IT", "poland": "PL", "ireland": "IE", "sweden": "SE",
    "denmark": "DK", "finland": "FI", "portugal": "PT",
}

_CITY_LISTS = {
    "DE": "berlin, hamburg, munchen, munich, koln, cologne, frankfurt, frankfurt am main, "
    "stuttgart, dusseldorf, leipzig, dresden, hannover, nurnberg, nuremberg, bremen, "
    "dortmund, essen, bonn, karlsruhe, mannheim, mainz, wiesbaden, augsburg, freiburg, "
    "heidelberg, offenburg, potsdam, kiel, rostock, ulm, regensburg, darmstadt",
    "AT": "wien, vienna, graz, linz, salzburg, innsbruck, klagenfurt",
    "CH": "zurich, bern, basel, geneva, genf, lausanne, luzern, lucerne, winterthur, "
    "st. gallen, zug, lugano",
    "NL": "amsterdam, rotterdam, utrecht, den haag, the hague, eindhoven, groningen, delft",
    "FR": "paris, lyon, marseille, toulouse, nantes, bordeaux, lille",
}

CITIES = {
    city.strip(): country for country, names in _CITY_LISTS.items() for city in names.split(",")
}


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).casefold()


def guess_country(location: str | None) -> str | None:
    """Best-effort ISO country code from a job location. Returns None when unsure."""
    if not location:
        return None
    pieces = re.split(r"[,/;()|\u2013\u2014-]+", _fold(location))
    parts = [re.sub(r"\s+", " ", p).strip() for p in pieces]
    parts = [p for p in parts if p]
    for part in parts:
        if part in COUNTRY_WORDS:
            return COUNTRY_WORDS[part]
    for part in parts:
        if part in CITIES:
            return CITIES[part]
    return None