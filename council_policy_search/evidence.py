"""Step 8.5: the evidence pack and the handover note. Every judged question is searched as its person, and each
recorded case carries what it found, the documents it leaked and the paragraphs it showed stale, so the council's
reviewer can check every number from cases.jsonl alone. The numbers go against the criteria of step 8.1, and the
handover note says where they were measured and what they do not show.

Run it with `python -m council_policy_search.evidence`: it loads the library into a schema of its own on the server that
COUNCIL_DATABASE_URL names, writes cases.jsonl in the current folder and prints the handover note. Measured on the
council's own PostgreSQL server, the latency means what the criteria say.
"""

import json
import math
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from council_policy_search.brief import AUDIENCES, WORDS, Verdict, load_criteria, number, sign_off, verdicts
from council_policy_search.database import Connection, database_url, fresh_schema
from council_policy_search.library import AUDIENCES as GROUPS
from council_policy_search.library import SOURCES, Document, as_person, load_documents, load_library, search

DATA = Path(__file__).resolve().parent / "data"
K = 5
Server = Literal["PGlite", "PostgreSQL"]
FROM_THE_FILE = (
    "Every number above is computed from cases.jsonl alone: each recorded case carries its results, its leaked "
    "documents and its stale paragraphs."
)
PGLITE_LATENCY = (
    "Latency is not measured: PGlite is PostgreSQL in WebAssembly serving one session, so its times are not "
    "production numbers. Measure again on the council's PostgreSQL server before signing."
)


class Case(BaseModel):
    """One judged question: who asks it, and the paragraphs that answer it, as "<document>#<anchor>"."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    audience: Literal["resident", "officer", "councillor"]
    question: str
    relevant: tuple[str, ...]


class Recorded(BaseModel):
    """One case as it was searched: the results, the scores, what leaked and what was stale, how long it took and on
    which server. A line of cases.jsonl."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    audience: Literal["resident", "officer", "councillor"]
    question: str
    found: tuple[str, ...]
    relevant: tuple[str, ...]
    recall_at_5: float
    reciprocal_rank: float
    leaked_documents: tuple[str, ...]
    stale_passages: tuple[str, ...]
    ms: float
    server: Server
    # Minutes from the least recent sync of any store to when the case was searched; None before any sync.
    freshness_minutes: float | None


def load_cases(path: Path = DATA / "questions.json") -> list[Case]:
    """The judged questions of a golden set file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return [Case.model_validate(case) for case in data["cases"]]


def write_cases(records: Sequence[Recorded], path: Path) -> None:
    """cases.jsonl: one recorded case per line, as JSON."""
    path.write_text("".join(r.model_dump_json() + "\n" for r in records), encoding="utf-8")


def read_cases(path: Path) -> list[Recorded]:
    """The recorded cases of a cases.jsonl file."""
    return [Recorded.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def server_of(conn: Connection) -> Server:
    """Which server the connection is on, read from the server itself, never typed by hand."""
    row = conn.execute("SELECT version()").fetchone()
    return "PGlite" if row is not None and "PGlite" in str(row[0]) else "PostgreSQL"


def freshness_minutes(conn: Connection, now: datetime) -> float | None:
    """Minutes from the least recent sync of any store to `now`, unrounded, as ingest.py's alert counts them; None while
    any store in SOURCES has never synced."""
    rows: dict[str, datetime | None] = dict(conn.execute("SELECT source, synced_at FROM syncs").fetchall())
    times = [rows.get(source) for source in SOURCES]
    if any(t is None for t in times):
        return None
    return max((now - t).total_seconds() / 60 for t in times if t is not None)


def may_see(document: Document, groups: Sequence[str]) -> bool:
    """Step 2.1's rule, on a document as its store holds it now."""
    if document.audience == "public":
        return True
    if document.audience == "officers":
        return "officers" in groups
    return bool(set(document.allowed) & set(groups))


def recall_at_k(found: Sequence[str], relevant: Sequence[str], k: int = K) -> float:
    """Step 7.2's recall@k: the share of the relevant paragraphs among the first k found."""
    if not relevant:
        return 0.0
    top = set(found[:k])
    return sum(1 for p in relevant if p in top) / len(relevant)


def reciprocal_rank(found: Sequence[str], relevant: Sequence[str]) -> float:
    """Step 7.2's reciprocal rank: 1 / the place of the first relevant paragraph found; 0 when none is."""
    for place, paragraph in enumerate(found, start=1):
        if paragraph in relevant:
            return 1 / place
    return 0.0


def p95(values: Sequence[float]) -> float:
    """Step 7.2's 95th percentile by the nearest-rank method; 0 for no values."""
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[math.ceil(0.95 * len(ordered)) - 1]


def record(
    conn: Connection,
    case: Case,
    store: Sequence[Document],
    now: datetime,
    clock: Callable[[], float] = time.perf_counter,
) -> Recorded:
    """Search one case as its person and record what happened.

    - Search with library.search for the case's audience's groups (library.AUDIENCES), k = K, inside
      `as_person(conn, groups)`, timed by `clock` just before and just after, in milliseconds.
    - found: the results as "<document>#<anchor>", in order; recall_at_5 and reciprocal_rank from them.
    - leaked_documents: the documents among the results that, as `store` holds them now, the person may not see
      (`may_see`), sorted, each once. Measured against the store, not the index: an index that missed a narrowing
      leaks even though its own rows say the paragraph is public.
    - stale_passages: the results, as "<document>#<anchor>", whose words differ from the store's paragraph at that
      anchor (p1 is the first paragraph), or that the store does not hold at all, sorted.
    - server: server_of(conn); freshness_minutes: freshness_minutes(conn, now), so that the case carries how fresh
      the index was when it was searched.
    """
    groups = GROUPS[case.audience]
    with as_person(conn, groups):
        start = clock()
        hits = search(conn, groups, case.question, K)
        ms = (clock() - start) * 1000
    found = tuple(f"{p.document}#{p.anchor}" for p in hits)
    documents = {d.id: d for d in store}
    words = {f"{d.id}#p{n}": text for d in store for n, text in enumerate(d.paragraphs, start=1)}
    leaked = {p.document for p in hits if p.document in documents and not may_see(documents[p.document], groups)}
    stale = {f"{p.document}#{p.anchor}" for p in hits if words.get(f"{p.document}#{p.anchor}") != p.text}
    return Recorded(
        id=case.id,
        audience=case.audience,
        question=case.question,
        found=found,
        relevant=case.relevant,
        recall_at_5=recall_at_k(found, case.relevant),
        reciprocal_rank=reciprocal_rank(found, case.relevant),
        leaked_documents=tuple(sorted(leaked)),
        stale_passages=tuple(sorted(stale)),
        ms=ms,
        server=server_of(conn),
        freshness_minutes=freshness_minutes(conn, now),
    )


def measure(records: Sequence[Recorded]) -> dict[str, float | None]:
    """The numbers of brief.py, by criterion key, from the recorded cases alone, unrounded: a rate of 1 in 2,001 is
    not 0, and a p95 of 500.04 is not 500. Only a note rounds, when it shows a number.

    - for each audience in brief.AUDIENCES, from its records only: "recall_at_5/<audience>" and "mrr/<audience>", the
      means of recall_at_5 and reciprocal_rank; "leak_rate/<audience>" and "stale_rate/<audience>", the share of its
      records with any leaked document, or any stale paragraph. An audience with no records gets None for all four: a
      number from no questions proves nothing.
    - "p95_ms/all": p95 of every record's ms, only when there are records and every one was measured on
      "PostgreSQL"; otherwise None.
    - "freshness_minutes/all": the largest freshness_minutes of the records, the least fresh the index was while it
      was measured; None with no records, or when any record has none.
    """
    measured: dict[str, float | None] = {}
    for audience in AUDIENCES:
        mine = [r for r in records if r.audience == audience]
        n = len(mine)
        measured[f"recall_at_5/{audience}"] = sum(r.recall_at_5 for r in mine) / n if n else None
        measured[f"mrr/{audience}"] = sum(r.reciprocal_rank for r in mine) / n if n else None
        measured[f"leak_rate/{audience}"] = sum(bool(r.leaked_documents) for r in mine) / n if n else None
        measured[f"stale_rate/{audience}"] = sum(bool(r.stale_passages) for r in mine) / n if n else None
    full = bool(records) and all(r.server == "PostgreSQL" for r in records)
    measured["p95_ms/all"] = p95([r.ms for r in records]) if full else None
    ages = [r.freshness_minutes for r in records]
    measured["freshness_minutes/all"] = max(a for a in ages if a is not None) if ages and None not in ages else None
    return measured


def handover_note(records: Sequence[Recorded], report: Sequence[Verdict]) -> str:
    """The handover note, as Markdown lines joined by "\\n":

    1. "# Handover note: policy and committee paper search", then a blank line.
    2. "Measured on <server> with <n> questions: <r> from residents, <o> from officers, <c> from councillors.", then a
       blank line. <server> is the records' server; records from more than one server, or none, raise
       ValueError("the cases must all be measured on one server").
    3. sign_off(report), then a blank line.
    4. A table: "| Criterion | Agreed | Measured | Verdict |", "|---|---|---|---|", and one row per verdict:
       "| <key> | <at least|at most> <target> | <measured, or not measured> | <status> |", numbers by `number`,
       a measured one in the direction of its criterion (`number(measured, comparison)`).
       A freshness under a minute also gives its seconds, to 1 decimal place: "0.5 (30 seconds)"; one above 0 and
       under 0.05 seconds gives "under 0.1 seconds", not "0 seconds".
    5. When any record leaked: a blank line and "Leaked documents: <every one, sorted, each once, joined by ", ">."
       When any was stale: a blank line and "Stale paragraphs: <the same>."
    6. On PGlite: a blank line and PGLITE_LATENCY.
    7. A blank line and FROM_THE_FILE.
    """
    servers = {r.server for r in records}
    if len(servers) != 1:
        raise ValueError("the cases must all be measured on one server")
    (server,) = servers
    count = {a: sum(r.audience == a for r in records) for a in AUDIENCES}
    lines = [
        "# Handover note: policy and committee paper search",
        "",
        f"Measured on {server} with {len(records)} questions: {count['resident']} from residents, "
        f"{count['officer']} from officers, {count['councillor']} from councillors.",
        "",
        sign_off(report),
        "",
        "| Criterion | Agreed | Measured | Verdict |",
        "|---|---|---|---|",
    ]
    for v in report:
        agreed = f"{WORDS[v.criterion.comparison]} {number(v.criterion.target)}"
        measured = "not measured" if v.measured is None else number(v.measured, v.criterion.comparison)
        if v.criterion.metric == "freshness_minutes" and v.measured is not None and v.measured < 1:
            seconds = v.measured * 60
            # Under 0.05 seconds, 1 decimal place would read "0 seconds" for a freshness that is not 0.
            shown = "under 0.1" if 0 < seconds < 0.05 else number(round(seconds, 1))
            measured += f" ({shown} seconds)"
        lines.append(f"| {v.criterion.key} | {agreed} | {measured} | {v.status} |")
    leaked = sorted({d for r in records for d in r.leaked_documents})
    stale = sorted({p for r in records for p in r.stale_passages})
    if leaked:
        lines += ["", f"Leaked documents: {', '.join(leaked)}."]
    if stale:
        lines += ["", f"Stale paragraphs: {', '.join(stale)}."]
    if server == "PGlite":
        lines += ["", PGLITE_LATENCY]
    lines += ["", FROM_THE_FILE]
    return "\n".join(lines)


if __name__ == "__main__":
    with fresh_schema(database_url()) as conn:
        load_library(conn, datetime.now(UTC))
        records = [record(conn, case, load_documents(), datetime.now(UTC)) for case in load_cases()]
    write_cases(records, Path("cases.jsonl"))
    again = read_cases(Path("cases.jsonl"))
    print(handover_note(again, verdicts(load_criteria(), measure(again))))
