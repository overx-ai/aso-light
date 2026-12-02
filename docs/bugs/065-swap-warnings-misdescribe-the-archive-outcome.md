---
id: 065
title: "Swap warnings say the old product is archived when it was left on sale"
status: open
priority: p3
created: 2026-12-02
updated: 2026-12-02
source: bug 042 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/mcp/tools/swap.py, backend/tests/test_swap_warning_texts.py
---

# BUG 065 - Swap warnings say the old product is archived when it was left on sale

> **TL;DR** — `TRANSITION_NOTE` always says "The old productId is archived", and `ARCHIVE_INCOMPLETE_WARNING` says "verify the old product is off sale" even on a clean run with `auto_archive=False` or after the archive was deliberately skipped. Make both texts depend on `archive_status` and on whether the archive was requested.

## Symptom

- `backend/app/mcp/tools/swap.py` `TRANSITION_NOTE`: fixed text, returned on every swap.
- `backend/app/api/v1/clone.py` `_swap_warnings`: `archive_status in {"failed", "skipped"}` → `ARCHIVE_INCOMPLETE_WARNING`, and `skipped` is also the value when the caller never asked for an archive.

## Root cause

`archive_status` has one `skipped` value for three outcomes: not requested, gated by earlier errors (bug 042), and Apple-cannot-archive (IAP).

## Fix

Pass whether the archive was requested (the operation's stored scope) into `_swap_warnings`; no warning when it was not requested, "old product left on sale — earlier steps failed" when gated, the current text only on `failed`. Word `TRANSITION_NOTE` from the same outcome.

## Regression test

`backend/tests/test_swap_warning_texts.py`: one case per outcome (not requested, gated, failed, done).
