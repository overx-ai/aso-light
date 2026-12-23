---
id: 142
title: "Terms Apple always refuses can stop the daily rank refresh every time"
status: open
priority: p3
created: 2026-12-23
updated: 2026-12-23
source: review
repo: aso-light
files: backend/app/services/keywords/tracker.py, backend/tests/test_rank_tracking.py
release:
---

# BUG 142 - Terms Apple always refuses can stop the daily rank refresh every time

> **TL;DR** — If Apple refused the same five keywords of an app every day, the daily job would never reach its other keywords. No such keyword is known. Refreshing on the Keywords page is not affected while the server keeps running.

## Symptom

Five terms that always fail and one good term. Run the daily job on two days. Expected: the good term gets a rank on the second day at the latest. Actual: both runs record nothing. Shown by a probe in the review of spec 027.

## Root cause

A refused search queues as if it had been checked, but `_refused_at` lives in memory and every run of `app.jobs.daily_sync` is a new process. The refused terms have no row, come first again and end the run after five failures.

## Fix

Store the time of the refusal in the database.

## Regression test

`backend/tests/test_rank_tracking.py`: with an empty `_refused_at`, the second refresh starts with the term that was not asked.
