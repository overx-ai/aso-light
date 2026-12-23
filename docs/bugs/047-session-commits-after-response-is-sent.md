---
id: 047
title: "The request session commits after the HTTP response is sent, so a failed commit still returns 2xx"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: review 2026-12-02
repo: aso-light
files: backend/app/db/session.py, backend/app/api/, backend/tests/test_session_commit_order.py
---

# BUG 047 - The request session commits after the HTTP response is sent, so a failed commit still returns 2xx

> **TL;DR** — The app answered "saved" before the database had stored anything. If storing then failed, nobody noticed. Every request now stores first and answers after that.

## Symptom

A route whose commit fails answered 201, and nothing was stored. A page that reloaded right after a save could still read the old data. Background tasks also ran before the commit: the keyword brainstorm after `POST /apps/sync` did not find newly added apps and skipped them.

## Root cause

`get_session` commits after its `yield`. FastAPI ends a dependency of the default scope `request` after the response and its background tasks (`fastapi/routing.py`, `request_response`).

## Fix

`DbSession = Depends(get_session, scope="function")` in `app/db/session.py` ends the session before the response. All routes and `get_current_user` use it.

Explicit `session.commit()` calls inside routes are unchanged. Some protect a result before a slow call to Apple or RevenueCat; the others are no longer needed for the order, but do no harm.

## Regression test

`backend/tests/test_session_commit_order.py`: order of commit and answer, 500 for a failed commit, and a walk over all routes that finds any session with the default scope.
