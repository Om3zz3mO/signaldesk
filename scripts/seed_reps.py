import os

from sqlalchemy import select
from sqlalchemy.orm import Session

from signaldesk.db.models import Rep
from signaldesk.db.session import make_engine


def specs() -> list[dict]:
    return [
        {"name": "Me", "chat": os.environ.get("TELEGRAM_CHAT_ID"),
         "countries": ["DE", "AT", "CH"], "languages": ["de", "en"], "capacity": 5},
        {"name": "Anna (fake)", "chat": None,
         "countries": ["NL", "BE", "FR", "LU"], "languages": ["en", "fr", "nl"], "capacity": 5},
        {"name": "Luca (fake)", "chat": None,
         "countries": [], "languages": ["en"], "capacity": 5},  # global: everything else
    ]


def main() -> None:
    with Session(make_engine()) as session:
        for spec in specs():
            rep = session.scalar(select(Rep).where(Rep.name == spec["name"]))
            if rep is None:
                rep = Rep(name=spec["name"])
                session.add(rep)
            rep.countries = spec["countries"]
            rep.languages = spec["languages"]
            rep.capacity = spec["capacity"]
            if spec["chat"]:
                rep.telegram_chat_id = spec["chat"]
        session.commit()
        print(f"{len(list(session.scalars(select(Rep))))} reps configured")


if __name__ == "__main__":
    main()