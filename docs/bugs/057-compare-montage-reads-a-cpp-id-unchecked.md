---
id: 057
title: "Screenshot compare reads a cpp_id that may belong to another app"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: bug 048 follow-up
repo: aso-light
files: backend/app/services/visual/compare.py, backend/app/api/v1/screenshots.py, backend/app/mcp/tools/screenshots.py, backend/tests/test_compare_membership.py
---

# BUG 057 - Screenshot compare reads a cpp_id that may belong to another app

> **TL;DR** — `build_comparison` reads the screenshots and name of whatever `cpp_id` the caller sends, so the compare montage shows another app's Custom Product Page. Same hole as bug 048, read-only; fix is one `assert_cpp_in_app` call before the first page read.

## Symptom

`GET /apps/{id}/screenshots/compare?cpp_id=…` and MCP `screenshots_compare` pass the id straight to `build_comparison` (`services/visual/compare.py:163-169`), which calls `get_cpp_localization_id(cpp_id, …)` and `get_cpp(cpp_id)` with no membership check. The REST route also answers an ASC failure with `detail=f"ASC API error: {exc.message}"` instead of `asc_http_exception(exc)`.

## Root cause

Bug 048 guarded the CPP routes and tools; this caller sits in the screenshots module and was outside its file set.

## Fix

Call `ASCCustomProductPageService.assert_cpp_in_app(asc_app_id, cpp_id)` (bug 048) at the top of `build_comparison`; map `ChildResourceNotFoundError` to 404 / `ToolError`, and route the REST ASC error through `asc_http_exception`.

## Regression test

`backend/tests/test_compare_membership.py`: a page of another app → 404 / `ToolError` and no page read; the app's own page still renders.
