---
id: 089
title: "A swap retry hides a missing or unreadable RevenueCat key"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 062 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/tests/test_swap_waits_for_approval.py
release:
---

# BUG 089 - A swap retry hides a missing or unreadable RevenueCat key

> **TL;DR** — If RevenueCat was disconnected between a swap and its retry, the retry reports "done" although no package moved. If the stored key cannot be decrypted, the request is a server error and the operation stays "running".

## Symptom

From reading the code, not reproduced. Swap with RevenueCat, disconnect it, retry after the approval. Expected: `partial`, with "RevenueCat is not connected". Actual: `done`, and the clone window no longer offers the operation. With a changed Fernet key: a 500 and a row left at `running`.

## Root cause

`finalize_swap` treats "no credential" like "no swap requested". `RevenueCatClient.from_credential` decrypts outside the `except RevenueCatAPIError`.

## Fix

When the swap was requested and there is no usable credential, record the step `swap` as failed with a fixed detail and leave the operation `partial`. An app that never had RevenueCat connected keeps today's behaviour on its first clone.

## Regression test

In `test_swap_waits_for_approval.py`: a retry without the credential, and one with an unreadable key, both end `partial` with the reason.
