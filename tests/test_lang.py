import pytest

from signaldesk.transform.lang import guess_language

GERMAN = (
    "Wir suchen eine Person für den Aufbau und die Pflege des "
    "Informationssicherheitsmanagements mit dem Ziel der Zertifizierung. "
    "Sie arbeiten im Team und werden von uns unterstützt."
)
ENGLISH = (
    "We are looking for a person to lead our security program and you will work "
    "with the team on the certification of our platform."
)
DUTCH = (
    "Wij zoeken een collega voor het beheer van de beveiliging bij ons en je werkt "
    "aan het project met ook de klant."
)
FRENCH = (
    "Nous recherchons une personne pour la gestion des risques avec les équipes et "
    "vous travaillez dans le cadre de la sécurité sur des projets que nous suivons."
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (GERMAN, "de"),
        (ENGLISH, "en"),
        (DUTCH, "nl"),
        (FRENCH, "fr"),
        ("", "other"),
        (None, "other"),
        ("12345 !!", "other"),
        ("Berlin", "other"),
    ],
)
def test_guess_language(text, expected):
    assert guess_language(text) == expected