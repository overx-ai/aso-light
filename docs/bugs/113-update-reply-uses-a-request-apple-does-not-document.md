---
id: 113
title: "Update reply uses a request Apple does not document"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 085 review
repo: aso-light
files: backend/app/services/asc/reviews.py, backend/app/api/v1/reviews.py, backend/app/mcp/tools/reviews.py, backend/app/mcp/consent.py, backend/app/services/reviews/ownership.py, backend/tests/test_reviews.py, backend/tests/test_review_app_map.py
release:
---

# BUG 113 - Update reply uses a request Apple does not document

> **TL;DR** — "Update reply" on a review used a request that Apple does not document. It now uses the documented one. Not tried against Apple: edit one reply and check it in App Store Connect.

## Symptom

From reading the code and Apple's documentation, not tried against Apple. Open a review with a reply, change the text, press "Update reply". Expected: the reply changes. Probably actual: "Update failed". The MCP tool `reviews_update_response` uses the same request.

## Root cause

`update_response` sends `PATCH /v1/customerReviewResponses/{id}`. Apple documents only `POST /v1/customerReviewResponses`, titled "Create or update a response to a customer review", and GET and DELETE ([reference](https://developer.apple.com/documentation/appstoreconnectapi/customer-review-responses), read 2026-12-23).

## Fix

- An update is sent as the documented POST with the review id, through `create_response`; `update_response` is gone.
- A review has one reply. Recording a new one forgets the earlier id, for an update and for a reply that overwrites another. The MCP tool says that the id can change.
- The MCP texts for "respond" say that an existing reply is replaced.

## Regression test

`backend/tests/test_review_app_map.py`, through REST and MCP: an update sends one POST with the review id and the new text, a delete with the id from the answer works, and the old id is refused.
