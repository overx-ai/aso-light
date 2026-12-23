---
id: 150
title: "MCP tools show raw text for unexpected errors"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 058 review
repo: aso-light
files: backend/app/mcp/server.py, backend/app/mcp/context.py, backend/tests/test_mcp_error_text.py
release:
---

# BUG 150 - MCP tools show raw text for unexpected errors

> **TL;DR** — When an MCP tool fails unexpectedly, the agent gets the raw Python message, which can hold internal details. The swap and clone tools are fixed (bug 058). Nothing to do until this is fixed.

## Symptom

From reading, not reproduced. Let a tool raise an error nobody handles, such as a database error. Expected: a fixed text. Actual: "Error calling tool 'x': " and the raw message.

## Root cause

FastMCP masks nothing by default, and `AscErrorMiddleware` passes on what it does not know.

## Fix

In `AscErrorMiddleware`, replace the text when the error is FastMCP's own wrapper (the prefix check is there) and the cause is no known type, and log the exception. Check first whether `mask_error_details` does this alone: the middleware relies on the wrapper's prefix and `__cause__`.

Also `skipped_sources` of the keyword refresh (`services/keyword_intel/service.py`): it shows `str(exc)` of any unexpected error, in REST too.

## Regression test

A tool that raises `RuntimeError("secret")` answers without "secret"; a deliberate `ToolError` keeps its text.
