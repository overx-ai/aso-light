---
id: 024
title: "A deactivated user keeps full MCP access through an old PAT"
status: open
priority: p1
created: 2026-11-28
updated: 2026-11-28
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
To do. Suggested: reject when `not pat.user.is_active`.

## Regression test
A PAT whose user is inactive is refused (next to test_auth_security_fixes).
