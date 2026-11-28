---
id: 031
title: "Partial App Store failures show as success in the frontend"
status: fixed
priority: p1
created: 2026-11-28
updated: 2026-11-29
source: audit
repo: aso-light
files: frontend/src/lib/hooks.ts, frontend/src/types/index.ts
release:
---

# BUG 031 - Partial App Store failures show as success in the frontend

> **TL;DR** — Bulk localization saves ignore the backend's `failed`/`errors`, and `useApplyPrices` ignores `intro_offer_error`/`intro_offer_failed` and never refreshes intro offers, so partial ASC failures show a green toast and missing localizations or trials go unnoticed.

## Symptom
Save localizations where one locale fails in ASC, or apply prices with the free-trial toggle when the intro offer fails: a green success toast appears.

## Root cause
types/index.ts:267 omits `failed` and `errors`; hooks.ts:828, ~883 and :491 always show success; `queryKeys.introOffers` is not invalidated.

## Fix
`BulkLocalizationResponse` in `frontend/src/types/index.ts` now carries `failed` and `errors`, matching `backend/app/schemas/pricing.py` (`PriceApplyResponse` already had `intro_offer_synced`/`intro_offer_failed`/`intro_offer_error`). The toast decision moved into pure functions in `frontend/src/lib/resultToasts.ts`: `localizationSaveToast` (yellow "with warnings" listing up to three errors when `failed > 0`) and `priceApplyToast` (yellow when prices failed or were skipped, or the intro offer failed, with the errors and the intro-offer error in the message; "Free trial applied." on a clean intro sync). `useSaveSubscriptionLocalizations`, `useSaveIAPLocalizations`, `useApplyPrices` and `useApplyIAPPrices` use them, and `useApplyPrices` invalidates `queryKeys.introOffers` when the request carried an `intro_offer`.

## Regression test
`frontend/src/lib/resultToasts.test.ts`: `failed > 0` on a localization save and a failed intro offer on apply both give a yellow toast that names the errors; clean results stay green. Run first against the old logic lifted unchanged, both cases failed with `expected 'green' to be 'yellow'`.
