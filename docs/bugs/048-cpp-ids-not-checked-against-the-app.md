---
id: 048
title: "CPP routes and tools accept a cpp_id or localization_id that belongs to another app"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/services/asc/cpp.py, backend/app/api/v1/cpp.py, backend/app/mcp/tools/cpp.py, backend/tests/test_cpp_membership.py
---

# BUG 048 - CPP routes and tools accept a cpp_id or localization_id that belongs to another app

> **TL;DR** — CPP read/update/delete/keyword/screenshot paths took `cpp_id` (or a raw `localization_id`) without checking it belonged to the resolved app, so an agent passing app A with app B's page edited or deleted B's page. Bounded by the ASC key (same Apple team). Fixed: the page must be in the app's own list and the localization on one of that page's versions, checked before any call names them. `cpp_list_screenshots` and `cpp_upload_screenshot` now require `cpp_id`.

## Symptom

`api/v1/cpp.py:96-110` and MCP `cpp_get`, `cpp_update`, `cpp_delete`, `cpp_ensure_localization`, `cpp_keywords_get/set`, `cpp_screenshots_sync`, `cpp_screenshots_delete`, `cpp_list_screenshots`, `cpp_upload_screenshot` never compare the page's app to `app.asc_app_id`.

## Root cause

`services/asc/cpp.py` had no equivalent of `experiment.py:106-140` `_assert_member`. Both surfaces verified
that the caller owns the app, then sent the `cpp_id` straight to `/appCustomProductPages/{id}…`, which Apple
answers for any app of the key's team. `cpp_list_screenshots` and `cpp_upload_screenshot` took a bare
`localization_id` with no page at all, so there was nothing to check it against.

## Fix

- `ASCCustomProductPageService.assert_cpp_in_app(asc_app_id, cpp_id)` lists the app's pages;
  `assert_localization_in_cpp(cpp_id, localization_id)` walks that page's versions and their localizations.
  Both raise `ChildResourceNotFoundError`. Cost: one extra ASC GET per call (two or more for a localization).
- REST `GET /apps/{id}/cpps/{cpp_id}` asserts first; `_asc_502` maps the error to 404.
- MCP `cpp_get`, `cpp_update`, `cpp_delete`, `cpp_ensure_localization`, `cpp_keywords_get`, `cpp_keywords_set`
  and `cpp_screenshots_delete` assert first; the shared `asc_tool_error()` already maps the error to
  `ToolError`. `cpp_target` asserts in its binder, which covers `cpp_screenshots_sync` and `cpp_previews_sync`.
- **Signature change:** `cpp_list_screenshots` and `cpp_upload_screenshot` gained a required `cpp_id`
  (`app_id, cpp_id, localization_id, …`), as the experiment tools carry their parent ids. A reverse lookup
  from the localization was not used: it needs `?include=appCustomProductPage` on the version, which is
  unverified against live ASC.

Not covered, same pattern, read-only: the Compare montage (`services/visual/compare.py`
`build_comparison`, behind `GET /apps/{id}/screenshots/compare` and MCP `screenshots_compare`) reads a
`cpp_id`'s screenshots and name unchecked. It is outside this bug's files and needs its own item.

## Regression test

`backend/tests/test_cpp_membership.py`:

- each of the seven `cpp_id` tools, given another app's page, raises "Custom Product Page not found for this
  app" and makes no call to any path of that page (so no DELETE, PATCH or POST);
- the sync binder refuses the same way;
- `cpp_list_screenshots` and `cpp_upload_screenshot` refuse a localization of another page, and a foreign page
  with its own localization;
- REST `get_cpp` is a 404;
- the app's own page and localization still pass.
