---
id: 112
title: "Three RevenueCat actions run without a question"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 084 review
repo: aso-light
files: frontend/src/pages/RevenueCatEntitlementsPage.tsx
release:
---

# BUG 112 - Three RevenueCat actions run without a question

> **TL;DR** — Detaching a RevenueCat product, which can take paid access away from customers, and changing the current offering ran on one click. All three actions now ask first. Nothing to do.

## Symptom

Reproduced in a browser with a fake backend. On the RevenueCat page, each of these sends the change at once:

- detach a product from an entitlement (line 209)
- detach a product from a package (line 368)
- "Make current" on an offering, which changes the default paywall offering (line 507)

## Root cause

Bug 054 covered archive and delete on this page, not these three.

## Fix

- `confirmAction` before each of the three. The question names the product with its RevenueCat id (an App Store and a Google Play product can share one store id) and the entitlement, or the package and its offering, or the new and the old current offering, and says what customers notice.
- "Make current" also warns when the offering has no products, because apps would have nothing to sell, and says so when its packages are not loaded. It is off for an archived offering, which apps never receive. A similar note is in the "New offering" form.
- The icon buttons have names for screen readers.

## Regression test

No automated test for the wiring, as in bug 084. Checked in a browser with a fake backend: a click and Cancel send nothing, the answer sends one request with the right ids.
