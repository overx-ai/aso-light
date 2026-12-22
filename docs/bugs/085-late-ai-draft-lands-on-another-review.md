---
id: 085
title: "A late AI reply draft can land on another review"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: bug 054 review
repo: aso-light
files: frontend/src/pages/ReviewsPage.tsx, frontend/src/components/reviews/ReviewDrawer.tsx
release:
---

# BUG 085 - A late AI reply draft can land on another review

> **TL;DR** — If you ask for a reply draft, close the review and open another one before the draft arrives, the draft can fill the reply box of the second review. Until fixed: wait for the draft, and read the text before you post.

## Symptom

From reading the code, not reproduced. Reviews → open A → Suggest → close → open B before the answer. Expected: B is untouched. Actual: the draft for A replaces the text for B. A translation of A can appear under B in the same way, and a draft also replaces text typed while it ran.

## Root cause

`ReviewDrawer` stays mounted between reviews, so the `onSuccess` of a request started for A writes into the state now used for B.

## Fix

Give the drawer `key={selected}` in `ReviewsPage.tsx`, so that late answers are dropped with the old instance. Check that the closing animation still works. Apply a draft only if the text has not changed since the click, as `LocaleEditor` does since bug 051.

## Regression test

None beyond `tsc` if the key alone fixes it (no DOM test library). If the text check becomes a pure function, test that.
