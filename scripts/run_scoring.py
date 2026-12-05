import logging

from sqlalchemy.orm import Session

from signaldesk.db.session import make_engine
from signaldesk.transform.score import score_all


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    with Session(make_engine()) as session:
        n = score_all(session)
    print(f"{n} new score rows")


if __name__ == "__main__":
    main()