---
status: current
created: 2026-12-11
updated: 2026-12-12
---

# 022 - Google Play

> **TL;DR** — How Android apps live next to iOS ones: Google service-account keys, app sync, and
> the rules that keep Play apps away from Apple code, and the store listing editor (spec 031).
> Pricing (spec 030) is not built yet. Nothing here is tested against a real Google account yet.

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
  **before** the first Google write, which keeps no copy of what it replaced. Listing and image
  publishes write it (kinds `listing`, `images`); its `result` ends as `{"committed": ...}` or
  `{"error": ...}`.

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

| `GET /api/v1/play/apps/{id}/listing` | `play_listing_get` | Listing text for every language |
| `PUT /api/v1/play/apps/{id}/listing` | `play_listing_update` | Publish several languages in one commit; each carries the `before` it was edited from |
| `POST /api/v1/play/apps/{id}/listing/translate` | `play_listing_translate` | AI suggestion for one field; same 500-call cap as Apple |
| `GET /api/v1/play/apps/{id}/images` | `play_images_list` | Image sets for one language |
| `PUT /api/v1/play/apps/{id}/images/{language}/{type}` | `play_images_replace` | Replace one image set |

`GET /apps` and `apps_list` stay Apple-only.

## Store listing (`services/play/listing.py`)

- Google changes a listing through an **edit**: insert, change, commit. `edit_session` commits on
  success and deletes the edit on any failure, so a failed publish changes nothing. Reads open an
  edit and delete it.
- One open edit per service account; a new one invalidates the old. A per-credential in-process
  lock wraps every edit, reads included. With several workers it needs a DB lock.
- Commit always sends `changesInReviewBehavior=ERROR_IF_IN_REVIEW`; Google's default cancels a
  review in progress. That error returns **423**. "Hold" sends `changesNotSentForReview=true`,
  leaving the change for the user to send from Play Console. Without hold, other pending Play
  Console changes may be submitted too.
- A save whose `before` differs from the live text returns **409**; `before: null` means a new
  language and is a 409 if it already exists.
- Limits: title 30, short description 80, full description 4000; video must be an http(s) URL.
  The three Play field kinds live in `PLAY_FIELD_LIMITS`, not `FIELD_CHAR_LIMITS`, so the Apple
  metadata routes reject them.
- Images: PNG or JPEG by file signature, 15 MB each, 1 file for `icon`/`featureGraphic`/`tvBanner`
  and up to 8 for screenshot types. Replacing deletes the set and uploads the new files; a set whose
  sha256 list already matches is skipped. Replaced images cannot be restored from here.
- Unverified: the text of Google's review-in-progress error. It is matched on "in review".
