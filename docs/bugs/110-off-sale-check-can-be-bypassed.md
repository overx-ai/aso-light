---
id: 110
title: "A save can still take the app off sale everywhere"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 084 review
repo: aso-light
files: backend/app/services/asc/availability.py, backend/app/api/v1/availability.py, backend/app/mcp/tools/availability.py, backend/app/schemas/availability.py, backend/tests/test_availability_guards.py
release:
---

# BUG 110 - A save can still take the app off sale everywhere

> **TL;DR** — The server refuses to turn every country off, but it counts countries that Apple does not list for the app. If only such a country stays on, the app goes off sale everywhere. Until fixed, keep a country on that is on sale now, for example your main market.

## Symptom

From reading the code, not reproduced:

- Turn everything off except a country that Apple does not list for the app, then save. Expected: refused. Actual: all real countries are turned off.
- Turn one country on and all others off. Apple refuses the "on" change and accepts the "off" changes. Expected: the app stays on sale somewhere. Actual: it is off everywhere.

The same call exists as the MCP tool `availability_update`.

## Root cause

REST and MCP compare the request with the static list of 203 countries. `set_app_availability` knows which ones Apple lists, skips the others silently, and changes the rest all at once, in no fixed order.

## Fix

- Move the check into `set_app_availability`: refuse when no country that Apple lists would stay on. Drop the two copies.
- Turn countries on first. If none of the countries that should stay on is on afterwards, turn nothing off and say why.
- Mark countries Apple does not list in the response, so the page can show them as not available instead of off.

## Regression test

Only an unlisted country left on is refused without a change; a refused "on" change leaves the others on; a normal save still changes only what differs.
