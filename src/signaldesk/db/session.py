import os

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine


def database_url() -> str:
    url = os.environ["DATABASE_URL"]
    return url.replace("postgresql://", "postgresql+psycopg://", 1)


def make_engine() -> Engine:
    # pool_pre_ping: Neon suspends idle compute, so test connections before using them.
    return create_engine(database_url(), pool_pre_ping=True)