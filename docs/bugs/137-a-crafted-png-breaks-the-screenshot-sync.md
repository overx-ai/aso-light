---
id: 137
title: "A crafted PNG breaks the screenshot sync with a raw error"
status: open
priority: p3
created: 2026-12-23
updated: 2026-12-23
source: spec 018 review
repo: aso-light
files: backend/app/services/asc/screenshots.py, backend/tests/test_mcp_screenshots.py
release:
---

# BUG 137 - A crafted PNG breaks the screenshot sync with a raw error

> **TL;DR** — A PNG with an oversized compressed text block makes Pillow raise a plain `ValueError`. The screenshot sync does not catch it, so the whole run fails with a raw Python message instead of one refused file. Only files in your own sync folder are affected.

## Symptom

Put a PNG with a text-chunk bomb into `<dir>/en-US/01.png` and run `screenshots_sync`. Expected: an `error` row that names the file. Actual: the tool fails with Pillow's message. Found by reading the code; the same case was confirmed and fixed for creative assets.

## Root cause

`_read_export_file` catches `UnidentifiedImageError`, `DecompressionBombError` and `OSError`, but not the `ValueError` that Pillow raises for such a block.

## Fix

Refuse the file on that `ValueError` too, as `_read_image` in `asset_library.py` does. Best with one shared helper that opens an image.

## Regression test

A PNG with such a block gives one `error` row, and the other files are still planned.
