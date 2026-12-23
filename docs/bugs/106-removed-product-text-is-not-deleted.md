---
id: 106
title: "Removing a product text does not delete it at Apple"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 081 review
repo: aso-light
files: frontend/src/lib/productTexts.ts, frontend/src/lib/productTexts.test.ts, frontend/src/lib/hooks.ts, frontend/src/lib/resultToasts.ts, frontend/src/components/pricing/LocalizationEditor.tsx, frontend/src/components/pricing/localizationRows.ts, frontend/src/pages/PricingPage.tsx, backend/app/mcp/tools/pricing.py
release:
---

# BUG 106 - Removing a product text does not delete it at Apple

> **TL;DR** — The bin icon next to a saved product text only hid the row; "Save All" reported success and the row came back. Saving now asks first and then deletes the removed languages at Apple. If you removed languages earlier, check that they are gone.

## Symptom

From reading the code; the row coming back follows from it. Open the texts of a product, remove a saved language and save. Expected: the text is deleted, or the page says it cannot do that. Actual: "Localizations saved", and the language is still there.

## Root cause

`_bulk_sync_localizations` creates and updates only. The page sends the remaining rows and has no way to say that one was removed.

## Fix

- "Save All" asks before it deletes, naming the languages. It saves the texts first and then deletes each removed language by its id. If the texts cannot be saved, nothing is deleted.
- A language Apple does not delete shows up again and the message gives the reason. The list is loaded again then, because a delete whose answer was lost may have worked.
- A new row can be saved into an existing text of the same language (`th` into `th-TH`, or an imported `en_US` into `en-US`). That text is not deleted, even if its row was removed.
- Subscriptions and in-app purchases share one hook, `useSaveProductTexts`.
- The bulk tools for AI agents still never delete, and say so.

## Regression test

- `frontend/src/lib/productTexts.test.ts`: one delete per removed language by id and after the texts, a refused one is reported and kept, none when the texts fail, none for a text just written.
- `localizationRows.test.ts` (an unsaved removed row leads to no delete), `resultToasts.test.ts`.
- Checked in a browser with a fake backend for both product kinds: question, cancel, one deleted and one refused language. Also: a text re-created at Apple while the question is open, and one just imported as `en_US`, are not deleted.
