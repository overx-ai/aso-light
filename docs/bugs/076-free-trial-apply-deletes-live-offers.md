---
id: 076
title: "Applying a free trial deletes live offers in territories that are not synced"
status: fixed
priority: p0
created: 2026-12-22
updated: 2026-12-22
source: bug 049 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/services/pricing/sync.py, frontend/src/components/pricing/IntroOffersModal.tsx, backend/tests/test_intro_offer_apply_unsynced.py
release:
---

# BUG 076 - Applying a free trial deletes live offers in territories that are not synced

> **TL;DR** — Applying a free trial deleted live offers in every territory whose price was not synced here, without a message. It now uses only what Apple reports, deletes nothing when that answer is missing or incomplete, and always shows a result. Nothing to do.

## Symptom

Reproduced in review with a fake client, REST and MCP. A subscription has prices and an intro offer at Apple and no local price rows. Send `items: []` with `intro_offer`, as `IntroOffersModal` does. Expected: the offers are kept or replaced, or the request is refused. Actual: the only call is the DELETE of the live offer. The response has no error and `intro_offer_synced=false`, so the modal shows nothing.

Also reached by:
- a partly synced subscription, with items only for synced territories: offers in the others are deleted (reproduced);
- a never-synced subscription, with items only for a territory Apple has not priced (from the code);
- a clone or swap target, which has offers at Apple and no local rows (from the code).

## Root cause

The offer diff builds its targets from local `SubscriptionPrice` rows plus the territories just applied, and deletes every existing offer outside them. A missing row can mean "not priced" or "never synced". The bug 049 check looks only at territories named in `items`. Three more faults in the same block:

- all deletes ran before the first create, so one reason to refuse the new offer emptied every territory;
- failed deletes were only logged, and only one offer per territory was remembered;
- the offer list read one page and did not ask Apple for the territory in `fields`, so an offer could be missed.

## Fix

- `apply_free_trial` in `backend/app/services/pricing/intro_offers.py` replaces the REST and MCP copies. It reads
  Apple's price territories and offers after the price writes; local rows are not used.
- A failed or incomplete read changes nothing and is reported.
- An offer is an orphan only when Apple has no price there, now or scheduled. No prices at all, or an answer without
  every territory this apply sent a price to, removes nothing.
- A changed offer is deleted and created again per territory. After a create that fails, or a delete or create
  whose outcome is unknown (network failure, 5xx, unreadable answer), that territory is named with the reason and no
  further offer is replaced. At most two territories can be affected per apply. The old offer is not restored: a paid one needs a price point, and a
  create that timed out may have worked.
- `_all_pages` in `services/asc/pricing.py` raises on a page without `data`. It counted as an empty page, so a cut-off
  price list could have made a priced territory look like an orphan. Price sync and price ladders use it too.
- Every confirmed delete logs the offer id.
- Offers it does not understand are left alone and named.
- The modal shows a result in every case, with the backend's message on an error.

Known limit: with `items: []` there is no price to compare the answer with. If Apple's list lags behind a price set
moments earlier, an offer there could still count as an orphan.

The rules are in [doc 005](../005-subscription-management.md#free-trial-in-every-priced-territory).

## Regression test

`backend/tests/test_intro_offer_apply_unsynced.py`, REST and MCP: empty cache, partly synced cache and an item for an
unpriced territory delete no offer in a priced territory; a failed read changes nothing; a real orphan is removed; a
refused replacement is named and stops further deletes; offers it does not understand are left alone.
`frontend/src/lib/resultToasts.test.ts` covers the toast.
