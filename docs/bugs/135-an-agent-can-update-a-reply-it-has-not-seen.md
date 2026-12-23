---
id: 135
title: "An agent can update a reply it has not seen"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 130 review
repo: aso-light
files: backend/app/mcp/tools/reviews.py, backend/tests/test_review_app_map.py
release:
---

# BUG 135 - An agent can update a reply it has not seen

> **TL;DR** — If a reply was edited in App Store Connect, an AI agent with an older copy can replace it through "update" without noticing. The page shows the current reply first, so only agents are affected.

## Symptom

From reading the code, not reproduced. An agent lists the reviews. Someone edits a reply in App Store Connect. The agent calls `reviews_update_response` with the id it knows. Expected: it learns that the text has changed. Actual: the new text is replaced, and the answer does not say what it was.

## Root cause

The tool knows only the id of the reply and sends the new text at once.

## Fix

Read the review first and return the replaced text in the answer, so that it can be put back. Or take the text the agent expects as a parameter and refuse if Apple has another one.

## Regression test

With a fake Apple server: after an edit elsewhere, the update refuses, or its answer carries the replaced text.
