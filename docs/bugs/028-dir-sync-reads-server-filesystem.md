---
id: 028
title: "Directory sync tools read the server's filesystem for any tenant"
status: open
priority: p1
created: 2026-11-28
updated: 2026-11-28
source: audit
repo: aso-light
files: backend/app/services/asc/asset_sync.py, backend/app/core/config.py
release:
---

# BUG 028 - Directory sync tools read the server's filesystem for any tenant

> **TL;DR** — The screenshot and preview sync tools read `SCREENSHOT_SYNC_ROOTS` (default `~/JACK`) for every user, and registration is open, so any registered user can list folder names under the root and upload any App Store-sized image or video found there to their own ASC app, leaking the host's other projects' assets.

## Symptom
A freshly registered user runs `screenshots_sync` with a directory under the root: error rows list folder names, and matching files from other projects are uploaded.

## Root cause
asset_sync.py:702 resolves directories against a server-wide root from config.py:39 with no per-user scoping.

## Fix
To do. Suggested: scope roots per user, or gate the directory-sync tools behind an owner/admin flag, or close registration.

## Regression test
A non-owner user cannot sync from a server directory.
