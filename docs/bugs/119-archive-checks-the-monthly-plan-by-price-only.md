---
id: 119
title: "The archive check takes one monthly price for the whole plan"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 102 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/app/services/asc/pricing.py, backend/app/api/v1/clone.py, backend/app/mcp/tools/clone.py, backend/tests/test_clone_monthly_plan.py, backend/tests/test_swap_waits_for_approval.py
release:
---

# BUG 119 - The archive check takes one monthly price for the whole plan

> **TL;DR** — A retry took the old product off sale everywhere once the new one had a monthly plan in a single country. It now waits until the new product sells the plan in every country of the old one, and names up to five that are missing. Tested with Apple's documented answers, not against the live API.

## Symptom

From reading the code and Apple's docs, not reproduced.

- The new product has a monthly price in one country, or a price without availability. A retry archives the old product, which sold the plan in more countries.
- The archive posts an empty country list to `POST /v1/subscriptionAvailabilities`, which Apple marks deprecated in favour of `subscriptionPlanAvailabilities`. Whether that also takes the monthly plan off sale is not known, but the step says "source removed from sale".

## Root cause

`has_monthly_plan` asks for one price. Apple controls where a plan is sold with `GET /v1/subscriptions/{id}/planAvailabilities`.

## Fix

- `monthly_plan_territories` reads where a plan is sold: a country counts when it has a monthly price and is in the monthly entry of `planAvailabilities`. For the new product a price that starts later does not count yet.
- The old product goes off sale only when the new one covers all its countries. Otherwise the step names up to five missing ones and counts the rest, and a retry checks again.
- An answer that is incomplete, or has prices but no monthly entry, means "unknown": the old product stays on sale.
- After the archive the plan is read again. If the old product still sells it, the step is failed and says where. Only products with the plan need these extra requests.
- A retry after a failed archive runs only the archive, also before Apple's approval. It used to copy everything again, which replaces the review screenshot of a product that may be in review; an error there would have blocked the archive.

The archive still uses `POST /v1/subscriptionAvailabilities`. Apple marks it deprecated and does not say what it does to the monthly plan, nor whether the new endpoint takes an empty country list. A write that nobody has tried could end the sale of the wrong plan, so that change waits for a real response (backlog B-095).

## Regression test

`backend/tests/test_clone_monthly_plan.py`: a plan in fewer countries keeps the old product on sale and names them; an archive that leaves the plan on sale is failed; the countries are those both priced and available; an incomplete answer is an error. `test_swap_waits_for_approval.py`: a failed archive is repeated alone before and after the approval.
