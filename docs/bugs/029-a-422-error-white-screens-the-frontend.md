---
id: 029
title: "A 422 error white-screens the frontend"
status: open
priority: p1
created: 2026-11-28
updated: 2026-11-28
source: audit
repo: aso-light
files: frontend/src/pages/LoginPage.tsx, frontend/src/lib/hooks.ts, frontend/src/App.tsx
release:
---

# BUG 029 - A 422 error white-screens the frontend

> **TL;DR** — About 11 call sites pass `response.data.detail` straight into `notifications.show`; a FastAPI 422 sends `detail` as an array of objects, React throws "Objects are not valid as a React child", and with no ErrorBoundary the whole app goes white.

## Symptom
Log in with `a@b` (passes the form regex, fails backend EmailStr): the page turns white.

## Root cause
LoginPage.tsx:43, hooks.ts:1653 `ascErrorMessage` and siblings assume a string detail; no root ErrorBoundary in App.tsx/main.tsx.

## Fix
To do. Suggested: one shared `apiErrorMessage(err, fallback)` handling string or array (as `ascErr` in FixMissingLocalesModal.tsx:511 already does), used everywhere, plus a root ErrorBoundary.

## Regression test
apiErrorMessage returns readable text for a 422 array detail; login with `a@b` shows an error toast.
