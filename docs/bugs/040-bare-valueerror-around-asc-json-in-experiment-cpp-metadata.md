---
id: 040
title: "Experiment, CPP and bulk-metadata callers catch bare ValueError around ASC JSON"
status: open
priority: p3
created: 2026-12-01
updated: 2026-12-01
files: backend/app/services/asc/experiment.py, backend/app/services/asc/cpp.py, backend/app/services/metadata/bulk.py, backend/app/api/v1/experiment.py, backend/app/api/v1/metadata.py, backend/app/mcp/tools/experiment.py, backend/app/mcp/tools/cpp.py, backend/app/mcp/tools/metadata.py
---

# BUG 040 - Bare ValueError around ASC JSON in experiment, CPP and bulk metadata

> **TL;DR** — Same pattern as bug 039: services raise bare `ValueError` for local guards and REST/MCP
> callers catch `ValueError` around calls that parse Apple's JSON, so a `JSONDecodeError` becomes a 400 or
> ToolError with raw Python text. Fix: guards raise `ASCRequestInvalidError`, callers catch that.

## Symptom

A malformed Apple body during an experiment/treatment update, CPP update or bulk metadata preview/apply would
come back as a confident 4xx whose detail is the `JSONDecodeError` message. Found by the bug 039 review; not
reproduced live.

## Root cause

Services raise `ValueError`: `app/services/asc/experiment.py:244,442`, `app/services/asc/cpp.py:359`,
`app/services/metadata/bulk.py:159-180`. Callers catch it: `app/api/v1/experiment.py:310`,
`app/api/v1/metadata.py:313,348`, `app/mcp/tools/experiment.py:150,257`, `app/mcp/tools/cpp.py:143`,
`app/mcp/tools/metadata.py:358,404`.

## Fix

## Regression test
