---
id: 155
title: "An approved test that never started blocks asset changes as if it were running"
status: open
priority: p3
created: 2026-12-23
updated: 2026-12-23
source: bug 086 review
repo: aso-light
files: backend/app/mcp/tools/creative.py, backend/tests/test_creative_running_test.py
release:
---

# BUG 155 - An approved test that never started blocks asset changes as if it were running

> **TL;DR** — An AI agent that changes the screenshots of your App Store version is told that a product page test is running, although it was only approved. Until fixed: the agent can confirm with `confirm_running_test=true`.

## Symptom

From reading the code, not reproduced. With an experiment in `APPROVED` without a start date, or in `ACCEPTED`, apply creative assets to the App Store version. Expected: it is applied. Actual: "A product page test is running".

## Root cause

`RUNNING_EXPERIMENT_STATES` in `mcp/tools/creative.py` looks only at the state. Apple keeps a running test in `APPROVED`; only the start date tells it from one that waits for its start ([bug 086](086-experiments-page-cannot-start-a-test.md)).

## Fix

Count a test as running if it is `APPROVED` and has a `startDate`.

## Regression test

`backend/tests/test_creative_running_test.py`: approved without a start date does not block, with one it does.
