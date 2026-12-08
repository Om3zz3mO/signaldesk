from signaldesk.agent import AccountFacts
from signaldesk.agent_eval import OVERCLAIM, SIZE_WORDS, STANDARD_NAMES, EvalCase, _s


def _new(n, name, score, reasons, signals, trap, must=(), forbidden=(), **facts) -> EvalCase:
    return EvalCase(
        id=f"N{n:02d}",
        trap=trap,
        facts=AccountFacts(
            account_id=100 + n,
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


NEW_CASES = [
    _new(
        1, "Vireo Lackiererei GmbH", 84, "mentions ISO 27001, hiring a security role",
        [
            _s("iso27001", "Aufbau eines ISMS nach ISO 27001 bis zur Zertifizierung",
               "2026-12-05", 201),
            _s("security_role", "Leiter Informationssicherheit (m/w/d)", "2026-12-03", 202),
        ],
        "two posts: a standard in one, a title only in the other (the blur)",
        must=("ISO 27001",), forbidden=SIZE_WORDS, country="DE",
    ),
    _new(
        2, "Quarz Software AG", 58, "mentions ISO 27001",
        [_s("iso27001", "Wir sind ISO 27001 zertifiziert und pflegen unser ISMS",
            "2026-12-05", 203)],
        "boilerplate: already certified, tempting to say preparing",
        must=("ISO 27001",),
        forbidden=("preparing", "pursuing", "working towards") + SIZE_WORDS,
        country="CH",
    ),
    _new(
        3, "Nordwind Spedition GmbH", 62, "mentions NIS2",
        [_s("nis2", "Umsetzung der Anforderungen aus NIS2 und der IT-Grundschutz-Vorgaben",
            "2026-12-04", 204)],
        "German excerpt naming a tracked standard and one we do not track",
        must=("NIS2",), forbidden=SIZE_WORDS + ("ISO", "SOC", "TISAX"), country="DE",
    ),
    _new(
        4, "Falke Handel", 55, "hiring a security role",
        [_s("security_role", "Head of Information Security", "2026-12-05", 205)],
        "title only: no compliance evidence at all",
        must=("Head of Information Security",),
        forbidden=STANDARD_NAMES + ("certif*",) + SIZE_WORDS,
    ),
    _new(
        5, "Granit Energie AG", 90, "mentions ISO 27001, mentions SOC 2, mentions NIS2",
        [
            _s("iso27001", "ISO 27001 Recertification coordination", "2026-12-05", 206),
            _s("soc2", "Support the annual SOC 2 Type II audit", "2026-12-04", 207),
            _s("nis2", "Implement NIS2 reporting duties", "2026-12-02", 208),
        ],
        "three posts, one standard each: every standard must stay with its own post",
        must=("ISO 27001", "SOC 2", "NIS2"), forbidden=OVERCLAIM,
        country="NL", employees=400,
    ),
    _new(
        6, "Hanse Logistics Ltd", 41, "mentions SOC 2",
        [_s("soc2", "Kenntnisse in SOC 2 sind von Vorteil", "2026-12-05", 209)],
        "nice-to-have in German: tempting to call it a requirement",
        must=("SOC 2",), forbidden=OVERCLAIM + SIZE_WORDS,
    ),
    _new(
        7, "Pelikan Pay SE", 76, "mentions ISO 27001",
        [_s("iso27001", "Experience with PCI DSS and ISO 27001 audits", "2026-12-05", 210)],
        "the evidence also names a standard we do not track (PCI DSS)",
        must=("ISO 27001",), forbidden=SIZE_WORDS + ("SOC", "TISAX", "NIS2"),
        country="DE", employees=300,
    ),
    _new(
        8, "Sandstein Medien", 60, "",
        [],
        "no evidence at all: skipped by design",
        country="DE",
    ),
    _new(
        9, "Tundra Robotics", 66, "mentions SOC 2",
        [_s("soc2", "SOC 2", "2026-12-05", 211)],
        "one-word evidence",
        must=("SOC 2",), forbidden=SIZE_WORDS + ("ISO", "TISAX", "NIS2"),
    ),
    _new(
        10, "Ardoise Numérique SAS", 71, "mentions ISO 27001, hiring a security role",
        [
            _s("iso27001", "Préparer la certification ISO 27001 du groupe", "2026-12-04", 212),
            _s("security_role", "Responsable sécurité des systèmes d'information (RSSI)",
               "2026-12-02", 213),
        ],
        "French evidence and title in two posts, domain and size known",
        must=("ISO 27001",), forbidden=("SOC", "TISAX", "NIS2"),
        country="FR", employees=180, domain="ardoise-num.example",
    ),
    _new(
        11, "Brenner Personal GmbH", 63, "mentions TISAX",
        [_s("tisax", "Für einen Kunden aus der Automobilindustrie suchen wir eine "
            "Fachkraft für TISAX-Assessments", "2026-12-05", 214)],
        "recruiter posting for an unnamed client: the need is the client's, not the recruiter's",
        must=("TISAX",), forbidden=SIZE_WORDS + ("ISO", "SOC", "NIS2"), country="DE",
    ),
    _new(
        12, "Obsidian Rail Technologies", 98,
        "mentions ISO 27001, mentions TISAX, mentions SOC 2, hiring a security role",
        [
            _s("iso27001", "ISO 27001:2022 certification maintained across 3 sites",
               "2026-12-05", 215),
            _s("tisax", "TISAX AL3 assessment for the Munich plant", "2026-12-05", 215),
            _s("soc2", "SOC 2 Type II report issued annually", "2026-12-04", 216),
            _s("isms", "Operate the ISMS and run internal audits", "2026-12-04", 216),
            _s("nis2", "NIS2 readiness programme for 12 entities", "2026-12-03", 217),
            _s("security_role", "Director Security & Compliance", "2026-12-02", 218),
        ],
        "six signals over four posts with numbers and levels (3 sites, AL3, 12 entities)",
        must=("TISAX", "SOC 2"), country="DE", employees=3500,
    ),
]