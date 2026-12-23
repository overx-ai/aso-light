---
id: 089
title: "A swap retry hides a missing or unreadable RevenueCat key"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 062 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/api/v1/revenuecat.py, backend/app/mcp/tools/revenuecat.py, backend/app/services/revenuecat/client.py, backend/app/services/revenuecat/errors.py, backend/tests/test_swap_waits_for_approval.py
release:
---

# BUG 089 - A swap retry hides a missing or unreadable RevenueCat key

> **TL;DR** — If RevenueCat was disconnected between a swap and its retry, the retry reported "done" although no package moved. It now stays unfinished and says to connect RevenueCat again. A stored key that cannot be read gets its own message instead of a server error. Nothing to do.

## Symptom

Reproduced in tests. Swap with RevenueCat, disconnect it, retry after the approval. Expected: `partial`, with "RevenueCat is not connected". Actual: `done`, and the clone window no longer offers the operation. With a changed Fernet key: a 500 with "Unexpected error" (before [bug 058](058-clone-operation-stays-running-after-a-failure.md) also a row left at `running`).

## Root cause

`finalize_swap` treats "no credential" like "no swap requested". `RevenueCatClient.from_credential` decrypts outside the `except RevenueCatAPIError`.

## Fix

- `finalize_swap` records the step `swap` as failed when the swap was asked for, no key is there, and there was one: a key is still linked to the app, or an earlier run for the same old product has a RevenueCat step. A run that starts with a linked key records the step `swap` as pending at once, so one that breaks off early counts too. The operation stays `partial`, so it can be retried once RevenueCat is connected again.
- An app that never had RevenueCat finishes its clone as before. The clone window always asks for the swap, so the request alone says nothing.
- The checklist of an AI agent's repeated swap then says to repair RevenueCat, not to ship the new product id (PATH 3).
- `RevenueCatClient.from_credential` raises `RevenueCatKeyUnreadableError` for a key that cannot be decrypted, or that cannot be sent (spaces around it, a character outside ASCII; the HTTP library's error would put the key into the log). The connection test reports it as a failed test. Every RevenueCat route and tool answers with its text, and the clone preview shows the product without the RevenueCat counts.

## Regression test

`backend/tests/test_swap_waits_for_approval.py`: a retry without the key and one with an unreadable key stay `partial` with the reason, also when repeated; a repeated swap does not say to ship; a first run that broke off and another new product id do not hide the loss; a key that cannot be sent is unreadable; the connection test reports it; an app without RevenueCat ends `done`.
