---
id: 106
title: "Removing a product text does not delete it at Apple"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 081 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, frontend/src/components/pricing/LocalizationEditor.tsx, frontend/src/components/pricing/localizationRows.ts, backend/tests/test_subscription_management.py
release:
---

# BUG 106 - Removing a product text does not delete it at Apple

> **TL;DR** — The bin icon next to a saved product text only hides the row. "Save All" reports success and the row comes back. Delete such a text in App Store Connect.

## Symptom

From reading the code; the row coming back follows from it. Open the texts of a product, remove a saved language and save. Expected: the text is deleted, or the page says it cannot do that. Actual: "Localizations saved", and the language is still there.

## Root cause

`_bulk_sync_localizations` creates and updates only. The page sends the remaining rows and has no way to say that one was removed.

## Fix

- The single delete routes exist for subscriptions and in-app purchases: call them for removed rows when the user saves, after a confirmation that names the languages.
- A refused delete keeps the row and shows Apple's reason.
- The MCP bulk tools stay create-and-update; say so in their description.

## Regression test

A removed saved row leads to one delete with its id, a removed unsaved row to none, and a refused delete is shown.
