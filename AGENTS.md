# AGENTS.md

acme-council's policy and committee paper search (Python, FastAPI, PostgreSQL with pgvector, psycopg), carried on
from the capstone of course 4, [icode-course-fde-retrieval](https://github.com/IcodeNet/icode-course-fde-retrieval).
Read README.md for what it does.

## Commands

```bash
uv sync --locked                                     # install exactly what uv.lock pins
uv run ruff check . && uv run ruff format --check .  # lint and layout
uv run mypy council_policy_search                    # types, strict
uv run pytest                                        # tests, on the server COUNCIL_DATABASE_URL names
uv run python -m council_policy_search.evidence      # the evidence pack and the handover note
```

## Rules

- One module per step of the course's Module 8, each as its step built it, with the parts the steps share in
  `library.py`, `models.py`, `stand_ins.py`, `connector.py` and `database.py`. README.md's "Changes since the course"
  lists every way the code differs from the course's solution, each with a test in `tests/test_changes.py`. A fix that
  also applies to the course goes to the course too, so the two stay in step.
- Both locks on every search: the permission filter in the query, and row-level security behind it, through
  `as_person`, for residents too. A leak has no target but zero, and is judged against the store, not the index.
- A model's reply is data from outside: every sentence cited, every citation to a paragraph the person was given,
  every quote in its paragraph, or the answer is withheld. A problem in the log never names a paragraph the person was
  not given.
- Invented data only. Acme Vale District Council and every document, person, group, key and host here are made up;
  hosts end in `.example`. No real council's or person's data anywhere.
- Tests and CI never call a model, a store or the internet: the stores, the model's replies and the embedding model
  are recorded files or stand-ins. The tests need a PostgreSQL server with pgvector, which CI starts.
- Pin dependencies to the versions course 4 pins, and add none it does not use. Commit `uv.lock`.
- Name a limit in README.md's "What it does not cover" rather than adding machinery for it.
- Every change updates the README where it changes what a reader sees.
- British English, present tense, plain words; explain any technical term, id or number.
- Keep it small and readable. Licence: free to use, not to copy or resell (see LICENSE).
