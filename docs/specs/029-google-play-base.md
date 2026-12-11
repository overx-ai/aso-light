---
id: 029
title: "Google Play base: credentials, apps, client"
status: approved
priority: p1
created: 2026-12-11
updated: 2026-12-11
repo: aso-light
source: owner request 2026-12-11
release:
story:
depends_on: []
conflicts_with: []
tasks: []
---

# 029 - Google Play base: credentials, apps, client

> **TL;DR** — Will let a user connect a Google service account and see Android apps beside iOS ones. Play apps reuse the `apps` table, and every Apple route keeps refusing them. Pricing (030) and store listing (031) build on this.

## Requirements

- Upload, list, test and delete Google service-account JSON keys. The private key is Fernet-encrypted at rest.
- Discover the account's apps and upsert them; a second sync never duplicates.
- Play apps show in the sidebar and on the dashboard, separate from Apple apps.
- MCP: `play_apps_list`, `play_apps_sync`.
- Out of scope: pricing, listing, reviews, keywords.

## Architecture

- **Model**: `App.play_credential_id` (nullable FK); `credential_id` and `asc_app_id` become nullable; a check constraint requires exactly one credential. Play rows use `platform="android"` and keep the package name in `bundle_id`. `_get_verified_app` matches on `credential_id`, so Apple routes and tools refuse Play apps unchanged.
- **`play_changes`**: append-only log (user, app, kind `price`/`listing`/`images`, target, before, after, result). The row is committed before the Google call so the old values survive a failure. Written by 030 and 031.
- **`app/services/play/`**: `client.py` (`PlayClient`; `from_credential()` is the only decrypt point; RS256 assertion via PyJWT, no new dependency; throttle and 429 backoff as in `services/revenuecat/client.py`), `errors.py` (same rules as `services/asc/errors.py`), `apps.py` (discovery, upsert).
- **Discovery**: Reporting API `GET https://playdeveloperreporting.googleapis.com/v1beta1/apps:search` returns `packageName` and `displayName`; needs scope `playdeveloperreporting` besides `androidpublisher`.
- **REST**: `/api/v1/play/credentials`, `/api/v1/play/apps`. `GET /apps` and `apps_list` stay Apple-only.

## Edge Cases & Risks

| Case | Handling |
|------|----------|
| Uploaded JSON names its own `token_uri` | ignored; the token URL is a constant, otherwise the upload is an SSRF vector |
| Google answers 401/403 | 502 with a fixed "check the key" detail; never our 401, which logs the user out |
| `apps:search` refused for a service account | unverified until a real key is tried; the fallback is adding an app by package name |
| SQLite rebuilds `apps` in the migration | verified on a copy of the dev DB: row counts of `apps` and its children unchanged |
| Downgrade while Play apps exist | Play rows and their children are deleted first, or `NOT NULL` cannot be restored |
| Deleting a key cascades to its apps | `confirm_app_count` guard, as for Apple credentials |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|----|-------------|-------|------------|--------|-------|
| T1 | Models and migration | dev | - | pending | backend/app/models/play.py, backend/app/models/app.py, backend/app/models/__init__.py, backend/alembic/versions/ |
| T2 | Play client, errors, app sync | dev | T1 | pending | backend/app/services/play/ |
| T3 | REST routes and schemas | dev | T2 | pending | backend/app/api/v1/play/, backend/app/api/v1/__init__.py, backend/app/schemas/play.py |
| T4 | MCP tools, context, error mapping | dev | T2 | pending | backend/app/mcp/context.py, backend/app/mcp/server.py, backend/app/mcp/consent.py, backend/app/mcp/tools/play_apps.py |
| T5 | Frontend credentials, nav, dashboard | dev | T3 | pending | frontend/src/lib/play-hooks.ts, frontend/src/types/index.ts, frontend/src/pages/CredentialsPage.tsx, frontend/src/pages/DashboardPage.tsx, frontend/src/components/Layout.tsx |
| T6 | Tests | test-writer | T4 | pending | backend/tests/test_play_base.py |

## Acceptance Criteria

- [ ] A second user gets 403/404 on someone else's Play credential and app
- [ ] An Apple route refuses a Play app
- [ ] The uploaded `token_uri` is never contacted
- [ ] A Google 401 reaches the client as 502
- [ ] Syncing twice leaves one row per package
- [ ] Migration up and down passes on a copy of the dev DB with existing apps intact
- [ ] All tests passing, code review clean
