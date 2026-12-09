import argparse
import sys

from sqlalchemy.orm import Session

from signaldesk.db.session import make_engine
from signaldesk.demo import DEMO_NAME, reset_demo, seed_demo


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="remove what a demo run created")
    args = parser.parse_args()
    with Session(make_engine()) as session:
        if args.reset:
            print(f"reset {DEMO_NAME}: {reset_demo(session) or 'nothing to remove'}")
        else:
            account = seed_demo(session)
            print(f"seeded {account.name} (id {account.id}): synthetic, 2 signals, scored")
    return 0


if __name__ == "__main__":
    sys.exit(main())