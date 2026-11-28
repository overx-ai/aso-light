---
id: 031
title: "Partial App Store failures show as success in the frontend"
status: open
priority: p1
created: 2026-11-28
updated: 2026-11-28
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
To do. Suggested: add the fields to the type, show a warning toast listing errors when failed > 0, reuse IntroOffersModal's intro-offer success branch and invalidate introOffers.

## Regression test
A response with failed > 0 shows a warning, not a success.
