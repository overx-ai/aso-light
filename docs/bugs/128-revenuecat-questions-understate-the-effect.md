---
id: 128
title: "RevenueCat questions and forms understate the effect"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 112 review
repo: aso-light
files: frontend/src/pages/RevenueCatEntitlementsPage.tsx
release:
---

# BUG 128 - RevenueCat questions and forms understate the effect

> **TL;DR** — The questions before archiving an offering, archiving an entitlement or deleting a package now say what customers notice. The form that attaches products to an entitlement says that past buyers get access too. RevenueCat does not document what archiving an entitlement does to customers who have it, so try it first on one that only a test customer has.

## Symptom

From reading the code and RevenueCat's documentation, not reproduced:

- "Archive offering" does not say that apps stop receiving it, nor that it is the current one.
- "Archive entitlement" does not mention customer access.
- "Delete package" does not name the offering, and keys such as `$rc_monthly` repeat in each offering.
- "Attach products" to an entitlement does not say that past buyers get access too.

## Root cause

The questions were written when only the missing question was the bug (bug 054).

## Fix

- **Archive offering:** says that apps stop receiving it, which RevenueCat documents ("Inactive offerings are not returned by the SDK"), and names the current offering as such.
- **Archive entitlement:** says that the effect on customers is not documented and that they can lose access. RevenueCat's pages only say that the entitlement becomes inactive.
- **Delete package:** names the offering, also in the title of the form that attaches products to a package.
- **Attach products to an entitlement:** says that customers who already bought one of the products get the entitlement too, and that a subscription gives it only while it runs, as RevenueCat documents.
- The remaining icon buttons have names for screen readers, with the row they belong to.

## Regression test

No automated test for the texts, as in bug 112. Checked in a browser with a fake backend: each text names the item and the effect.
