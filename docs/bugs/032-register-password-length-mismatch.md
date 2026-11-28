---
id: 032
title: "Register accepts 6-character passwords the backend rejects"
status: fixed
priority: p2
created: 2026-11-28
updated: 2026-11-29
source: audit
repo: aso-light
files: frontend/src/pages/RegisterPage.tsx, backend/app/schemas/auth.py
release:
---

# BUG 032 - Register accepts 6-character passwords the backend rejects

> **TL;DR** — The register form allows 6+ characters while the backend requires 8–72 (and bcrypt counts bytes, so a long Cyrillic password gives a 500); users see only "Could not create account".

## Symptom
Register with a 7-character password: generic error with no reason.

## Root cause
RegisterPage.tsx:39 validates 6+; schemas/auth.py:15/22 count characters, not bytes, and LoginRequest has no cap.

## Fix
`backend/app/schemas/auth.py` adds a shared `BcryptPassword` type whose validator rejects `len(password.encode()) > 72` with a `PydanticCustomError` ("Password is too long: at most 72 bytes ..."). `LoginRequest.password` and `RegisterRequest.password` (still `min_length=8`) both use it, so an over-long UTF-8 password is a 422 before the route reaches bcrypt (bcrypt 5 raised `ValueError`, a 500). The old character-based `max_length=72` was dropped: the byte check is stricter. `RegisterPage.tsx` validates 8-72 characters and shows the backend detail through `apiErrorMessage`, so a 409 or a 422 reason now reaches the user.

## Regression test
`backend/tests/test_auth_password_bytes.py`: a 40-character Cyrillic password (80 bytes) posted to `/auth/register` (free email) and `/auth/login` (stored user, so bcrypt runs) returns 422. Both failed first with `assert 500 == 422`. The form check has no automated test: the frontend has no DOM test setup (no jsdom/testing-library).
