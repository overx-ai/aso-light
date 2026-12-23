---
id: 113
title: "Update reply uses a request Apple does not document"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 085 review
repo: aso-light
files: backend/app/services/asc/reviews.py, backend/app/api/v1/reviews.py, backend/app/mcp/tools/reviews.py, backend/app/services/reviews/ownership.py, backend/tests/test_reviews.py
release:
---

# BUG 113 - Update reply uses a request Apple does not document

> **TL;DR** — "Update reply" on a review probably fails with an error. If it does, change the reply in App Store Connect. Nothing wrong is published.

## Symptom

From reading the code and Apple's documentation, not tried against Apple. Open a review with a reply, change the text, press "Update reply". Expected: the reply changes. Probably actual: "Update failed". The MCP tool `reviews_update_response` uses the same request.

## Root cause

`update_response` sends `PATCH /v1/customerReviewResponses/{id}`. Apple documents only `POST /v1/customerReviewResponses`, titled "Create or update a response to a customer review", and GET and DELETE ([reference](https://developer.apple.com/documentation/appstoreconnectapi/customer-review-responses), read 2026-12-23).

## Fix

Do this together with [bug 114](114-review-calls-use-a-doubled-version-in-the-address.md), which is in the same file.

- Send the update as a POST with the review id, through `create_response`, and drop `update_response`.
- The answer can carry another response id. Record it for the review and forget the old one, or the next update or delete is refused with 404.

## Regression test

With a fake client: an update sends one POST with the review id and the new text, and a delete right after it works with the id from the answer.
