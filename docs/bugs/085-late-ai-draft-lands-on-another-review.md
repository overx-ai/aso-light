---
id: 085
title: "A late AI reply draft can land on another review"
status: fixed
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: bug 054 review
repo: aso-light
files: frontend/src/components/reviews/ReviewDrawer.tsx, frontend/src/lib/hooks.ts
release:
---

# BUG 085 - A late AI reply draft can land on another review

> **TL;DR** — A reply draft or a translation that arrived late could land on the review you opened next. It is dropped now, and a draft no longer replaces text you typed while it ran.

## Symptom

Reproduced in a browser with a fake backend. Reviews → open A → Suggest → close → open B before the answer. Expected: B is untouched. Actual: the draft for A replaces the text for B. A translation of A can appear under B in the same way, and a draft also replaces text typed while it ran.

## Root cause

`ReviewDrawer` stays mounted between reviews, so the `onSuccess` of a request started for A writes into the state now used for B.

## Fix

- The content of the drawer is its own component with `key={review.id}`. A late answer for another review, or after the drawer was closed, is dropped with it. The key is not on the drawer, because that would lose the opening animation.
- A draft is used only if the text has not changed since the click. Otherwise a notice says that it was not used.
- The form holds only what the user typed or chose, over the stored reply. A refetch no longer replaces typed text, theme or tone (the review part of [bug 105](105-four-more-dialogs-lose-typed-text.md)).
- After posting, updating or deleting, the drawer shows the reply that the server returned. It does not ask Apple again, whose answer can be late.
- While a reply to a review is being sent, its buttons stay blocked, also after the drawer was closed and opened again. Without that, a second reply could be posted.

## Regression test

None in the suite: the project has no DOM test library. Checked in a browser with a fake backend, before and after: a draft and a translation of A arriving under B, typing while a draft runs, a normal draft, posting, deleting, a refetch while typing, and closing and opening a review while its reply is being sent.
