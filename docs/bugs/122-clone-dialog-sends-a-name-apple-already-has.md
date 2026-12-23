---
id: 122
title: "The clone dialog sends a name that Apple already has"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 104 review
repo: aso-light
files: frontend/src/components/pricing/CloneVersionBumpModal.tsx
release:
---

# BUG 122 - The clone dialog sends a name that Apple already has

> **TL;DR** — The clone dialog fills in the name of the old product, but Apple wants a different name for each product, so a clone with the default name may fail. Until fixed, clear the "Display name" field or change it before you clone.

## Symptom

From reading the code, not reproduced. Open the clone dialog and press "Run clone" without changing anything. Expected: a new product. Probably actual: the step "create_subscription" or "create_iap" fails, because the name is taken.

## Root cause

The dialog starts with `target.name` and sends it. A comment in `services/asc/clone.py` says that Apple requires a unique reference name within the app, and the backend uses the new product id when no name is sent. The MCP tools send none.

## Fix

Start with an empty field and show the new product id as its placeholder. The text under the field already says what happens when it is empty.

## Regression test

In a browser with a fake backend: the default clone sends `new_name: null`, a typed name is sent as typed.
