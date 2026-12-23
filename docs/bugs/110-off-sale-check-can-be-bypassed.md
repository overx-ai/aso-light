---
id: 110
title: "A save can still take the app off sale everywhere"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 084 review
repo: aso-light
files: backend/app/services/asc/availability.py, backend/app/api/v1/availability.py, backend/app/mcp/tools/availability.py, backend/app/schemas/availability.py, frontend/src/pages/AvailabilityPage.tsx, frontend/src/lib/availabilityQuestion.ts, backend/tests/test_asc_raw_http_removed.py, backend/tests/test_availability_guards.py
release:
---

# BUG 110 - A save can still take the app off sale everywhere

> **TL;DR** — A save could take the app off sale everywhere, if only a country stayed on that Apple does not list for the app, or that Apple then refused to turn on. Both now change nothing and say why. Nothing to do.

## Symptom

Reproduced with a fake Apple server, through REST and MCP:

- Turn everything off except a country that Apple does not list for the app, then save. Expected: refused. Actual: all real countries are turned off.
- Turn one country on and all others off. Apple refuses the "on" change and accepts the "off" changes. Expected: the app stays on sale somewhere. Actual: it is off everywhere.

The same call exists as the MCP tool `availability_update`.

## Root cause

REST and MCP compare the request with the static list of 203 countries. `set_app_availability` knows which ones Apple lists, skips the others silently, and changes the rest all at once, in no fixed order.

## Fix

- `set_app_availability` refuses a save when no country that Apple lists would stay on. The two copies of the check in REST and MCP are gone.
- Countries are turned on first. If none of those that should stay on is on afterwards, nothing is turned off, and the error names Apple's reason. After an unreadable answer the state is read again before giving up.
- The response has `listed` for each country. The page shows an unlisted one as "Not available", without a button, and does not count it.

**Limits.** The check uses the state read at the start. A change made at the same moment, in App Store Connect or by a second save here, is not seen. A country on pre-order counts as on sale.

## Regression test

`backend/tests/test_asc_raw_http_removed.py`, through REST and MCP: only an unlisted country left on is refused without a change; a refused or unreadable "on" turns nothing off; "on" is sent before "off". The page was checked in a browser with a fake backend.
