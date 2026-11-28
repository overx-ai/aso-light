---
id: 028
title: "Directory sync tools read the server's filesystem for any tenant"
status: fixed
priority: p1
created: 2026-11-28
updated: 2026-11-29
source: audit
repo: aso-light
files: backend/app/services/asc/asset_sync.py, backend/app/core/config.py, backend/app/mcp/tools/screenshots.py, backend/app/mcp/context.py, backend/app/services/asc/screenshots.py, backend/app/services/asc/previews.py
release:
---

# BUG 028 - Directory sync tools read the server's filesystem for any tenant

> **TL;DR** — The screenshot and preview sync tools read `SCREENSHOT_SYNC_ROOTS` (default `~/JACK`) for every user, and registration is open, so any registered user can list folder names under the root and upload any App Store-sized image or video found there to their own ASC app, leaking the host's other projects' assets.

## Symptom
A freshly registered user runs `screenshots_sync` with a directory under the root: error rows list folder names, and matching files from other projects are uploaded.

## Root cause
asset_sync.py:702 resolves directories against a server-wide root from config.py:39 with no per-user scoping.

## Fix
Sync folders are per user (owner's choice).
- `SCREENSHOT_SYNC_ROOTS` is a JSON object, `{email: [folders]}`, matched case-insensitively and defaulting to `{}`. A user with no entry has no folders.
- `run_asset_sync` (the one path behind all six directory-sync tools) loads the caller from the PAT's `user_id` (`resolve_current_user`). It then resolves `dir` with `resolve_sync_dir(directory, sync_roots_for(user.email))` before the app is resolved or any ASC client is built.
- No folders: "No sync folders are configured for your account." A path outside them: "`<dir>` is outside your sync folders." Neither message names a folder, so no tenant learns another's paths.
- The per-locale, per-file, poster and apply-time re-read checks no longer read global settings. They are held to the resolved export directory (`path.resolve().is_relative_to(root)`; `ExportFile.root` carries it to the apply), so a symlink out of the export is still refused. The global `within_sync_roots` / `_sync_roots` are gone.

## Regression test
`backend/tests/test_mcp_screenshots.py`:
- `test_sync_refuses_a_user_without_sync_folders_before_any_asc_call`
- `test_sync_refuses_a_folder_configured_only_for_another_user` (the exact message, no folder listed, no ASC call)
- `test_sync_reads_the_users_own_folder_matching_the_email_case_insensitively`
- `test_sync_refuses_a_dir_outside_the_allowlist` and `test_sync_refuses_a_symlink_inside_the_export_that_leaves_the_allowlist` (symlink escapes)

The CPP, treatment and preview suites run the same path through the dict-form helper `_allow_sync`.
