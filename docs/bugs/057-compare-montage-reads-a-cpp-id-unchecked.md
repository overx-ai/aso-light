---
id: 057
title: "Screenshot compare reads a cpp_id that may belong to another app"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: bug 048 follow-up
repo: aso-light
files: backend/app/services/visual/compare.py, backend/app/api/v1/screenshots.py, backend/app/mcp/tools/screenshots.py, backend/tests/test_compare_membership.py, backend/tests/test_visual_compare.py
---

# BUG 057 - Screenshot compare reads a cpp_id that may belong to another app

> **TL;DR** — `build_comparison` read the screenshots and name of whatever `cpp_id` the caller sent, so the compare montage showed another app's Custom Product Page. Fixed: `assert_cpp_in_app` runs before the first page read — REST 404, MCP `ToolError`. Nothing to do.

## Symptom

`GET /apps/{id}/screenshots/compare?cpp_id=…` and MCP `screenshots_compare` pass the id straight to `build_comparison` (`services/visual/compare.py:163-169`), which calls `get_cpp_localization_id(cpp_id, …)` and `get_cpp(cpp_id)` with no membership check. The REST route also answers an ASC failure with `detail=f"ASC API error: {exc.message}"` instead of `asc_http_exception(exc)`.

## Root cause

Bug 048 guarded the CPP routes and tools; this caller sits in the screenshots module and was outside its file set.
Both surfaces verified that the caller owns the app, then handed the `cpp_id` to `build_comparison`, whose
`/appCustomProductPages/{id}…` reads Apple answers for any app of the key's team.

## Fix

- `build_comparison` calls `ASCCustomProductPageService.assert_cpp_in_app(asc_app_id, cpp_id)` (bug 048) first,
  before the default-page reads and before any call that names the page. Cost: one extra ASC GET per montage.
- REST `GET /apps/{id}/screenshots/compare` maps `ChildResourceNotFoundError` to 404 with the guard's fixed
  text, and an ASC failure goes through `asc_http_exception(exc)` instead of `ASC API error: {exc.message}`
  (an Apple 401/403 is now a 502 "re-upload your .p8"; Apple's 400/404/409/422/429 keep their status, no
  prefix; a network failure is a 504 with a fixed detail).
- MCP `screenshots_compare` maps `ChildResourceNotFoundError` to a `ToolError` with the same text. Its ASC
  branch already used `asc_error_detail` and is unchanged. Both surfaces need the explicit clause: without it
  the error falls into their `except Exception` and reads "Could not build the comparison montage."

## Regression test

`backend/tests/test_compare_membership.py`:

- REST compare with another app's page is a 404 "Custom Product Page not found for this app", and MCP
  `screenshots_compare` raises a `ToolError` with the same text; neither makes a call to any path of that page;
- the app's own page still renders a PNG;
- an Apple 401 on the REST route is a 502 with the fixed key-rejected detail, not Apple's text.

`backend/tests/test_visual_compare.py` drives the compositor with `asc_client=object()`, so its service stubs
now include `assert_cpp_in_app`.
