---
id: 086
title: "The Experiments page has no Start button and offers Stop too early"
status: fixed
priority: p2
created: 2026-12-22
updated: 2026-12-23
source: bug 054 review
repo: aso-light
files: frontend/src/pages/Experiments.tsx, frontend/src/lib/experiment-hooks.ts, frontend/src/lib/experimentLifecycle.ts, backend/app/api/v1/experiment.py, backend/app/schemas/experiment.py, backend/tests/test_experiment.py
release:
---

# BUG 086 - The Experiments page has no Start button and offers Stop too early

> **TL;DR** — An approved experiment showed only Stop, although it must be started first, and stopping one that never ran could end it for good. The page now offers the one step that fits: Submit, Start or Stop, each with a question before and a message after. Nothing to do.

## Symptom

From reading the code, not reproduced. Open Experiments with an `APPROVED` experiment that has no `start_date`. Expected: Start. Actual: Stop, and no other action. Submitting and stopping also show no success message.

## Root cause

The page treats `APPROVED` as running (`isRunning`). The REST `PATCH {state}` route knows `WAITING_FOR_REVIEW` and `STOPPED` but has no start, although `ASCExperimentService` has one.

## Fix

- `PATCH /experiments/{id}` accepts the state `STARTED` and calls `start_experiment`. The name is ours: Apple keeps a running test in `APPROVED`.
- `lifecycleStep` in `lib/experimentLifecycle.ts` picks the step: a draft is submitted, an approved test without a start date is started, one with a start date is stopped. Other states offer nothing.
- The question before a start says which share of visitors sees a treatment. Submit, start and stop show a message, and the button stays busy until the list is reloaded.

Not tried against Apple.

## Regression test

- `backend/tests/test_experiment.py`: a start through REST sends `started: true`.
- `frontend/src/lib/experimentLifecycle.test.ts`: the step for each state and start date, and the messages.
