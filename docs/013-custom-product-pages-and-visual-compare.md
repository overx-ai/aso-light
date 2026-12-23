---
status: current
created: 2026-06-16
updated: 2026-12-02
---

# 013 — Custom Product Pages + Visual Old-vs-New Screenshot Compare

> **TL;DR** — Custom Product Page CRUD plus screenshot upload, a Pillow before/after
> compositor for judging creative, and ASA wiring so each ad group serves a tailored
> page. Since spec 017 a page also takes promotional text, its own organic-search
> keywords and app preview videos.

## Context & goal

Driven by a real problem on **Refresher (ai.overx.refresher)**: App Store conversion ~3.45% and Apple Search Ads TTR ~3.1% — the screenshots are the bottleneck. We need ASO-Light to (a) let us **see old-vs-new screenshots side by side** to judge creative before shipping, and (b) manage **Custom Product Pages (CPPs)** and wire them to ASA ad groups so each ad group serves a tailored, higher-converting page.

CPP is the backbone: the "new" set in the visual comparison **is** a CPP's screenshot set, and CPPs get assigned to ASA ad groups.

## Decisions (confirmed)
- **Compare surface:** MCP tool (returns a composited before/after image) **+** a React "Compare" page in the web UI.
- **Comparison source:** "old" = the **default** product page screenshots (live), "new" = a selected **Custom Product Page**'s screenshot set.
- **CPP scope:** full **CRUD + screenshot management + ASA wiring** (link a CPP to specific ad groups).

## Architecture recon (current state)
- **Backend:** FastMCP ≥2 + FastAPI; tools in `backend/app/mcp/tools/<domain>.py`, registered in `backend/app/mcp/server.py`. Services in `backend/app/services/`. Pydantic schemas in `backend/app/schemas/`. Postgres + Alembic. `uv`, Python ≥3.12.
- **ASC client:** `backend/app/services/asc/client.py` — ES256 JWT (PyJWT), 150ms throttle + 429 backoff, helpers `_get`, `_post`, `_patch`, `_delete`, `_get_all_pages`. v2 reachable via `BASE_URL.replace("/v1","/v2")` (see `pricing.py` IAP flow).
- **MCP context:** `backend/app/mcp/context.py` — `session_scope()`, `resolve_app(app_id, session)`, `get_user_id()`, `_get_asc_client_for_app(...)`; raise `fastmcp.exceptions.ToolError` for user-visible errors.
- **Screenshots today:** only subscription/IAP **review** screenshots (3-step reserve→PUT→commit). **No marketing-screenshot fetch, no image compositing (no Pillow), no CPP code.** FastMCP supports a native `Image` return type (not yet used).
- **Frontend:** React 19 + Vite + Mantine v8 + TanStack Query; all API calls go through `frontend/src/lib/hooks.ts`; pages under `frontend/src/pages/`. REST under `/api/v1/...` (JWT); MCP at `/mcp/` (PAT).

## ASC API shapes (Custom Product Pages)
Resource hierarchy (App Store Connect API):
- `appCustomProductPages` — attrs `{ name, visible }`; rel `app` (required on create), `appCustomProductPageVersions`.
  - `POST /v1/appCustomProductPages` `{data:{type, attributes:{name,visible}, relationships:{app:{data:{type:"apps",id}}}}}`
  - `GET /v1/apps/{id}/appCustomProductPages`, `GET/PATCH/DELETE /v1/appCustomProductPages/{id}`
- `appCustomProductPageVersions` — attrs `{ version (ro), state (ro), deepLink }`; rel `appCustomProductPage`, `appCustomProductPageLocalizations`.
  - `GET /v1/appCustomProductPages/{id}/appCustomProductPageVersions`, `POST /v1/appCustomProductPageVersions`
- `appCustomProductPageLocalizations` — attrs `{ locale, promotionalText }`; rel `appCustomProductPageVersion`, `appScreenshotSets`, `appPreviewSets`.
  - `GET /v1/appCustomProductPageVersions/{id}/appCustomProductPageLocalizations`, `POST /v1/appCustomProductPageLocalizations`
- Screenshots reuse the **standard** set/asset model: `appScreenshotSets` (attr `screenshotDisplayType`, rel `appCustomProductPageLocalization`, `appScreenshots`) → `appScreenshots` (3-step reserve→`PUT` to `uploadOperations`→`PATCH uploaded=true`). The DEFAULT page's screenshots live under `appStoreVersionLocalizations/{id}/appScreenshotSets` — add a fetch helper for both.

## Search keywords, promotional text and previews (spec 017)

Since Oct 2025 a CPP can appear in organic search for keywords assigned to it (up to 70
CPPs per app). Refresher's CPPs must earn that traffic, since paid-ads scaling was ruled
out. [Spec 017](specs/017-cpp-keywords-promo-text-and-previews.md) added the write paths.
The shapes below come from Apple's docs JSON, read 2026-10-17
(`developer.apple.com/tutorials/data/documentation/appstoreconnectapi/<page>.json`).

**Localization.** `appCustomProductPageLocalizations` has the attributes `locale` and
`promotionalText`. Its `PATCH` takes only `promotionalText`. Its relationships are
`appCustomProductPageVersion`, `appScreenshotSets`, `appPreviewSets`, `searchKeywords`
and `placements`.

**`appKeywords`.**
- The resource is an `id` and `type: appKeywords`, with **no attributes**. `fields[appKeywords]`
  lists no values, and the schema does not say what the id is. So `cpp_keywords_set`
  never builds an id: it only links ids that Apple lists.
- The lists are `GET /v1/apps/{id}/searchKeywords` (the app's keywords;
  `filter[locale]`, `filter[platform]`, `limit` ≤ 200) and
  `GET /v1/appStoreVersionLocalizations/{id}/searchKeywords`. For a CPP localization they
  are `GET …/{id}/searchKeywords` (resources) and `GET …/{id}/relationships/searchKeywords`
  (linkages).
- Link and unlink with `POST` / `DELETE /v1/appCustomProductPageLocalizations/{id}/relationships/searchKeywords`.
  The body is `{"data": [{"type": "appKeywords", "id": …}]}` and the reply is 204. The POST
  also documents 409 and 422.
- **Not verified live.** The read-only GET on Refresher's CPP was not run in the
  implementing session. If Apple's ids turn out opaque, words never match: pass the ids
  from `cpp_keywords_get.available` instead.

**Tools.**
- `cpp_ensure_localization {…, promotional_text?}` writes the text with the `PATCH` above.
  Over 170 characters (`FIELD_CHAR_LIMITS`) is refused before any call, and only an
  editable version is written.
- `cpp_keywords_get {app_id, cpp_id, locale}` returns the localization's `keywords` and
  `available`, the app's ids for that locale. It reads the editable version, or
  whichever version holds the locale when none is editable.
- `cpp_keywords_set {app_id, cpp_id, locale, keywords[], apply=false}` diffs the list
  against the editable version's localization and returns `add` / `remove` / `keep` plus a
  row per keyword:
  - A keyword matches an `available` or assigned id when they are equal, ignoring case
    and repeated spaces. Anything else is an `error` row, and nothing is written while
    one exists.
  - `CROWDED_CATEGORY_TERMS` (the 4.3(b) list: dating, flashlight, sound effects,
    wallpaper, timer, fortune telling, astrology, horoscope, zodiac, palm reading, tarot)
    is matched as whole words, plurals included. A hit is a `warning` on the row; it
    never blocks.
  - `apply` POSTs the adds, DELETEs the removes and reads the set back into `keywords`.
- `cpp_previews_sync` loads app preview videos onto a page: see [007](007-mcp-integration.md).

**`appPreviewSets` / `appPreviews`.**
- A set has the attribute `previewType` and links to an `appStoreVersionLocalization`,
  an `appCustomProductPageLocalization` or an `appStoreVersionExperimentTreatmentLocalization`.
  These are the same three parents as screenshots.
- `PreviewType` values: `IPHONE_67`, `IPHONE_65`, `IPHONE_61`, `IPHONE_58`, `IPHONE_55`,
  `IPHONE_47`, `IPHONE_40`, `IPHONE_35`, `IPAD_PRO_3GEN_129`, `IPAD_PRO_3GEN_11`,
  `IPAD_PRO_129`, `IPAD_105`, `IPAD_97`, `DESKTOP`, `APPLE_TV`, `APPLE_VISION_PRO`.
  Apple's 886×1920 iPhone preview goes to `IPHONE_67`, and the 1200×1600 iPad one to
  `IPAD_PRO_3GEN_129`.
- Reserve with `POST /v1/appPreviews`. It takes `fileName` and `fileSize` (required),
  `mimeType` and `previewFrameTimeCode`, plus the `appPreviewSet` relationship. Commit with
  `PATCH` `uploaded`, `sourceFileChecksum` and, optionally, `previewFrameTimeCode`.
- On read, `videoDeliveryState` (`AWAITING_UPLOAD`, `UPLOAD_COMPLETE`, `PROCESSING`,
  `COMPLETE`, `FAILED`) replaces the deprecated `assetDeliveryState`, and
  `previewFrameImage` replaces `previewImage`.

## ASA → CPP assignment (Apple Search Ads Campaign Management API)
- A Custom Product Page ad is an **Ad** inside an ad group that points to a **creative**, and the creative points to the page. `asa_assign_cpp` checks the page against `GET /apps/{adamId}/product-pages`, finds or creates the creative (`POST /creatives` with `adamId`, `productPageId`, `name`, `type: CUSTOM_PRODUCT_PAGE`) and then creates the ad (`POST /campaigns/{campaignId}/adgroups/{adGroupId}/ads` with `creativeId`, `name`, `status`). Apple allows one creative per page and organization, and one custom page per ad group.

---

## Phase A — CPP backend foundation (verifiable, self-contained)
**New files:**
- `backend/app/services/asc/cpp.py` — `ASCCustomProductPageService(client)` with: `list_cpps(asc_app_id)`, `get_cpp(cpp_id)`, `create_cpp(asc_app_id, name, visible)`, `update_cpp(cpp_id, name?, visible?)`, `delete_cpp(cpp_id)`, `list_versions(cpp_id)`, `list_localizations(version_id)`, `get_cpp_screenshots(localization_id)` (sets + assets), and `get_default_screenshots(version_localization_id)` for the default page.
- `backend/app/schemas/cpp.py` — `CPPResponse`, `CPPVersion`, `CPPLocalization`, `ScreenshotSet`, `Screenshot{id, file_name, source_url, display_type}` Pydantic models.
- `backend/app/mcp/tools/cpp.py` — `@mcp.tool` wrappers: `cpp.list`, `cpp.get`, `cpp.create`, `cpp.update`, `cpp.delete`, `cpp.list_screenshots`. Use `resolve_app`/`session_scope`/`get_user_id`; convert `HTTPException`→`ToolError`.
- Register the module import in `backend/app/mcp/server.py`.

**Verify:** `cd backend && uv run python -c "import asyncio; from app.mcp.server import mcp; print([t.name for t in asyncio.run(mcp.list_tools()) if t.name.startswith('cpp.')])"` ; `uv run pytest`.

## Phase B — Screenshot upload to a CPP
- Extend `ASCCustomProductPageService` with the 3-step screenshot upload to a CPP localization's `appScreenshotSets`/`appScreenshots` (mirror the review-screenshot flow in `pricing.py`). MCP tool `cpp.upload_screenshot(cpp_id, locale, display_type, file_base64, file_name)`.

## Phase C — Visual compositor + compare tool
- Add **Pillow** to `backend/pyproject.toml`.
- `backend/app/services/visual/compare.py` — fetch default-page screenshots (old) + a CPP's screenshots (new) for a locale/device, download the image assets, and composite a 2-row BEFORE/AFTER montage (per-image labels + titles). Return PNG bytes.
- MCP tool `screenshots_compare(app_id, cpp_id, locale, device)` → returns a FastMCP `Image` (composited PNG) so agents can view it.
- Both refuse a `cpp_id` that is not in the app's own page list (REST 404, MCP `ToolError`; one extra ASC GET per montage) — [bug 057](bugs/057-compare-montage-reads-a-cpp-id-unchecked.md).
- REST `GET /api/v1/apps/{app_id}/screenshots/compare?cpp_id=&locale=&device=` → PNG, for the web UI.

## Phase D — React Compare page + CPP management UI
- `frontend/src/pages/Compare.tsx` (route + nav entry): app + locale + device + CPP pickers; renders the composited before/after image; a CPP list/create/edit panel.
- Hooks in `frontend/src/lib/hooks.ts` (TanStack Query) for the new REST endpoints. Mantine components, matching existing pages.

## Phase E — ASA wiring
- `backend/app/services/asa/` + `asa.py` tools: `asa_list_cpp_ads(ad_group_id)`, `asa_assign_cpp(ad_group_id, cpp_id, name)` (creates the Ad, through the creative of the page), `asa_unassign_cpp(ad_group_id, ad_id)`. Surface in the ASA/paid-search frontend page.

## Phase F — tests + docs
- `backend/tests/test_cpp.py` (service + tool ownership), `test_visual_compare.py` (compositor with sample images). Update `docs/INDEX.md`. Frontend vitest for the Compare page.

## Notes / risks
- ASC marketing-screenshot fetch is new to this codebase — reuse the authed `ASCClient` + `_get_all_pages`; the image asset URL is built from `imageAsset.templateUrl` (`{w}`/`{h}`/`{f}` substitution) — download via plain httpx (no auth needed for the CDN URL).
- The ASA requests follow Apple's v5 documentation (checked 2026-12-23) and were never tried against a live account.
- CPP create auto-creates a draft version; localizations are added under that version.
- Writes go only to an editable version (`PREPARE_FOR_SUBMISSION` or rejected); a page in review is refused. A whole variant export syncs with `cpp_screenshots_sync`: see [007](007-mcp-integration.md) and [spec 015](specs/015-cpp-screenshots-sync.md).