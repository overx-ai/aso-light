---
id: 052
title: "Mutation error toasts drop the backend's detail"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: review 2026-12-02
repo: aso-light
files: frontend/src/lib/hooks.ts, frontend/src/lib/errorToast.test.ts, frontend/src/pages/SettingsPage.tsx, backend/app/services/rates/client.py, backend/app/api/v1/asa_app.py, backend/app/api/v1/pricing.py
---

# BUG 052 - Mutation error toasts drop the backend's detail

> **TL;DR** — When something failed, the app often said only "Please try again", or nothing, although the backend had sent the reason. Those actions now show that reason, for ten seconds.

## Symptom

With empty indices, the price preview said "Could not generate price preview"; the backend had sent `No ppp index data for territory 'US'`. 29 actions did this. Five more said nothing at all or replaced the reason in the page: disconnect and test RevenueCat, delete and test an Apple Ads key, remove a negative keyword.

## Root cause

`errorToast` in `lib/hooks.ts` shows the backend's `detail`, but most mutations were written before it existed.

## Fix

- All of them use `errorToast(title, fallback)`; the old text is the fallback when there is no reason, for example without a connection.
- The price export asks for a file, so its error arrives as a file too. `parseBlobError`, until now only in the listing export, reads the reason out of it.
- Messages from `errorToast` stay for ten seconds instead of four. Custom product pages, experiments and Google Play have their own error messages, which show the reason too but stay for four.
- Three backend texts that this would have shown for the first time are clean now: the exchange rate failure carried the raw network error, the removal of a negative keyword the Apple Ads path with its ids, and the subscription screenshot upload Apple's raw text. The rest is [bug 063](063-raw-upstream-error-text-in-remaining-routes.md).

`IntroOffersModal`, named here at first, already used `errorToast`.

## Regression test

`frontend/src/lib/errorToast.test.ts`: the reason, the fallback, an error that arrives as a file, and a scan of all hook files for actions that fail without a reason.
