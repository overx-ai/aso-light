---
id: 047
title: "The request session commits after the HTTP response is sent, so a failed commit still returns 2xx"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/db/session.py, backend/app/api/, backend/tests/test_session_commit_order.py
---

# BUG 047 - The request session commits after the HTTP response is sent, so a failed commit still returns 2xx

> **TL;DR** — `get_session` commits after `yield`, and FastAPI 0.135 runs request-scoped dependency teardown after the response is sent. A commit-time failure is invisible to the caller, and a refetch can race the commit.

## Symptom

`app/db/session.py:20-27` commits in teardown; `fastapi/routing.py:112-118` shows teardown after `await response(...)`. 190 `Depends(get_session)` uses, none with `scope="function"`.

## Root cause

Dependency scope defaults to request scope, whose exit runs after the response.

## Fix

Verify the ordering with the test first. Then one shared `SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]` in `app/db/session.py` and a mechanical replace of the route parameters. Streaming routes that need the session during the response body keep request scope and commit explicitly.

## Regression test

`backend/tests/test_session_commit_order.py`: a route whose commit raises returns 500, not 2xx.
