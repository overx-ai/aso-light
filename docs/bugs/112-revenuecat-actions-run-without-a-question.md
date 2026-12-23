---
id: 112
title: "Three RevenueCat actions run without a question"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 084 review
repo: aso-light
files: frontend/src/pages/RevenueCatEntitlementsPage.tsx
release:
---

# BUG 112 - Three RevenueCat actions run without a question

> **TL;DR** — Detaching a product from an entitlement can take access away from people who paid for it, and it runs on one click. So do detaching a product from a package and "Make current" on an offering. Click there with care.

## Symptom

From reading the code, not reproduced. On the RevenueCat page, each of these sends the change at once:

- detach a product from an entitlement (line 209)
- detach a product from a package (line 368)
- "Make current" on an offering, which changes the default paywall offering (line 507)

## Root cause

Bug 054 covered archive and delete on this page, not these three.

## Fix

Use `confirmAction`. Name the product and the entitlement or package, or the offering that is current now and the new one:

- entitlement: people who bought this product can lose access
- package: the product is no longer offered there
- offering: apps show the new offering by default

## Regression test

No automated test for the wiring, as in bug 084. Check the three questions in a browser with a fake backend: nothing is sent before the answer.
