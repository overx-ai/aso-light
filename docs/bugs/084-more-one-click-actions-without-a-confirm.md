---
id: 084
title: "Taking the app off sale and three other actions still run without a confirm"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: bug 054 review
repo: aso-light
files: frontend/src/pages/AvailabilityPage.tsx, frontend/src/pages/KeywordsPage.tsx, frontend/src/pages/PaidSearchPage.tsx
release:
---

# BUG 084 - Taking the app off sale and three other actions still run without a confirm

> **TL;DR** — Bug 054 added a shared confirm but did not cover every page. "Disable all" and then "Save" on Availability takes the app off sale everywhere with no question. Removing a keyword or a competitor deletes its history, and "Block" on a search term changes a live ad campaign.

## Symptom

- **Availability:** Save sends the change at once, however many countries it turns off.
- **Keywords:** Remove deletes the tracked keyword and its rank history. Removing a competitor deletes what was tracked for it.
- **Paid search:** "Block" on a search term adds a negative keyword at once.

## Root cause

These pages were outside the file list of bug 054.

## Fix

Use `confirmAction` from `lib/confirm.tsx`:

- Availability: ask only when countries are turned off. Give the count and up to five names, and say so plainly when none is left on sale. Turning countries on does not ask.
- Keywords and competitors: name the item and say that its history here is deleted.
- Block: name the term, and the campaign or ad group.

The confirm for "Apply to all territories" stays with spec 022.

## Regression test

A pure function builds the availability text: none turned off gives no question, some gives the count and names, all gives the off-sale warning.
