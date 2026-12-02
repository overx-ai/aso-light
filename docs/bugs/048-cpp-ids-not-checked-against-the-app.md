---
id: 048
title: "CPP routes and tools accept a cpp_id or localization_id that belongs to another app"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/services/asc/cpp.py, backend/app/api/v1/cpp.py, backend/app/mcp/tools/cpp.py, backend/tests/test_cpp_membership.py
---

# BUG 048 - CPP routes and tools accept a cpp_id or localization_id that belongs to another app

> **TL;DR** — CPP read/update/delete/keyword/screenshot paths take `cpp_id` (or a raw `localization_id`) without checking it belongs to the resolved app, so an agent passing app A with app B's page edits or deletes B's page. Bounded by the ASC key (same Apple team). Add the membership guards experiments already have.

## Symptom

`api/v1/cpp.py:96-110` and MCP `cpp_get`, `cpp_update`, `cpp_delete`, `cpp_ensure_localization`, `cpp_keywords_get/set`, `cpp_screenshots_sync`, `cpp_screenshots_delete`, `cpp_list_screenshots`, `cpp_upload_screenshot` never compare the page's app to `app.asc_app_id`.

## Root cause

`services/asc/cpp.py` has no equivalent of `experiment.py:106-140` `_assert_member`.

## Fix

`assert_cpp_in_app` and `assert_localization_in_cpp` in the CPP service raising `ChildResourceNotFoundError`, called from both surfaces (REST maps it to 404).

## Regression test

`backend/tests/test_cpp_membership.py`: `cpp_delete` with another app's page id raises and sends no DELETE.
