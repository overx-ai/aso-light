---
id: 050
title: "Price import reports success and discards the file's prices"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: frontend/src/pages/PricingPage.tsx, frontend/src/lib/hooks.ts, frontend/src/components/pricing/
---

# BUG 050 - Price import reports success and discards the file's prices

> **TL;DR** — `handleImport` in `PricingPage.tsx` is an empty callback while `useImportPrices` toasts "Imported N price(s)". The parsed prices go nowhere. Feed them into the existing preview → confirm → apply flow, or remove the button.

## Symptom

Pricing → Import a CSV: a green "Import complete" toast, and no price changes anywhere (`PricingPage.tsx:392-395`, repeated in the IAP tab near `:900`; toast at `hooks.ts:~1571`).

## Root cause

The import endpoint only parses; the page never consumes `PriceImportItem[]`.

## Fix

Open the existing apply-confirm modal pre-filled with the imported territories (matched to price points through the preview endpoint, so the ±50% band and discrete price points still apply), and change the toast to "Parsed N price(s) — review and apply". If the preview endpoint cannot take explicit per-territory targets, remove the Import button and its hook instead and record that here.

## Regression test

A vitest for the mapping from `PriceImportItem[]` to the confirm modal's rows.
