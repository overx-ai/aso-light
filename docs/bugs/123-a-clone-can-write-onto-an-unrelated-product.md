---
id: 123
title: "A clone can write onto an unrelated product"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 104 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/app/api/v1/clone.py, backend/app/mcp/tools/swap.py, backend/tests/test_clone_existing_target.py
release:
---

# BUG 123 - A clone can write onto an unrelated product

> **TL;DR** — If the new product id you typed already belonged to another product that Apple had not approved yet, the clone overwrote its texts, prices and screenshot. Such an id is refused now and nothing is changed. Nothing to do.

## Symptom

Reproduced with a fake Apple server, through REST and MCP, for both kinds. A subscription `app.pro.max` is in preparation. Clone `app.pro` and enter `app.pro.max` by mistake. Expected: a refusal. Actual: the step says "already exists", and the copy steps write onto it. The same happens for in-app purchases and through MCP.

## Root cause

To resume an interrupted clone, the cloners look for the new id at Apple and continue on it. Only products past review are refused (`_refuse_past_review`). Whether an earlier clone made the product is not checked.

## Fix

- The clone continues on an existing product only if an earlier operation of the same source and new id made it: the operation stored its Apple id, and its steps show the create or are empty because the run died. Otherwise it is refused, however often it is tried. The id alone does not count, because older runs also stored the id of a product they had only found.
- The id is stored as soon as Apple has made the product, so a clone that dies later can still be continued.
- If Apple's answer to the create is lost (no answer or a 5xx), the cloner looks at the list once more: if the product is there now, the clone goes on. After a refusal (4xx) it does not look: such a product was made by someone else.

**Limits.** An unfinished clone from before this fix, from a deleted key, or from a database that was lost, may have no record of the create: it is refused, and needs another id. The clone no longer fills a product that you made by hand in App Store Connect.

## Regression test

`backend/tests/test_clone_existing_target.py`, for both kinds: a foreign product is refused twice in a row through REST and MCP, and nothing is written. A clone that finished, or died after the create, is continued; a lost answer does not fail it. A create that Apple refused does not claim a product made meanwhile or by hand later, and an old operation that only found the product is no proof.
