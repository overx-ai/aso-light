---
id: 130
title: "A reply can overwrite a public one unnoticed"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 113 review
repo: aso-light
files: backend/app/api/v1/reviews.py, backend/app/mcp/tools/reviews.py, backend/app/schemas/review.py, backend/tests/test_review_app_map.py
release:
---

# BUG 130 - A reply can overwrite a public one unnoticed

> **TL;DR** — Posting a reply to a review that already has one replaces the public text. On the page this is unlikely, but an AI agent working from an old list does not notice. Tell agents to read a review before they answer it.

## Symptom

From reading the code and Apple's documentation, not reproduced. A review gets a reply in App Store Connect. An agent with an older list calls `reviews_respond`. Expected: a refusal with the current reply. Actual: the public reply is replaced. `reviews_draft_reply` reads the review but does not say that it has a reply.

## Root cause

Apple uses the same request to create and to overwrite. Neither `create_reply` nor `reviews_respond` looks at the review first.

## Fix

- Read the review before posting. If it has a reply, refuse with 409 or a `ToolError` that carries the text and the id of that reply and names the update.
- Let the draft say whether a reply exists.

## Regression test

Through REST and MCP: posting to a review with a reply, pending ones included, is refused and nothing is sent; without one it is posted; an update still works.
