---
id: 083
title: "An App Store Connect credential cannot be deleted in the app"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: bug 054 review
repo: aso-light
files: frontend/src/pages/CredentialsPage.tsx, frontend/src/lib/hooks.ts, frontend/src/types/index.ts
release:
---

# BUG 083 - An App Store Connect credential cannot be deleted in the app

> **TL;DR** — Deleting an App Store Connect key always fails with "Please try again", even for a key without apps. The dialog also does not say that deleting a key removes its apps and their keyword history here.

## Symptom

From reading the code, not reproduced. Credentials → Delete → confirm. Expected: the key is deleted. Actual: the server answers 409, and the toast hides the reason.

## Root cause

`DELETE /credentials/{id}` requires `confirm_app_count` to equal the number of bound apps, and a missing value does not equal 0. `useDeleteCredential` never sends it. The list already returns `apps_count`, but the `ASCCredential` type leaves it out.

## Fix

- Add `apps_count` to the type and send it, as `useDeletePlayCredential` does.
- The dialog names the key, the number of apps, and what goes with them: keyword history, competitors, synced prices. Nothing changes in App Store Connect.
- Show the server's message on an error (`errorToast`), and reload the list so that a changed count is visible.

## Regression test

A hook or pure-function test: the request carries the count from the list, 0 included. `tsc` covers the type.
