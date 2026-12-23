---
id: 084
title: "Taking the app off sale and three other actions still run without a confirm"
status: fixed
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: bug 054 review
repo: aso-light
files: frontend/src/pages/AvailabilityPage.tsx, frontend/src/lib/availabilityQuestion.ts, frontend/src/pages/KeywordsPage.tsx, frontend/src/pages/PaidSearchPage.tsx, frontend/src/components/pricing/PresetManager.tsx
release:
---

# BUG 084 - Taking the app off sale and three other actions still run without a confirm

> **TL;DR** — Turning countries off, removing a keyword, a competitor, a negative keyword or a price preset, and "Block" on a search term now ask first. "Disable all" and "Save" does not take the app off sale, as this doc first said: the server refuses it. That check has a gap, see [bug 110](110-off-sale-check-can-be-bypassed.md).

## Symptom

- **Availability:** Save sends the change at once, however many countries it turns off.
- **Keywords:** Remove deletes the tracked keyword and its rank history. Removing a competitor deletes what was tracked for it.
- **Paid search:** "Block" on a search term adds a negative keyword at once.

## Root cause

These pages were outside the file list of bug 054.

## Fix

All of these use `confirmAction` from `lib/confirm.tsx`:

- Availability: a save that turns countries off asks, with the count, up to five names, and in how many countries the app stays. Countries that are only now turned on do not count, because Apple may not list them. Turning countries on does not ask.
- No country left: the server refuses such a save ("Refusing to make app globally unavailable"). The page now says so before you save, links to App Store Connect, and keeps "Save changes" off.
- Keyword: names it and says that its rank history here is deleted. Competitor: names it. Nothing else is stored for a competitor, so nothing is lost.
- "Block": names the term and the campaign. The campaign was chosen without telling the user: the first enabled one, which can be the wrong one ([bug 111](111-block-can-hit-the-wrong-campaign.md)).
- Also: removing a negative keyword, because ads can run for the term again, and deleting a price preset.

The confirm for "Apply to all territories" stays with spec 022. Three RevenueCat actions still run without a question: [bug 112](112-revenuecat-actions-run-without-a-question.md).

## Regression test

`availabilityQuestion.test.ts`: none turned off asks nothing, some gives the count, up to five names and what stays. The other questions have no automated test.
