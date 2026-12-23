---
id: 107
title: "Two settings report success or do nothing when saved"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 081 review
repo: aso-light
files: frontend/src/pages/RevenueCatSettingsPage.tsx, frontend/src/pages/AvailabilityPage.tsx, frontend/src/lib/revenueCatSave.ts, frontend/src/lib/hooks.ts, backend/app/api/v1/revenuecat.py, backend/app/mcp/tools/revenuecat.py, backend/app/schemas/revenuecat.py, backend/app/schemas/availability.py, backend/app/api/v1/availability.py, backend/app/mcp/tools/availability.py, backend/app/services/asc/availability.py, backend/app/api/v1/pricing.py
release:
---

# BUG 107 - Two settings report success or do nothing when saved

> **TL;DR** — Changing the RevenueCat name, project or app without entering the key again did nothing; it is saved now. The switch for new countries never reached Apple, and Apple documents no way to change it from here, so the page shows its state with a link. If you used that switch, check the setting in App Store Connect.

## Symptom

From reading the code:

- RevenueCat: change the display name, leave the key blank, press "Save changes". Expected: saved. Actual: nothing happens, no message.
- Availability: turn "Auto-enable new territories Apple adds" off and save. Expected: Apple stores it, or the page says it cannot. Actual: a "saved" message, and the switch goes back.

## Root cause

`handleSave` in `RevenueCatSettingsPage.tsx` returns when the key is empty, although a PATCH route without a key exists. `set_app_availability` accepts the flag for new territories but does not send it (see its docstring).

## Fix

- RevenueCat: with a blank key the page sends only the changes to the PATCH route, and the stored key stays. `rc_app_id: null` clears the RevenueCat app; a blank name or project is refused, and a blank key keeps the stored one. The tool for AI agents shares the code; an empty `rc_app_id` clears it there.
- Availability: Apple documents creating and reading `appAvailabilities`, but no update ([create](https://developer.apple.com/documentation/appstoreconnectapi/post-v2-appavailabilities)). Its help describes the choice for new countries only [in App Store Connect](https://developer.apple.com/help/app-store-connect/manage-your-apps-availability/manage-availability-for-your-app-on-the-app-store). So the switch is gone, the page shows the state (or that Apple did not say) and links there, and an update that carries the flag is refused instead of ignored.

## Regression test

- `backend/tests/test_settings_save.py`: a PATCH without a key keeps it, `null` clears the app, a blank project and the availability flag are refused; REST and tool.
- `backend/tests/test_asc_raw_http_removed.py`: a missing flag in Apple's answer is not shown as on.
- `frontend/src/lib/revenueCatSave.test.ts`: the request for a blank and a filled key.
- Checked in a browser with a fake backend.
