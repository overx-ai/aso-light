---
id: 104
title: "The clone dialog forgets a finished clone and offers to clone again"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 081 review
repo: aso-light
files: frontend/src/components/pricing/CloneVersionBumpModal.tsx, frontend/src/pages/PricingPage.tsx, frontend/src/lib/cloneOperation.ts, frontend/src/lib/cloneOperation.test.ts
release:
---

# BUG 104 - The clone dialog forgets a finished clone and offers to clone again

> **TL;DR** — After a clone, the step results and the Retry button can disappear and the form looks ready to clone again. Do not press Clone a second time. Check App Store Connect for the new product first.

## Symptom

From reading the code, not reproduced:

- After a clone the subscriptions are loaded again, the page renders, and the dialog resets itself: results, Retry, typed name and chosen options are gone.
- A new suggestion from the preview replaces a product id the user typed.

## Root cause

`target` is a new object on each render of `PricingPage`, and an effect in the dialog resets everything when it changes. A second effect copies the suggested product id whenever the preview data changes.

## Fix

- Reset only when another product is opened: give the dialog a `key` with the product id, and remove the effect.
- Keep the typed product id apart from the suggestion, and show the suggestion only while nothing was typed, as bug 081 did.

## Regression test

On a pure function: the id shown is the typed one, else the suggestion. Check the reset in a browser with a fake backend: results stay after the refetch.
