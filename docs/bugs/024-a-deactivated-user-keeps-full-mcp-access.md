---
id: 024
title: "A deactivated user keeps full MCP access through an old PAT"
status: fixed
priority: p1
created: 2026-11-28
updated: 2026-11-29
source: audit
repo: aso-light
files: backend/app/mcp/auth.py
release:
---

# BUG 024 - A deactivated user keeps full MCP access through an old PAT

> **TL;DR** — `PATTokenVerifier` checks only `revoked_at`, never `pat.user.is_active`, and PATs never expire, so a deactivated user keeps all MCP tools, including live App Store Connect writes, forever. JWT paths already reject them through `load_active_user`.

## Symptom
Deactivate a user who has a PAT: MCP calls with that PAT still succeed.

## Root cause
backend/app/mcp/auth.py:36 omits the user's active flag (the user is already joined-loaded).

## Fix
`PATTokenVerifier.verify_token` (backend/app/mcp/auth.py) now joins `User` and filters on `User.is_active` in the lookup query. A PAT whose owner is deactivated never matches, so it is refused like a revoked one, which matches `load_active_user` on the JWT paths. The check lives in the SQL, so it does not depend on the relationship's eager-load setting.

## Regression test
backend/tests/test_auth_security_fixes.py: `test_pat_of_a_deactivated_user_is_refused` (verify returns None) and `test_pat_of_an_active_user_is_accepted` (control). Before the fix the deactivated case got back an `AccessToken`.
