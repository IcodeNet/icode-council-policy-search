"""Tests of each lock on its own, and of the roles a council runs the service with (README.md, "Use it for your own
council"). The course tests these parts in its Modules 2 and 5; this project stands on its own, so it tests them too."""

import secrets
from datetime import UTC, datetime

import psycopg
import pytest
from fastapi.testclient import TestClient
from pgvector.psycopg import register_vector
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


# Questions that the word (full-text) branch of the hybrid query would answer with a paper a resident may not see,
# were its filter missing: words and reference numbers. The vector branch's question by meaning, DEPOT, is tested on
# its own below.
UNFILTERED_LEAKS = ["depot sale", "CAB-2026-11-07-06", "DRAFT-WST-005", "HR-POL-021"]


@pytest.mark.parametrize("question", UNFILTERED_LEAKS)
def test_the_filter_alone_keeps_a_resident_to_public_papers_in_both_branches(db, question):
    # Outside as_person the connection's own user bypasses row-level security: only the filter in the query is left.
    found = {p.document for p in search(db, AUDIENCES["resident"], question, 10)}
    assert found.isdisjoint(NOT_PUBLIC), question


def test_the_filter_alone_keeps_a_resident_to_public_papers(db):
    # Outside as_person the connection's own user bypasses row-level security: only the filter in the query is left.
    found = {p.document for p in search(db, AUDIENCES["resident"], DEPOT, 10)}
    assert found and found.isdisjoint(NOT_PUBLIC)
    assert "CAB-2026-11-07-06" in {p.document for p in search(db, AUDIENCES["councillor"], DEPOT, 10)}


def test_the_filter_alone_keeps_a_cabinet_paper_to_the_cabinet_in_the_word_branch(db):
    # A cabinet paper's reference number, found by its words: an officer is not in the cabinet's group, a councillor
    # is. A word branch that filtered with fixed groups, not the person's, would get one of the two wrong.
    def documents(audience):
        return {p.document for p in search(db, AUDIENCES[audience], "CAB-2026-11-07-06", 10)}

    assert "CAB-2026-11-07-06" not in documents("officer")
    assert "CAB-2026-11-07-06" in documents("councillor")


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


@pytest.fixture
def roles(conn, database):
    """The two roles README.md describes, made for one test with passwords of their own and dropped afterwards: the
    loader, which may write past row-level security and create tables in the test's schema, and the service's role,
    which may only become council_search. A server that trusts local logins ignores the passwords; one that checks
    them gets them in each role's connection string."""
    schema = schema_of(conn)
    names = {"loader": f"council_loader_{schema[-8:]}", "web": f"council_web_{schema[-8:]}"}
    passwords = {who: secrets.token_urlsafe(24) for who in names}
    powers = {
        "loader": "LOGIN BYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE",
        "web": "LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE",
    }
    try:
        for who, name in names.items():
            create = sql.SQL("CREATE ROLE {} " + powers[who] + " PASSWORD {}")
            conn.execute(create.format(sql.Identifier(name), sql.Literal(passwords[who])))
        # What an administrator does first: the search role (library.py makes it only when it is missing, which needs
        # CREATEROLE), the loader's right to create tables in the schema, and the search role's use of the schema.
        conn.execute(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'council_search') THEN "
            "CREATE ROLE council_search NOLOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE; "
            "END IF; END $$"
        )
        on_schema = sql.SQL("GRANT CREATE, USAGE ON SCHEMA {} TO {}")
        conn.execute(on_schema.format(sql.Identifier(schema), sql.Identifier(names["loader"])))
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO council_search").format(sql.Identifier(schema)))
        conn.execute(sql.SQL("GRANT council_search TO {}").format(sql.Identifier(names["web"])))
        urls = {who: make_conninfo(database, user=name, password=passwords[who]) for who, name in names.items()}
        yield urls, schema
    finally:
        for name in names.values():
            if conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone():
                conn.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(name)))
                conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(name)))


def test_a_loader_and_a_service_role_run_it_without_a_superuser(roles):
    urls, schema = roles
    path = sql.SQL("SET search_path TO {}, public").format(sql.Identifier(schema))
    with psycopg.connect(urls["loader"], autocommit=True) as loader:
        loader.execute(path)
        register_vector(loader)
        load_library(loader, SYNCED)
    with psycopg.connect(urls["web"], autocommit=True) as alone:
        alone.execute(path)
        # The role holds no rights of its own, not even the schema's USAGE, so it cannot even see the table.
        with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.UndefinedTable)):
            alone.execute("SELECT id FROM documents")
    with make_pool(urls["web"], schema) as pool:
        client = TestClient(create_app(pool, KEY))
        resident = client.get("/search", params={"q": DEPOT, "k": 10}).json()["results"]
        token = make_token(KEY, "cabinet-1", AUDIENCES["councillor"])
        cabinet = client.get("/search", params={"q": DEPOT}, headers={"Authorization": f"Bearer {token}"})
    assert resident and {r["document"] for r in resident}.isdisjoint(NOT_PUBLIC)
    assert "CAB-2026-11-07-06" in {r["document"] for r in cabinet.json()["results"]}
