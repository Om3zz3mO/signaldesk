import sys

from sqlalchemy.orm import Session

from signaldesk.crm.poller import poll_opportunities
from signaldesk.crm.salesforce import SalesforceClient
from signaldesk.db.session import make_engine
from signaldesk.logging_config import setup_logging


def main() -> int:
    setup_logging()
    with Session(make_engine()) as session:
        s = poll_opportunities(session, SalesforceClient.from_env())
    print(
        f"fetched={s.fetched} new_events={s.new_events} "
        f"duplicates={s.duplicates} unmatched={s.unmatched}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())