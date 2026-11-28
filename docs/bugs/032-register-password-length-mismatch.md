---
id: 032
title: "Register accepts 6-character passwords the backend rejects"
status: open
priority: p2
created: 2026-11-28
updated: 2026-11-28
source: audit
repo: aso-light
files: frontend/src/pages/RegisterPage.tsx, backend/app/schemas/auth.py
release:
---

# BUG 032 - Register accepts 6-character passwords the backend rejects

> **TL;DR** — The register form allows 6+ characters while the backend requires 8–72 (and bcrypt counts bytes, so a long Cyrillic password gives a 500); users see only "Could not create account".

## Symptom
Register with a 7-character password: generic error with no reason.

## Root cause
RegisterPage.tsx:39 validates 6+; schemas/auth.py:15/22 count characters, not bytes, and LoginRequest has no cap.

## Fix
To do. Suggested: validate 8–72 on the frontend and `len(password.encode()) <= 72` on both schemas; show the backend detail.

## Regression test
A 7-character password is rejected in the form; a 40-character Cyrillic password returns 400, not 500.
