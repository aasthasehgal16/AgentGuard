"""Optional PostgreSQL connectivity smoke test.

The regular unit-test suite must not require a running PostgreSQL server.
Set DATABASE_URL to run this integration check.
"""

import os

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()


@pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="DATABASE_URL is not configured")
def test_database_connection():
    engine = create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.connect() as connection:
            result = connection.execute(text("SELECT 1")).scalar_one()
        assert result == 1
    finally:
        engine.dispose()
