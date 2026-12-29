"""The fixtures that give each test a database: a schema of its own on the PostgreSQL server that
COUNCIL_DATABASE_URL names, dropped afterwards. Without a server the database tests skip, with the reason; in CI,
which starts one, they fail instead, so that a broken set-up never passes as a run with nothing tested."""

import os
from collections.abc import Iterator

import pytest

from council_policy_search.database import NO_DATABASE, Connection, Settings, fresh_schema


@pytest.fixture(scope="session")
def database() -> str:
    """The server's address."""
    url = Settings().database_url
    if not url:
        if os.environ.get("CI"):
            pytest.fail(NO_DATABASE)
        pytest.skip(NO_DATABASE)
    return url


@pytest.fixture
def conn(database: str) -> Iterator[Connection]:
    """A connection in autocommit mode, with a fresh schema of its own."""
    with fresh_schema(database) as connection:
        yield connection
