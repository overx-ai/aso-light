---
id: 029
title: "A 422 error white-screens the frontend"
status: fixed
priority: p1
created: 2026-11-28
updated: 2026-11-29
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
One shared `apiErrorMessage(err, fallback)` in `frontend/src/lib/api.ts` returns a string `detail` as is, joins the `msg` fields of a 422 array `detail` with `; `, and falls back otherwise (missing or object detail). It replaced every hand-rolled `response.data.detail` reader: `ascErrorMessage` and three inline sites in `hooks.ts`, `errorDetail` in `cpp-hooks.ts` and `experiment-hooks.ts`, `errorMessage` in `Compare.tsx`, `ascErr` in `FixMissingLocalesModal.tsx`, and `LoginPage.tsx`. A root `ErrorBoundary` (`frontend/src/components/ErrorBoundary.tsx`, Mantine fallback with a Reload button) wraps the app in `main.tsx`, so any other render crash no longer white-screens.

## Regression test
`frontend/src/lib/apiErrorMessage.test.ts`: a 422 array detail becomes joined readable text; a string detail passes through; a missing or object detail gives the fallback. Failed first with `apiErrorMessage is not a function`.
