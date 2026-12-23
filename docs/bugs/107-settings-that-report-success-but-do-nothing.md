---
id: 107
title: "Two settings report success or do nothing when saved"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 081 review
repo: aso-light
files: frontend/src/pages/RevenueCatSettingsPage.tsx, frontend/src/pages/AvailabilityPage.tsx, frontend/src/lib/hooks.ts, backend/app/api/v1/availability.py, backend/app/services/asc/availability.py
release:
---

# BUG 107 - Two settings report success or do nothing when saved

> **TL;DR** — Changing the RevenueCat name or project without entering the key again does nothing, although the form says the key may stay blank. The "Auto-enable new territories" switch is never sent to Apple. Enter the key again, and set new territories in App Store Connect.

## Symptom

From reading the code:

- RevenueCat: change the display name, leave the key blank, press "Save changes". Expected: saved. Actual: nothing happens, no message.
- Availability: turn "Auto-enable new territories Apple adds" off and save. Expected: Apple stores it, or the page says it cannot. Actual: a "saved" message, and the switch goes back.

## Root cause

`handleSave` in `RevenueCatSettingsPage.tsx` returns when the key is empty, although a PATCH route without a key exists. `set_app_availability` accepts the flag for new territories but does not send it (see its docstring).

## Fix

- RevenueCat: with a blank key use the PATCH route. It cannot clear the app id yet; add that.
- Availability: check in Apple's docs whether the flag can be changed after the first setup. If so, send it. If not, show the state as text with a link instead of a switch.

## Regression test

Backend: a PATCH without a key keeps the stored key and can clear the app id. Frontend: a pure function picks the request for a blank and a filled key.
