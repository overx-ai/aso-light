---
id: 040
title: "Experiment, CPP and bulk-metadata callers catch bare ValueError around ASC JSON"
status: fixed
priority: p3
created: 2026-12-01
updated: 2026-12-01
files: backend/app/services/asc/experiment.py, backend/app/services/asc/cpp.py, backend/app/services/metadata/bulk.py, backend/app/api/v1/experiment.py, backend/app/api/v1/metadata.py, backend/app/mcp/tools/experiment.py, backend/app/mcp/tools/cpp.py, backend/app/mcp/tools/metadata.py
---

# BUG 040 - Bare ValueError around ASC JSON in experiment, CPP and bulk metadata

> **TL;DR** — Same pattern as bug 039: services raise bare `ValueError` for local guards and REST/MCP
> callers catch `ValueError` around calls that parse Apple's JSON, so a `JSONDecodeError` becomes a 400 or
> ToolError with raw Python text. Fixed: guards raise `ASCRequestInvalidError` (keyword intel:
> `UnknownProviderError`) and callers catch only those. Nothing to do.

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

- ASC guards in `experiment.py`, `cpp.py` and `metadata/bulk.py` raise `ASCRequestInvalidError`; the keyword-intel
  unknown-provider guard raises a new `UnknownProviderError` (`services/keyword_intel/service.py`).
- REST experiment/metadata and MCP metadata/keywords catch those types; MCP cpp/experiment map
  `ASCRequestInvalidError` once, in the shared `asc_tool_error()` (`mcp/tools/screenshots.py`), replacing three
  per-site try/excepts. Status codes and messages unchanged.
- Remaining `except ValueError` in `app/api` and `app/mcp` wrap only local base64/PEM decoding.

## Regression test

`backend/tests/test_guard_error_types.py`: an empty treatment update becomes a `ToolError` via `asc_tool_error`;
a `JSONDecodeError` from the service passes through MCP `cpp_update` instead of becoming a `ToolError`.
Existing guard tests in `test_cpp.py`, `test_experiment.py`, `services/metadata/test_bulk.py` now expect
`ASCRequestInvalidError`.
