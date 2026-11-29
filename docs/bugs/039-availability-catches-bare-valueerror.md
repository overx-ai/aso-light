---
id: 039
title: "Availability update catches a bare ValueError"
status: open
priority: p3
created: 2026-11-29
updated: 2026-11-29
files: backend/app/services/asc/availability.py, backend/app/api/v1/availability.py, backend/app/mcp/tools/availability.py
---

# BUG 039 - Availability update catches a bare ValueError

> **TL;DR** — `ASCAvailabilityService.set_app_availability` raises bare `ValueError` for local guards and
> both REST and MCP catch `ValueError` around it, so a `JSONDecodeError` from Apple would come back as a
> confident 4xx with a raw Python message. Fix: raise `ASCRequestInvalidError` and catch that.

## Symptom

A malformed Apple response body during an availability update would surface as a 400 whose detail is the
`json.JSONDecodeError` text. Found by the bug 037 review; not reproduced live.

## Root cause

`app/services/asc/availability.py:136/145` raise `ValueError`; `app/api/v1/availability.py:148` and
`app/mcp/tools/availability.py:101` catch `ValueError` (CLAUDE.md forbids this).

## Fix

## Regression test
