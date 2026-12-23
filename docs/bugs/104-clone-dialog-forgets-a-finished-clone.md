---
id: 104
title: "The clone dialog forgets a finished clone and offers to clone again"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 081 review
repo: aso-light
files: frontend/src/components/pricing/CloneVersionBumpModal.tsx, frontend/src/lib/hooks.ts, frontend/src/lib/cloneOperation.ts, frontend/src/lib/cloneOperation.test.ts
release:
---

# BUG 104 - The clone dialog forgets a finished clone and offers to clone again

> **TL;DR** — After a clone the dialog could lose the result and offer to clone again. The result now stays, the dialog cannot be closed while a clone runs, and an id that was already cloned to is refused. Nothing to do.

## Symptom

The first point is reproduced in a browser with a fake backend, the second is from reading the code:

- After a clone the subscriptions are loaded again, the page renders, and the dialog resets itself: results, Retry, typed name and chosen options are gone.
- A new suggestion from the preview replaces a product id the user typed.

## Root cause

`target` is a new object on each render of `PricingPage`, and an effect in the dialog resets everything when it changes. A second effect copies the suggested product id whenever the preview data changes.

## Fix

- The content of the dialog is mounted only while it is open, and no effect resets it. The id shown is the opened operation's, else the typed one, else the suggestion.
- While a clone or a retry runs, the dialog cannot be closed: its result would be lost, and the form would invite a second clone.
- The suggestion is always the next version, also when that was cloned already. The dialog now says so and does not run the same clone again. If an earlier clone has not reported back, it warns but still runs, because that is how an interrupted clone is finished.
- The list of operations is loaded again after a failed clone or retry too, since it may be running although its answer was lost. The dialog then warns, also when the list itself cannot be loaded.
- An opened operation shows its own copy options, so a retry that takes the old product off sale says so.
- Changing a second copy option crashed the page. That works now.

**Limit.** A request that never returns keeps the dialog open; reloading the page gets out.

## Regression test

`frontend/src/lib/cloneOperation.test.ts`: a finished clone or one without a result is found by its new id, others are not. Checked in a browser with a fake backend: the result stays after the refetch, Escape does nothing during a clone, and the same id cannot be cloned twice.
