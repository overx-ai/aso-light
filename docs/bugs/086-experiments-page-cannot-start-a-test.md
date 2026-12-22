---
id: 086
title: "The Experiments page has no Start button and offers Stop too early"
status: open
priority: p2
created: 2026-12-22
updated: 2026-12-22
source: bug 054 review
repo: aso-light
files: frontend/src/pages/Experiments.tsx, frontend/src/lib/experiment-hooks.ts, backend/app/api/v1/experiment.py, backend/app/schemas/experiment.py, backend/tests/test_experiments.py
release:
---

# BUG 086 - The Experiments page has no Start button and offers Stop too early

> **TL;DR** — An approved experiment must be started before it runs, but the page only shows Stop. Stopping one that never started ends it for good. Until fixed: start it in App Store Connect or with the MCP tool `experiment_start`.

## Symptom

From reading the code, not reproduced. Open Experiments with an `APPROVED` experiment that has no `start_date`. Expected: Start. Actual: Stop, and no other action. Submitting and stopping also show no success message.

## Root cause

The page treats `APPROVED` as running (`isRunning`). The REST `PATCH {state}` route knows `WAITING_FOR_REVIEW` and `STOPPED` but has no start, although `ASCExperimentService` has one.

## Fix

- REST: accept a start the way stop is accepted, through the existing service method.
- Page: `APPROVED` without a start date shows Start, with a confirm that says real visitors will see the test; with one it shows Stop.
- Show a message after submit, start and stop.

## Regression test

Backend: a start through REST sends `started: true`. Frontend: a pure function maps state and start date to the action offered.
