"""The PostgreSQL server the service, the demos and the tests use.

COUNCIL_DATABASE_URL names a PostgreSQL server with the pgvector extension, such as
`postgresql://postgres@127.0.0.1:5432/postgres`. Keep any password out of the repository: put it in the environment,
or in a `.env` file, which git ignores. The course runs the same SQL on PGlite, PostgreSQL inside Node.js; this project
runs on a full server, so the tests of two sessions at once and of latency run too.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

import psycopg
from pgvector.psycopg import register_vector
from psycopg import sql
from psycopg.rows import TupleRow
from pydantic_settings import BaseSettings, SettingsConfigDict

Connection = psycopg.Connection[TupleRow]
NO_DATABASE = (
    "COUNCIL_DATABASE_URL names no PostgreSQL server. Start one with pgvector (README.md, 'Run it') and set "
    "COUNCIL_DATABASE_URL to its address"
)


class Settings(BaseSettings):
    """The project's settings: COUNCIL_DATABASE_URL, and COUNCIL_SIGNING_KEY for the service (service.py)."""

    model_config = SettingsConfigDict(env_prefix="COUNCIL_", env_file=".env", extra="ignore")

    database_url: str | None = None
    signing_key: str | None = None


def database_url() -> str:
    """The server's address, or RuntimeError(NO_DATABASE) when none is set."""
    url = Settings().database_url
    if not url:
        raise RuntimeError(NO_DATABASE)
    return url


@contextmanager
def fresh_schema(url: str) -> Iterator[Connection]:
    """A connection, in autocommit mode, whose tables go into a new, empty schema, dropped afterwards. pgvector is
    ready to use. The tests and the demos use it, so that they never touch the council's own tables."""
    schema = f"demo_{uuid4().hex[:12]}"
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        conn.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema)))
        register_vector(conn)
        try:
            yield conn
        finally:
            if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
                conn.rollback()
            conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
