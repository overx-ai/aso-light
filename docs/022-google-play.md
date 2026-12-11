---
status: current
created: 2026-12-11
updated: 2026-12-11
---

# 022 - Google Play

> **TL;DR** — How Android apps live next to iOS ones: Google service-account keys, app sync, and
> the rules that keep Play apps away from Apple code. Pricing (spec 030) and store listing
> (spec 031) are not built yet. App sync is untested against a real Google account.

## Connect an account

1. Google Cloud Console: create a service account, download its JSON key, and enable the
   **Google Play Android Developer API** and the **Google Play Developer Reporting API**.
2. Play Console, Users and permissions: invite the service account's email to the apps.
3. ASO Light, Credentials: **Add Google Play Key**. Then Dashboard: **Sync Google Play**.

## How Play apps are stored

- They are rows in `apps` with `play_credential_id` set and `credential_id` / `asc_app_id` NULL.
  `ck_apps_one_store` allows exactly one of the two credentials. `platform` is `android` and
  `bundle_id` is the package name.
- `_get_verified_app` matches on `credential_id`, so every Apple route and MCP tool refuses a
  Play app. Play routes use `_get_verified_play_app`.
- An app visible to several of a user's keys belongs to the newest key.
- `play_changes` logs each write to Google: values before, values after, result. Commit the row
  **before** calling Google, which keeps no copy of what a write replaced. Nothing writes it
  until specs 030 and 031.

## Client (`backend/app/services/play/`)

- `PlayClient.from_credential()` is the only place a Google key is decrypted. Auth is a PyJWT
  RS256 assertion exchanged for an access token.
- The token URL is a constant. The `token_uri` inside an uploaded key is ignored: honouring it
  would let an upload point the server at any host.
- 429 is retried for every call, 5xx only for reads. There is no minimum request interval;
  Google allows 3000 calls a minute.
- Errors: `play_http_exception` (REST) and `AscErrorMiddleware` (MCP). A Google 401 or 403
  becomes a 502, never our 401, which would log the user out. A 403 keeps Google's text,
  because it names the API to enable or the missing permission.

## API

| REST | MCP | Purpose |
|------|-----|---------|
| `/api/v1/play/credentials` | - | Add, list, test, delete keys (delete needs `confirm_app_count` when the key has apps) |
| `GET /api/v1/play/apps` | `play_apps_list` | List Play apps |
| `POST /api/v1/play/apps/sync` | `play_apps_sync` | Pull apps from Google; `errors` names each refused key |

`GET /apps` and `apps_list` stay Apple-only.
