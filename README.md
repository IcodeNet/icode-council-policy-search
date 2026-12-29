# Council policy and committee paper search

An [iCode.net](https://icode.net) portfolio project for **councils**.

**The goal:** let residents, officers and councillors ask the council's own policies and committee papers a question in plain English, and get an answer that quotes the exact paragraph it comes from, from documents that person may see and nothing else, and show the council, with numbers it agreed before the build, that the search finds what it should, never leaks and never shows words that have since changed.

**What it builds:** a search service and the evidence around it. The service is a FastAPI app (a web service in Python's FastAPI framework) over PostgreSQL with pgvector (vector search inside PostgreSQL). Each person signs in with a token from the council's identity provider, and every search runs with two locks: a permission filter inside the query, and PostgreSQL's row-level security (the database's own rule on which rows a person's session may read) behind it. The index is fed from two stores, the policy library on SharePoint and the committee system, with deletes and access taken away applied at once, and an alert when either store falls behind. Search is hybrid (meaning and words together), with a reranker (a second model that reads the question and each candidate paragraph together and puts the best first), and every answer the model writes is checked in code before anyone sees it. Then an evidence pack: every question in the golden set (questions the council's officers wrote and judged for the paragraphs that answer them) searched as its person, recorded with what it found, what leaked and what was stale, the council's numbers worked out from that record alone, and a handover note that says whether the council can sign.

**Why:** a search over a council's documents works in a demo and fails inside the council. It shows a resident a cabinet paper that the law lets the council keep private for a time. It answers from a policy that has changed. It misses a policy asked for by its reference number. And it cites words its paragraph does not contain. The demo's own score sees none of it. A council cannot switch on a search it cannot check, and this project is what turns a demo into a service the council can sign off.

The council is Acme Vale District Council, an invented council, called acme-council. Every document, person, group, key, reply and question here is made up. Hosts end in `.example`, which never resolves.

## The course that builds it

This is the capstone of [course 4, Retrieval in the enterprise](https://github.com/IcodeNet/icode-course-fde-retrieval), in the forward deployed AI engineer track. Its [Module 8](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/80/README.md) builds the search step by step, from [step 8.1, the council's brief and its success criteria](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/80/README.md), to [step 8.5, the evidence pack and the handover note](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/88/README.md), and goes back over it in [step 8.6, the recap](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/89/README.md). Modules 1 to 7 of the course teach each part on its own first. The code here is the course's solution to each step, put into one Python package that a council can install and run.

It goes with the Forward Deployed newsletter's edition 7, "Enterprise retrieval" (Saturday 23 January 2027). New to the newsletter? Begin with [its start-here article](https://lnkd.in/p/dPUnDqMV).

## What is in it

One module per step of Module 8, in [`council_policy_search`](council_policy_search), with its recorded data in [`council_policy_search/data`](council_policy_search/data).

| Module | Course step | What it does |
|---|---|---|
| [`brief.py`](council_policy_search/brief.py) | [8.1 The council's brief and its success criteria](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/80/README.md) | Checks the agreed criteria in [`criteria.json`](council_policy_search/data/criteria.json) (below), gives each one a verdict of met, missed or not measured, and writes the line that says whether the council can sign. A number that was not measured is never met |
| [`service.py`](council_policy_search/service.py) | [8.2 The service](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/82/README.md) | One route, `GET /search`. The person's groups come only from a checked sign-in token in the `Authorization` header; a header that is there but wrong is refused with 401, never served as a resident. Each request borrows a pooled connection and searches inside `as_person`, so row-level security holds even when the search's own filter has a bug |
| [`ingest.py`](council_policy_search/ingest.py) | [8.3 Ingestion](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/84/README.md) | Applies each page of changes from a store in two parts: deletes and access taken away at once, then the new content with the page's cursor (the store's bookmark) in one transaction. A change that takes some people away and adds others, such as a paper moved from one team to another, lets in only the people both allow until its new words arrive. With no cursor, or when a cursor expires, a full sync withdraws what the store no longer lists; a full sync is marked in the database, so one that stops part way starts again and still withdraws. The freshness check says, in a sentence, which store is behind the agreed limit |
| [`respond.py`](council_policy_search/respond.py) | [8.4 Search and answers](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/86/README.md) | Searches as the person, never calls the model with nothing found, and shows an answer only when every sentence is cited, every citation is to a paragraph the person was given, and every quote is in its paragraph. A withheld answer's problems never name a paper the person may not see |
| [`evidence.py`](council_policy_search/evidence.py) | [8.5 The evidence pack and the handover note](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/88/README.md) | Searches every judged question in [`questions.json`](council_policy_search/data/questions.json) as its person, writes `cases.jsonl` with each case's results, leaked documents and stale paragraphs, works out the council's numbers from that file alone, and writes the handover note |

The parts the steps share: [`library.py`](council_policy_search/library.py) holds the tables, row-level security, `as_person` and the hybrid search with its reranker, as the course's Modules 1 to 7 build them; [`models.py`](council_policy_search/models.py) holds the shapes of a search result and of the model's answer; [`stand_ins.py`](council_policy_search/stand_ins.py) holds the stand-in embedding model and reranker; [`connector.py`](council_policy_search/connector.py) is the contract every store's connector meets; and [`database.py`](council_policy_search/database.py) reads the server's address.

**The council's criteria.** The numbers in `criteria.json`, each with its reason in the council's own words:

| Number | For | Agreed | What it means |
|---|---|---|---|
| `recall_at_5` | each audience | at least 0.85 | At least 85 in every 100 of the paragraphs the officers judged right for a question are among the first 5 results |
| `mrr` | each audience | at least 0.6 | The mean reciprocal rank: 1 divided by the place of the first right paragraph, averaged; 0.6 means it usually comes first or second |
| `leak_rate` | each audience | at most 0 | The share of questions whose results hold a paragraph the person may not see |
| `stale_rate` | each audience | at most 0 | The share of questions whose results show words the store has since changed or removed |
| `p95_ms` | the whole service | at most 500 | 95 in every 100 searches come back within 500 milliseconds, on the council's PostgreSQL server |
| `freshness_minutes` | the whole service | at most 60 | Every store has synced within the last hour |

The audiences are residents (no groups), officers (the `officers` group) and councillors on the cabinet (`committee:cabinet` and `councillors`). Cabinet papers such as `CAB-2026-11-07-06`, the sale of a depot site, are exempt items under [Schedule 12A to the Local Government Act 1972](https://www.legislation.gov.uk/ukpga/1972/70/schedule/12A): information a council may keep private for a time.

## Run it

You need Python 3.12 or later, [uv](https://docs.astral.sh/uv/getting-started/installation/) (Python's package manager) and a PostgreSQL server with the pgvector extension. The simplest server is the one the course uses, in [Docker](https://docs.docker.com/get-started/get-docker/), on this computer only:

```sh
docker run --rm -d --name council-db -p 127.0.0.1:5432:5432 -e POSTGRES_HOST_AUTH_METHOD=trust pgvector/pgvector:0.8.1-pg17
export COUNCIL_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/postgres
```

`POSTGRES_HOST_AUTH_METHOD=trust` lets anyone who can reach the port in without a password, which is why the port is open on 127.0.0.1, this computer, only. A council's own server has a password, kept in the environment or in a `.env` file, which git ignores, never in the repository.

Nothing calls a model, a store or the internet: the stores' feeds, the model's replies and the questions are recorded files, and the embedding model and reranker are stand-ins, so there is no account, no key and no charge.

```sh
git clone https://github.com/IcodeNet/icode-council-policy-search.git
cd icode-council-policy-search
uv sync --locked                                   # installs exactly what uv.lock pins

uv run python -m council_policy_search.evidence    # the evidence pack: cases.jsonl, and the handover note
uv run python -m council_policy_search.service     # one question as a resident, an officer and a councillor
uv run python -m council_policy_search.ingest      # both stores into an empty index, then a later page
uv run python -m council_policy_search.respond     # answers, withheld answers and their sources
```

Each demo works in a schema of its own on the server, which it drops at the end, so it never touches the council's tables.

**Serve it over HTTP.** Load the invented library into the server's `public` schema once, then run the service under an ASGI server (the kind of server that runs Python web apps), such as [uvicorn](https://www.uvicorn.org/), with the identity provider's signing key in the environment:

```sh
uv run python -m council_policy_search.library
export COUNCIL_SIGNING_KEY=<the identity provider's key, at least 32 bytes>
uv run --with uvicorn==0.58.0 uvicorn council_policy_search.service:app_from_environment --factory
```

Then `curl "http://127.0.0.1:8000/search?q=garden+waste"` searches as a resident. The service refuses to start without a key, or with one shorter than the HS256 signing method allows.

**The demo runs as the server's superuser.** The tables have row-level security that applies even to their owner (`FORCE ROW LEVEL SECURITY`), and their only policies let the search role, `council_search`, read. So writing to them, as `library` and `ingest` do, needs a role that bypasses row-level security, and the demo uses the one `COUNCIL_DATABASE_URL` names for everything, the service included. Every search still runs inside `as_person`, as `council_search`, but any code path outside it would run with every power the superuser has. A council's deployment uses two roles, with two connection strings:

- **The loader**, for `library` and `ingest`: a role with `BYPASSRLS` (it may write past row-level security) that owns the tables it creates, and is never used by the service.
- **The service**: a role that logs in and can do nothing but become the search role, `council_search`.

`BYPASSRLS` alone does not let the loader create anything: since PostgreSQL 15 nobody but a schema's owner may create tables in it, `public` included, until they are granted it. Creating the pgvector extension and roles needs an administrator too. So an administrator runs this once, keeping both passwords in the council's secret store:

```sql
CREATE EXTENSION IF NOT EXISTS vector;
DO $$ BEGIN  -- the search role: made if missing (an earlier demo run may have made it), checked if not
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'council_search') THEN
        CREATE ROLE council_search NOLOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
    ELSIF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'council_search' AND (rolcanlogin OR rolinherit
            OR rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole)) THEN
        RAISE EXCEPTION 'council_search exists with powers it must not have: remove them, or drop the role';
    END IF;
END $$;
CREATE ROLE council_loader LOGIN BYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '<from the secret store>';
CREATE ROLE council_web LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD '<from the secret store>';
GRANT CREATE, USAGE ON SCHEMA public TO council_loader;  -- the loader may create the tables
GRANT USAGE ON SCHEMA public TO council_search;          -- the search role may reach them
GRANT council_search TO council_web;                     -- the service may become the search role
```

Then the loader runs `python -m council_policy_search.library` (and later the ingestion) with its own `COUNCIL_DATABASE_URL`. `library.py` creates `council_search` only when it is missing and grants it the schema's use; as the loader, which is not the schema's owner, that grant changes nothing (PostgreSQL warns), which is why the administrator grants it above. The service runs with a `COUNCIL_DATABASE_URL` that names `council_web`. `NOINHERIT` means `council_web` holds none of `council_search`'s rights until it runs `SET ROLE council_search`, which `as_person` does for each request. [`tests/test_locks.py`](tests/test_locks.py) does all of this in a schema of its own, with a password for each role: the loader loads the library, the service's role on its own cannot read the tables, and the service it runs serves residents and the cabinet correctly.

## Test it

```sh
uv run ruff check .                # lint: checks the code for common mistakes
uv run ruff format --check .       # layout
uv run mypy council_policy_search  # types, in strict mode
uv run pytest                      # the tests, on the server COUNCIL_DATABASE_URL names
```

The tests are the course's tests for each step of Module 8, with more in [`tests/test_changes.py`](tests/test_changes.py) and [`tests/test_locks.py`](tests/test_locks.py) for the changes below. Each course test catches a mistake the course plants on purpose, such as a sign-in header read as no header, a search run outside `as_person`, a cursor saved before its content, a citation to a paper that was not given, or a leak judged by the index's own rows. Without a server, the database tests skip, with the reason. [CI](.github/workflows/ci.yml) (continuous integration: the checks GitHub runs on every change) starts the same PostgreSQL image beside the tests, fails rather than skips if it is missing, runs the four commands and then the evidence pack.

## What it does not cover

It is the search, the ingestion and the evidence a council signs. It is kept small on purpose, so these limits are named here rather than built:

- **No real model and no real connector.** The model's replies are recorded, as are the stores' pages of changes, at the contract of [course 4's step 3.1](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/30/README.md). The course's steps 3.2 and 3.3 build the SharePoint and committee-system connectors, and [course 2, Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models), makes the real model call behind the same interface, `ReplyModel`.
- **Stand-in models.** The embedding model and the reranker are small, exact stand-ins, so the tests stay offline. A deployment puts real models of the same shape in their place (vectors of 384 numbers; one score per question and paragraph), and measures the evidence pack again.
- **Sixteen judged questions.** Enough to show the method, too few for a real sign-off: a council's golden set grows from the questions people actually ask.
- **No queue, and no tombstones.** Pages are applied as they come, which is enough for two stores of this size; [course 4's step 4.3](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/44/README.md) adds a queue in PostgreSQL. A withdrawn document is deleted from the index, so the index cannot say when it went. A full sync that stops part way starts again from its first page, which costs time on a large store.
- **Current versions only.** An answer about an earlier version of a policy cannot be given; [course 4's step 6.2](https://github.com/IcodeNet/icode-course-fde-retrieval/blob/main/course/exercises/62/README.md) shows how to answer from a replaced version and say so.
- **The checks prove quotes, not meaning.** A quote is in its paragraph, but the sentence around it may still say something the paragraph does not. That needs people, or a judge model checked against people, which is [course 5's](https://github.com/IcodeNet/icode-course-fde-evals) subject.
- **One database role for everything in the demo.** The demo loads, ingests and serves as the server's superuser; a council's deployment uses the loader and service roles described under "Serve it over HTTP".
- **No rate limit, audit log or health check** in front of the route. The council needs all three before it goes live.
- **The CI database image is pinned by its tag**, `pgvector/pgvector:0.8.1-pg17`, not by its digest (the fingerprint of one exact build).

## Use it for your own council

1. Agree your own criteria in the shape of [`criteria.json`](council_policy_search/data/criteria.json), with the people who will sign, before you build anything.
2. Put your own audiences and groups in `library.py` (`AUDIENCES`) and `brief.py` (`AUDIENCES`), and map your directory's groups to them.
3. Replace the recorded feeds with real connectors that meet the contract in `connector.py`, and the stand-ins with real models.
4. Run the loader and the service as the two roles above, never as a superuser.
5. Write your own golden set from the questions your residents and staff ask, judged by your officers, and run the evidence pack on your own server before anyone signs. The evidence pack makes a schema of its own, loads the library into it and searches as `council_search`, so neither the loader nor `council_web` can run it: run it as an administrator, on a copy of the council's server. Because it builds a fresh index and records new sync times, its latency and freshness describe that fresh copy, not the deployed index under its real load and sync schedule: before the council signs, check the deployed service too, with its own search times and step 8.3's freshness alerts on its real stores.

Committee papers can hold personal and commercially confidential information. Agree with your data protection officer what the search may index, where the model runs and what it is sent. Never put real council data in this repository.

## Changes since the course

The code is the course's solution for each step, with these changes, tested in [`tests/test_changes.py`](tests/test_changes.py) unless a line says otherwise:

- **A full PostgreSQL server instead of PGlite.** The course runs its tests on PGlite, PostgreSQL inside Node.js, and skips the tests that need two sessions at once or real timings. Here the tests run on the server `COUNCIL_DATABASE_URL` names, so every test runs, and the evidence pack measures latency.
- **One copy of the criteria checks.** The course's step 8.5 carries its own copy of step 8.1's `verdicts` and `sign_off`; here `evidence.py` uses `brief.py`'s.
- **A service that runs from the environment.** `app_from_environment` builds the service from `COUNCIL_DATABASE_URL` and `COUNCIL_SIGNING_KEY`, for uvicorn, and refuses to start without a key or with one too short. `python -m council_policy_search.library` loads the library into the `public` schema once; it changes the server's own tables, so it is run by hand, not by the tests.
- **The evidence pack writes `cases.jsonl` in the current folder**, not beside the code, so that it never lands inside the installed package; `.gitignore` leaves it out of the repository.
- **Freshness under a minute is also given in seconds** in the handover note (tested in `tests/test_changes.py`), as "0.5 (30 seconds)", because a fresh run's 0.001 minutes is hard to read. A freshness above 0 and under 0.05 seconds reads "under 0.1 seconds", not "0 seconds". Only freshness gets seconds, and only under one minute.
- **Tests of each lock on its own, and of the service's role**, in [`tests/test_locks.py`](tests/test_locks.py). The filter is tested in both branches of the hybrid query, with questions each branch would answer with a restricted paper if its filter were missing. The course tests the filter, row-level security and the token checks in its Modules 2 and 5; this project stands on its own, so it tests them here too.
- **Shared parts without the course's sample data.** `models.py` and `stand_ins.py` are the course's `answers.py` and `search_store.py` without the sample passages and council of Modules 5 and 6.

## Where it fits

It is project 3 in iCode's councils portfolio, and the result of course 4 of the forward deployed AI engineer track. It is built from the earlier courses' parts:

- [Course 1, Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python): typed Pydantic models, tests and a FastAPI service. Its capstone is [icode-hotel-ops-log](https://github.com/IcodeNet/icode-hotel-ops-log).
- [Course 2, Calling frontier models in production](https://github.com/IcodeNet/icode-course-fde-models): structured output and recorded replies. Its capstone is [icode-hotel-guest-assistant](https://github.com/IcodeNet/icode-hotel-guest-assistant).
- [Course 3, MCP servers and agent skills for customer systems](https://github.com/IcodeNet/icode-course-fde-agents): giving agents safe access to a customer's systems, such as this search.

Next, [course 5, Eval gates and production monitoring](https://github.com/IcodeNet/icode-course-fde-evals), turns the golden set and the leak test into gates on every change, and [course 7, Ship it in the customer's environment](https://github.com/IcodeNet/icode-course-fde-ship), runs a service like this one where the customer runs things, as [icode-law-intake-assistant](https://github.com/IcodeNet/icode-law-intake-assistant) does.

## Licence

Free to use and learn from, not to copy or resell: see [LICENSE](LICENSE). The code uses third-party libraries under their own licences.

## About iCode.net

iCode.net Limited is an AI agency that builds and tests AI systems for businesses, from small firms to councils, law firms and hotels. Registered in England, company number 06249773. To have the iCode.net team build a search like this for your council, write to byron@icode.net.
