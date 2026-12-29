"""Tests of the ways this project differs from the course's solution (README.md, "Changes since the course")."""

import pytest
from fastapi.testclient import TestClient

import council_policy_search.service as service
from council_policy_search import brief, evidence
from council_policy_search.library import load_library

KEY = "acme-test-signing-key-not-a-secret-0001"


def test_the_service_refuses_to_start_without_a_signing_key(monkeypatch, tmp_path):
    monkeypatch.delenv("COUNCIL_SIGNING_KEY", raising=False)
    monkeypatch.chdir(tmp_path)  # a folder with no .env file
    with pytest.raises(RuntimeError, match="COUNCIL_SIGNING_KEY is not set"):
        service.app_from_environment()


def test_the_service_refuses_to_start_with_a_key_too_short_for_hs256(monkeypatch):
    monkeypatch.setenv("COUNCIL_SIGNING_KEY", "short-key")
    with pytest.raises(RuntimeError, match="shorter than 32 bytes"):
        service.app_from_environment()


def test_the_service_from_the_environment_serves_the_public_schema(conn, database, monkeypatch):
    load_library(conn, service.datetime.now(service.UTC))
    schema = conn.execute("SELECT current_schema()").fetchone()[0]
    asked, pools = [], []
    original = service.make_pool

    def pool_on_the_test_schema(url, name, size):
        asked.append((url, name, size))
        pools.append(original(url, schema, 1))
        return pools[-1]

    monkeypatch.setattr(service, "make_pool", pool_on_the_test_schema)
    monkeypatch.setenv("COUNCIL_SIGNING_KEY", KEY)
    monkeypatch.setenv("COUNCIL_DATABASE_URL", database)
    app = service.app_from_environment()
    assert asked == [(database, "public", 5)]
    found = TestClient(app).get("/search", params={"q": "garden waste"}).json()["results"]
    pools[0].close()
    assert found and all(r["document"] != "CAB-2026-11-07-06" for r in found)


def test_the_evidence_pack_uses_the_criteria_checks_of_step_8_1_itself():
    assert evidence.verdicts is brief.verdicts
    assert evidence.sign_off is brief.sign_off


def test_a_freshness_under_a_minute_is_also_given_in_seconds():
    records = [_made(fresh=0.5)]
    note = evidence.handover_note(records, brief.verdicts(brief.load_criteria(), evidence.measure(records)))
    assert "| freshness_minutes/all | at most 60 | 0.5 (30 seconds) | met |" in note.splitlines()


@pytest.mark.parametrize(("fresh", "text"), [(0.0005, "0.0005 (under 0.1 seconds)"), (0.0, "0 (0 seconds)")])
def test_a_freshness_under_005_seconds_does_not_read_as_0_seconds(fresh, text):
    records = [_made(fresh=fresh)]
    note = evidence.handover_note(records, brief.verdicts(brief.load_criteria(), evidence.measure(records)))
    assert f"| freshness_minutes/all | at most 60 | {text} | met |" in note.splitlines()


def test_only_a_freshness_under_a_minute_gives_seconds():
    # 5 minutes is under 60 but not under 1; recall@5 is under 1 but is not a freshness.
    records = [_made(fresh=5.0, recall=0.9)]
    note = evidence.handover_note(records, brief.verdicts(brief.load_criteria(), evidence.measure(records)))
    rows = note.splitlines()
    assert "| freshness_minutes/all | at most 60 | 5 | met |" in rows
    recall = [row for row in rows if row.startswith("| recall_at_5/resident |")]
    assert recall and "seconds" not in recall[0]
    assert sum("seconds" in row for row in rows) == 0


def _made(fresh, recall=1.0):
    return evidence.Recorded(
        id="X",
        audience="resident",
        question="q",
        found=(),
        relevant=("a#p1",),
        recall_at_5=recall,
        reciprocal_rank=1.0,
        leaked_documents=(),
        stale_passages=(),
        ms=10.0,
        server="PostgreSQL",
        freshness_minutes=fresh,
    )
