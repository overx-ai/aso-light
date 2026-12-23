---
id: 130
title: "A reply can overwrite a public one unnoticed"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 113 review
repo: aso-light
files: backend/app/api/v1/reviews.py, backend/app/mcp/tools/reviews.py, backend/app/schemas/review.py, backend/app/services/asc/reviews.py, backend/app/services/asc/errors.py, backend/app/services/reviews/ownership.py, frontend/src/lib/hooks.ts, frontend/src/components/reviews/ReviewDrawer.tsx, backend/tests/test_review_app_map.py
release:
---

# BUG 130 - A reply can overwrite a public one unnoticed

> **TL;DR** — Posting a reply to a review that already had one replaced the public text, which an AI agent with an old list did not notice. Posting is refused now if there is a reply; replacing it takes an update. Nothing to do.

## Symptom

Reproduced with a fake Apple server, through REST and MCP. A review gets a reply in App Store Connect. An agent with an older list calls `reviews_respond`. Expected: a refusal with the current reply. Actual: the public reply is replaced. `reviews_draft_reply` reads the review but does not say that it has a reply.

## Root cause

Apple uses the same request to create and to overwrite. Neither `create_reply` nor `reviews_respond` looks at the review first.

## Fix

- REST and MCP read the review from Apple right before they post. If it has a reply, pending ones included, nothing is sent: 409, or a `ToolError` with the text and the id of the reply and the tool that replaces it. The id is stored, so that the update works at once.
- The draft returns `existing_reply`.
- On the page, a failed post loads the review again. The typed text stays, the button becomes "Update reply", and the current reply is shown below the field.

**Limits.** A reply written between the check and the post is still replaced; Apple's request has no condition for that. The check relies on Apple naming the reply with `include=response`, which is not tried yet ([bug 114](114-review-calls-use-a-doubled-version-in-the-address.md)).

## Regression test

`backend/tests/test_review_app_map.py`, through REST and MCP: a review answered elsewhere is refused and nothing is sent, and the update with the named id works; the draft names the reply. The page was checked in a browser with a fake backend.
