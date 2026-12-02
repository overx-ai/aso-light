---
id: 060
title: "Seven REST/MCP modules still answer an ASC failure with Apple's raw message"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: bug 048 review
repo: aso-light
files: backend/app/api/v1/cpp.py, backend/app/api/v1/credentials.py, backend/app/api/v1/experiment.py, backend/app/api/v1/screenshots.py, backend/app/mcp/tools/metadata.py, backend/app/mcp/tools/reviews.py, backend/app/mcp/tools/screenshots.py, backend/tests/test_asc_error_detail_everywhere.py
---

# BUG 060 - Seven modules still answer an ASC failure with Apple's raw message

> **TL;DR** — Eleven catch sites build `f"ASC API error: {exc.message}"` instead of `asc_http_exception(exc)` / `asc_error_detail(exc)`: a revoked key shows Apple's auth text with no "re-upload your .p8" hint, and a network failure is a 502, not a 504. No logout risk — none forwards Apple's 401.

## Symptom

`grep -rn 'ASC API error: {' backend/app`: REST `cpp.py` (`_asc_502`), `credentials.py`, `experiment.py`, `screenshots.py`; MCP `metadata.py` (4), `reviews.py`, `screenshots.py` (2).

## Root cause

Bugs 027/037 converted the modules they listed; these sites were not in either file set.

## Fix

REST: `raise asc_http_exception(exc)`. MCP: `ToolError(asc_error_detail(exc))`. One identical edit per site; update tests that assert the old 502 text.

## Regression test

`backend/tests/test_asc_error_detail_everywhere.py`: no source file under `app/api` or `app/mcp` contains the literal `ASC API error: {` (grep-style guard, like `test_mcp_tool_names.py`).
