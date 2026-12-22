---
id: 076
title: "Applying a free trial deletes live offers in territories that are not synced"
status: open
priority: p0
created: 2026-12-22
updated: 2026-12-22
source: bug 049 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/services/pricing/sync.py, frontend/src/components/pricing/IntroOffersModal.tsx, backend/tests/test_intro_offer_apply_unsynced.py
release:
---

# BUG 076 - Applying a free trial deletes live offers in territories that are not synced

> **TL;DR** — The free trial that goes with a subscription price apply treats every live offer outside the locally stored territories as an orphan and deletes it at Apple. On an unsynced subscription, "Apply to all territories" deletes every offer, creates none, and shows no message. Until fixed: sync prices first.

## Symptom

Reproduced in review with a fake client, REST and MCP. A subscription has prices and an intro offer at Apple and no local price rows. Send `items: []` with `intro_offer`, as `IntroOffersModal` does. Expected: the offers are kept or replaced, or the request is refused. Actual: the only call is the DELETE of the live offer. The response has no error and `intro_offer_synced=false`, so the modal shows nothing.

Also reached by:
- a partly synced subscription, with items only for synced territories: offers in the others are deleted (reproduced);
- a never-synced subscription, with items only for a territory Apple has not priced (from the code);
- a clone or swap target, which has offers at Apple and no local rows (from the code).

## Root cause

The offer diff builds its targets from local `SubscriptionPrice` rows plus the territories just applied, and deletes every existing offer outside them. A missing row can mean "not priced" or "never synced". The bug 049 check looks only at territories named in `items`.

## Fix

- Build the targets from the prices Apple reports, read once whenever `intro_offer` is present. If that read fails, change no offer.
- Delete an offer as an orphan only when Apple confirms the territory has no price.
- Create the replacement offers safely: a delete followed by a failed create leaves the territory without a trial, so report each such territory by name.
- The modal must show a result in every case, including "nothing changed".

## Regression test

`backend/tests/test_intro_offer_apply_unsynced.py`, REST and MCP: empty cache, partly synced cache and items for an unpriced territory each delete no offer in a priced territory; a failed price read changes nothing; a real orphan is still removed.
