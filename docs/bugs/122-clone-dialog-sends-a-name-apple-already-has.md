---
id: 122
title: "The clone dialog sends a name that Apple already has"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 104 review
repo: aso-light
files: frontend/src/components/pricing/CloneVersionBumpModal.tsx, frontend/src/pages/PricingPage.tsx
release:
---

# BUG 122 - The clone dialog sends a name that Apple already has

> **TL;DR** — The clone dialog sent the name of the old product, although Apple wants a different one for each product, so a default clone could fail. The field is empty now, and the new product id is used as the name. Nothing to do.

## Symptom

That the old name is sent is reproduced in a browser with a fake backend, for subscriptions and in-app purchases. That Apple refuses it is not tried. Open the clone dialog and press "Run clone" without changing anything. Expected: a new product. Probably actual: the step "create_subscription" or "create_iap" fails, because the name is taken.

## Root cause

The dialog starts with `target.name` and sends it. A comment in `services/asc/clone.py` says that Apple requires a unique reference name within the app, and the backend uses the new product id when no name is sent. The MCP tools send none.

## Fix

- The field starts empty and shows the new product id as its placeholder. Spaces alone count as empty.
- It is called "Reference name", as in App Store Connect, and says that each product needs a different one. The names customers see come from the localizations.
- Apple allows 64 characters for a name and 100 for a product id. The field takes no more than 64, and a longer product id needs a typed name before the clone can start.

## Regression test

No automated test for the wiring, as in bug 104. Checked in a browser with a fake backend, for both kinds: the default clone sends `new_name: null`, a typed name is sent as typed, spaces are sent as `null`.
