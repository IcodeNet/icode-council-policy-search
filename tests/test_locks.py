"""Tests of each lock on its own, and of the roles a council runs the service with (README.md, "Use it for your own
council"). The course tests these parts in its Modules 2 and 5; this project stands on its own, so it tests them too."""

from datetime import UTC, datetime

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from council_policy_search.library import AUDIENCES, as_person, load_library, search
from council_policy_search.service import INVALID, create_app, groups_from_token, make_pool, make_token

KEY = "acme-test-signing-key-not-a-secret-0001"
SYNCED = datetime(2027, 1, 11, 9, 0, tzinfo=UTC)
DEPOT = "is the Mill Lane depot being sold"
NOT_PUBLIC = {"CAB-2026-11-07-06", "DRAFT-WST-005", "HR-POL-021"}


@pytest.fixture
def db(conn):
    load_library(conn, SYNCED)
    return conn


def schema_of(conn):
    return conn.execute("SELECT current_schema()").fetchone()[0]


def test_the_filter_alone_keeps_a_resident_to_public_papers(db):
    # Outside as_person the connection's own user bypasses row-level security: only the filter in the query is left.
    found = {p.document for p in search(db, AUDIENCES["resident"], DEPOT, 10)}
    assert found and found.isdisjoint(NOT_PUBLIC)
    assert "CAB-2026-11-07-06" in {p.document for p in search(db, AUDIENCES["councillor"], DEPOT, 10)}


def test_row_level_security_alone_hides_documents_and_passages(db):
    # Plain queries with no filter at all, as the search role with a resident's groups: only the policies are left.
    with as_person(db, []):
        documents = {d for (d,) in db.execute("SELECT id FROM documents").fetchall()}
        passages = {d for (d,) in db.execute("SELECT document_id FROM passages").fetchall()}
    assert documents and documents.isdisjoint(NOT_PUBLIC)
    assert passages and passages.isdisjoint(NOT_PUBLIC)
    with as_person(db, ["officers"]):
        assert "HR-POL-021" in {d for (d,) in db.execute("SELECT document_id FROM passages").fetchall()}


def test_a_token_that_lasts_more_than_an_hour_is_refused(db, database):
    with pytest.raises(PermissionError, match=INVALID):
        groups_from_token(make_token(KEY, "officer-1", ["officers"], minutes=61), KEY)
    assert groups_from_token(make_token(KEY, "officer-1", ["officers"], minutes=60), KEY) == ["officers"]


@pytest.mark.parametrize("groups", [["Officers"], ["officers,team:policy"], ["officers'"], "officers", [7]])
def test_a_token_whose_group_names_are_not_the_councils_is_refused_with_401(db, database, groups):
    with make_pool(database, schema_of(db)) as pool:
        client = TestClient(create_app(pool, KEY), raise_server_exceptions=False)
        token = make_token(KEY, "someone", groups)
        response = client.get("/search", params={"q": DEPOT}, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json() == {"detail": INVALID}


def test_the_service_runs_as_a_role_that_can_only_become_council_search(db, database):
    # The role README.md names: it logs in, holds no rights of its own, and may only SET ROLE council_search.
    db.execute(
        "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'council_web') THEN "
        "CREATE ROLE council_web LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE; END IF; END $$"
    )
    db.execute("GRANT council_search TO council_web")
    web = make_conninfo(database, user="council_web")
    with psycopg.connect(web, autocommit=True) as alone:
        alone.execute(sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema_of(db))))
        # Without the schema's USAGE, PostgreSQL does not even say the table exists.
        with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.UndefinedTable)):
            alone.execute("SELECT id FROM documents")
    with make_pool(web, schema_of(db)) as pool:
        client = TestClient(create_app(pool, KEY))
        resident = client.get("/search", params={"q": DEPOT, "k": 10}).json()["results"]
        token = make_token(KEY, "cabinet-1", AUDIENCES["councillor"])
        cabinet = client.get("/search", params={"q": DEPOT}, headers={"Authorization": f"Bearer {token}"})
    assert resident and {r["document"] for r in resident}.isdisjoint(NOT_PUBLIC)
    assert "CAB-2026-11-07-06" in {r["document"] for r in cabinet.json()["results"]}
