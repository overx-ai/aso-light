---
id: 128
title: "RevenueCat questions and forms understate the effect"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 112 review
repo: aso-light
files: frontend/src/pages/RevenueCatEntitlementsPage.tsx
release:
---

# BUG 128 - RevenueCat questions and forms understate the effect

> **TL;DR** — Before archiving an offering, archiving an entitlement or deleting a package, the question leaves out what customers notice. Attaching a product to an entitlement also gives access to everyone who bought that product before, and the form does not say so.

## Symptom

From reading the code and RevenueCat's documentation, not reproduced:

- "Archive offering" does not say that apps stop receiving it, nor that it is the current one.
- "Archive entitlement" does not mention customer access.
- "Delete package" does not name the offering, and keys such as `$rc_monthly` repeat in each offering.
- "Attach products" to an entitlement does not say that past buyers get access too.

## Root cause

The questions were written when only the missing question was the bug (bug 054).

## Fix

Say the effect in each text. For "Archive entitlement", look up in RevenueCat's documentation first what happens to customers who have it. Give the remaining icon buttons on the page a name for screen readers, with the row they belong to.

## Regression test

Browser check with a fake backend, as in bug 112: each text names the item and the effect.
