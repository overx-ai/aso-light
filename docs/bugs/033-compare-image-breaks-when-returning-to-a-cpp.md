---
id: 033
title: "Compare image breaks when returning to a CPP"
status: open
priority: p2
created: 2026-11-28
updated: 2026-11-28
source: audit
repo: aso-light
files: frontend/src/lib/cpp-hooks.ts
release:
---

# BUG 033 - Compare image breaks when returning to a CPP

> **TL;DR** — `useCompareImage` caches an object URL for 5 minutes but revokes it on cleanup, so going back to a CPP serves a revoked URL that is still "fresh" and the image is broken.

## Symptom
Open CPP A, switch to B, switch back to A: the compare image is broken.

## Root cause
cpp-hooks.ts:230-250 revokes the cached URL in the effect cleanup.

## Fix
To do. Suggested: cache the Blob, create and revoke the URL in a component-level effect.

## Regression test
Remounting with cached data shows a valid URL.
