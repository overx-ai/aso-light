---
status: current
created: 2026-05-09
updated: 2026-12-23
---

# 007 — MCP Integration

> **TL;DR** — The MCP server at `/mcp` exposing the full REST surface as 215 annotated
> tools, authenticated with Personal Access Tokens. Read-only tools skip the approval
> prompt; destructive ones go through a per-operation consent gate. Includes client
> config and the high-leverage workflows.

ASO-Light ships a Model Context Protocol (MCP) server mounted on the FastAPI
backend at `/mcp`. It exposes the project's full REST surface (221 tools
across apps, pricing, metadata, keywords, reviews, visibility, RevenueCat,
ASO audit, swap, etc.) so an LLM client (Claude Desktop, OpenAI MCP client,
custom agents) can drive the product programmatically.

---

## What you can do with it

- "List my apps" / "show me the audit for app 7" / "what keywords are we tracking
  in en-US?"
- "Show me which user/PAT/ASC credentials this MCP client is actually using"
- "Show me current prices for the Pro subscription, then preview a 10% bump
  in EU territories"
- "Translate the German description draft and propose edits — but don't apply
  yet"
- "Swap `com.app.pro_monthly` for `com.app.pro_monthly.v2`, archive the old
  one, swap RevenueCat" — and get the iOS-side change checklist back inline
- "Check anomalies on my visibility watches" / "draft a reply to review 12345"

The full tool list is reachable from any MCP client; everything that the REST
API can do, the MCP server can do.

---

## Authentication: Personal Access Tokens (PATs)

Standard JWT access tokens expire in 30 minutes — too short for a long-lived
client config. PATs are long-lived bearer tokens scoped to a single user.

### Lifecycle

| Operation | Endpoint                              | Notes                                  |
| --------- | ------------------------------------- | -------------------------------------- |
| Issue     | `POST /api/v1/auth/tokens`            | Returns plaintext **once**             |
| List      | `GET /api/v1/auth/tokens`             | No plaintext — only `id`, `name`, `last_used_at` |
| Revoke    | `DELETE /api/v1/auth/tokens/{id}`     | Sets `revoked_at`; subsequent requests 401 |

Token format: `aso_pat_<32-byte-base64url>`. Stored as sha256 hash; constant-time
compare on auth. The plaintext is shown once at creation and never again — copy
it into your MCP client config immediately.

### Issuing one via curl

```bash
# 1. Login (existing JWT flow) to get a short-lived access token
curl -s -X POST http://localhost:8002/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"you@example.com","password":"..."}' | jq -r .access_token

# 2. Issue a PAT
curl -s -X POST http://localhost:8002/api/v1/auth/tokens \
  -H "Authorization: Bearer <ACCESS_TOKEN>" \
  -H 'Content-Type: application/json' \
  -d '{"name":"claude-desktop"}' | jq

# Copy the .token field — you won't see it again.
```

Or use the **Settings → Personal Access Tokens** panel in the web UI.

---

## Client config

### Claude Desktop

Edit `~/Library/Application Support/Claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "aso-light": {
      "url": "http://localhost:8002/mcp/",
      "headers": {
        "Authorization": "Bearer aso_pat_xxxxxxxxxxxxxxxxxxxxxx"
      }
    }
  }
}
```

Restart Claude Desktop. The tool list should populate (~124 tools).

### Other MCP clients (OpenAI Agents SDK, custom)

Any client that speaks streamable-HTTP MCP works. Point it at `http://<host>/mcp/`
(trailing slash matters — `redirect_slashes=False` is the project convention)
with `Authorization: Bearer <PAT>`. Bare `/mcp` 307-redirects to `/mcp/`, so
clients that send POST/DELETE on the bare path still work.

### Behind a reverse proxy

The MCP transport is plain HTTP (streamable). Pass `Authorization` through
to the backend; no special websocket handling required. CORS is already
permissive on the existing FastAPI app.

---

## Tool reference

Tool names are `<module>_<action>` — **underscores, never dots**. The
Anthropic tool-name regex is `^[a-zA-Z0-9_-]{1,64}$`, so a dotted name breaks
Claude Desktop outright; `backend/tests/test_mcp_tool_names.py` enforces this.

221 tools across 28 modules:

| Module        | Tools | Domain                                                           |
| ------------- | ----- | ---------------------------------------------------------------- |
| `account`     | 1     | Show the authenticated PAT, user, owned ASC credentials, and visible apps |
| `analytics`   | 6     | App Store analytics: enrol, sync, downloads / engagement / CPP performance |
| `apps`        | 3     | List/get/sync apps                                               |
| `asa`         | 20    | Apple Search Ads: orgs, campaigns, ad groups, keywords, negatives, CPP ads, reports |
| `aso`         | 1     | Run the ASO audit checklist on an app                            |
| `availability`| 2     | Get / update the app's available territories                     |
| `clash`       | 1     | Side-by-side competitor comparison                               |
| `clone`       | 3     | Read and retry clone/swap operations — the status channel for the long-running `swap_*` tools |
| `cpp`         | 12    | Custom Product Pages: CRUD, localizations + promotional text, organic-search keywords (`cpp_keywords_get` / `cpp_keywords_set`), screenshots, a whole export directory in one call (`cpp_screenshots_sync`), consent-gated delete (`cpp_screenshots_delete`) |
| `creative`    | 4     | Creative assets (spec 018): header and search art from Apple's asset library on a Custom Product Page, a PPO treatment or the editable version. `creative_assets_refdata` (Apple's current rules), `creative_assets_list`, `creative_assets_sync` (`<dir>/<locale>/creative/{header,search,universal}.*`, dry run by default, never deletes), consent-gated `creative_assets_delete` |
| `experiment`  | 16    | Product Page Optimization: experiments, treatments, treatment localizations + screenshots, a whole export directory into one treatment (`experiment_screenshots_sync`) |
| `growth`      | 1     | Ranked growth recommendations (pricing gaps, ASO gaps)           |
| `indices`     | 3     | GDP / PPP / BigMac / Spotify / Netflix index status & refresh    |
| `keywords`    | 15    | iTunes search/suggestions, keyword tracking, bulk import from Astro and other tools (`keywords_import`), rankings per country with rivals, visibility score (`keywords_visibility`), competitors |
| `keyword_intel`| 5    | Cached keyword volume/difficulty: read the cache, refresh the providers; free hints scoring (`keyword_intel_score_free`), keyword-field packing (`keyword_intel_pack_fields`, prompts) and the app-less niche finder (`keyword_intel_niche_scan`) |
| `idea_digest`  | 1    | `idea_digest_list`: app ideas from the daily digest and their Studio decision (spec 021); read-only, host-wide rather than per user |
| `listing`     | 5     | Listing optimizer (spec 019): `listing_brainstorm` (using vs missing keywords), `listing_gaps` (keyword × market, `missing_localized`), `listing_propose` (3 name/subtitle/keywords sets), `listing_localize` (batched → bulk-preview payload), `metadata_export` (JSON). Only gaps + export are read-only; the LLM-billing ones prompt |
| `metadata`    | 10    | App-info / version metadata, locale CRUD, bulk apply, AI translate |
| `play_apps`   | 2     | Google Play apps: list, sync ([docs/022](022-google-play.md)) |
| `play_listing`| 5     | Google Play store listing: read, AI-translate (suggestion only), publish several languages in one commit (`play_listing_update`), list and replace image sets (`play_images_replace`); both writes consent-gated and go to Google review unless held |
| `presets`     | 5     | Pricing-formula preset CRUD                                      |
| `previews`    | 3     | App preview videos from an export directory, probed with ffprobe first: main listing (`previews_sync`), a CPP (`cpp_previews_sync`), a PPO treatment (`experiment_previews_sync`) |
| `pricing`     | 48    | Subscription/IAP/group/intro-offer lifecycle + price CRUD, sync, apply, price points, bulk export/import |
| `revenuecat`  | 23    | RC credential, products, entitlements, offerings, packages       |
| `reviews`     | 7     | List, draft reply, translate, post/edit/delete responses         |
| `screenshots` | 5     | Main product page: per locale × display-type counts + gap worklist (`screenshots_list`), idempotent positional upload (`screenshots_upload`), delete + empty-set prune (`screenshots_delete`), a whole export directory in one call (`screenshots_sync`), CPP-vs-default montage (`screenshots_compare`) |
| `swap`        | 3     | Swap subscription / IAP productId end-to-end + suggest new id    |
| `territories` | 1     | List App Store territories with currency / GDP / VAT             |
| `visibility`  | 8     | Watches, snapshots, anomalies, share-of-voice                    |

Every tool carries an MCP annotation so a client knows whether to prompt:
96 are `readOnlyHint` (safe to call unattended, e.g. in plan mode), 52 are
`destructiveHint` and go through the consent gate below, and the remaining 73
are writes that still prompt. The classification lives in
`backend/app/mcp/consent.py` (`READ_ONLY` / `DESTRUCTIVE`) as an **allowlist**,
so anything unclassified fails closed — it keeps prompting rather than
silently advertising itself as safe.

Get the live, authoritative list at session start from your MCP client. Each
tool ships with the same Pydantic schema the REST API uses, so arguments and
return types are self-describing.

### High-leverage workflows

**Create a priceable in-app purchase from scratch**
1. `pricing_create_iap(app_id, product_id, name, iap_type)` — `productId` and
   `iap_type` are immutable from here, so get them right
2. `pricing_create_iap_localization(app_id, iap_id, locale, name, description)`
3. `pricing_preview_iap_prices(app_id, iap_id, index_type, base_price)`
4. `pricing_apply_iap_prices(app_id, iap_id, request)`

**No sync step is needed** — the price-point tier ladder is a global cache shared
by every app and product. Steps 3–4 work on an IAP created seconds earlier.
`pricing_sync_iap_prices` reads *this* product's existing prices and is only
required when a product already has prices that our cache has never seen; the
apply path will tell you so with a 409. Background:
[017-iap-lifecycle-and-price-schedules.md](017-iap-lifecycle-and-price-schedules.md).

**Swap a subscription productId safely** — the showcase
1. `pricing_list_subscription_groups(app_id)` to find the local subscription id
2. `swap_suggest_new_product_id(current_product_id)` to get a sane new id
3. `swap_subscription_product(app_id, subscription_id, new_product_id, auto_archive=true, swap_revenuecat=true)`
4. Read the returned `ios_checklist` — it tells the operator exactly what
   their iOS app must change. Full guidance:
   [006-product-swap-ios-integration.md](006-product-swap-ios-integration.md).
5. `clone_get_operation(app_id, op_id)` to read per-step status afterwards, and
   `clone_retry_operation` to resume a partial failure — a swap is a long
   multi-step operation, and these are how you avoid going blind mid-flight.
   RevenueCat packages move only after Apple approves the new product: run
   `clone_retry_operation` then.

**Optimize keywords for a locale**
1. `aso_aso_check(app_id)` → see metadata gaps
2. `metadata_get_snapshot(app_id)` → read current title/subtitle/keywords
3. `keywords_list_for_app(app_id)` → see currently tracked keywords + ranks
4. `keyword_intel_list(app_id)` → cached volume/difficulty per keyword
5. `keywords_search` / `keywords_suggestions` → find new candidates
6. `clash_run(app_id)` → compare against competitors
7. Propose edits, then `metadata_update_locale(...)` after user approval

Two different refreshes, easy to mix up:
`keywords_refresh_rankings(app_id)` re-scrapes iTunes SERP ranks for tracked
keywords, while `keyword_intel_refresh_providers(app_id)` re-runs the
volume/difficulty providers into `keyword_intel_cache`
([010](010-keyword-intelligence.md)).


**Bulk price update**
1. `pricing_export_prices(app_id)` → CSV/Excel of current prices
2. (Edit offline)
3. `pricing_import_prices(filename, file_base64)` → the prices of the file, and the territories it had to skip; changes nothing
4. `pricing_preview_subscription_prices(app_id, sub_id, ...)` → see the diff
5. `pricing_apply_subscription_prices(app_id, sub_id, ...)` → push to ASC

**Repair an interrupted localized screenshot run**

ASC's post-upload polling is flaky, so a 40-locale bulk upload can finish
looking complete while some locales are silently short — and Apple only says so
at submit time. The list tool is the API-side count that finds them:

1. `screenshots_list(app_id)` → per locale × display-type counts. `gaps` is the
   repair worklist (`locale`, `display_type`, `count`, `expected`, `missing`);
   `expected` defaults to the highest count any locale reached, so the locales
   that finished define the target. Pin it explicitly with `expected_count`.
2. `screenshots_upload(app_id, locale, display_type, file_base64, file_name,
   position=…)` per gap. Idempotent per (locale, display type, position): a
   re-run replaces the slot instead of doubling the locale. `verified` is the
   read-back verdict — `false` means Apple has not reported `COMPLETE` yet.
3. `screenshots_delete(app_id, locale, display_type, position=… | screenshot_id=…
   | delete_all=true)` to drop a wrong asset or clear a whole device family.
   Emptying a set prunes it, so no orphan (configured but empty) set is left.
4. `screenshots_list(app_id)` again → `complete: true`.

All three resolve the app's **editable** App Store version; against a live or
locked version they fail with a message naming the state
([spec 010](specs/010-mcp-main-listing-screenshots.md)).

**Ship a studio export as the main listing's screenshots**

`screenshots_sync(app_id, dir)` reads `<dir>/<locale>/NN.png` from disk, so no
image passes through the agent's context. That replaces ~160 base64
`screenshots_upload` calls for 8 slides × 10 locales × 2 families
([spec 013](specs/013-screenshots-sync-from-directory.md)).

1. `screenshots_sync(app_id, dir)` returns a **dry run** by default. It gives one
   row per locale × display type:
   - `skip`: every slot's `sourceFileChecksum` already equals the file's MD5. A slot
     Apple is still processing has no checksum yet; it is taken as the file when its
     name and byte size match, and it is counted in the row's `processing`. Wait for
     `processing == 0` before trusting a `skip` ([bug 009](bugs/009-sync-reads-processing-uploads-as-changed.md));
   - `replace`: some slots changed;
   - `upload`: the set is new;
   - `error`: the problem is named on the row.

   `untouched` lists the version's locales with no directory, the display types
   left alone, and the `variants/`, dot-directories and top-level files that were
   skipped.
2. Fix every `error` row. Until there are none, `apply=true` writes nothing. Each of
   these is an error:
   - an unknown pixel size;
   - a directory that is not one of the version's locales (`nl`, not `nl-NL`);
   - more than 10 files of one type;
   - a file that is not a PNG or JPEG;
   - a path whose realpath leaves the export directory (a symlink out of it);
   - two device families in one locale directory, unless `display_types` narrows it.
3. `screenshots_sync(app_id, dir, apply=true)` asks for [consent](#destructive-tools-and-consent), then replaces each type present as a unit,
   in filename order. Changed slots are replaced in place and trailing extras are
   deleted. Watch, iPad and every other type are never read for deletion. Each file
   is re-read and must still hash to its planned MD5 before its slot is touched.
   The result's `count` per row and `inventory.gaps` come from the read-back, not
   from the upload responses.
4. A rerun is all `skip` and writes nothing, so an interrupted apply resumes with
   the same call.

An apply over a full export runs for many minutes: 39 locales take about 15. A client
drops a call that is silent for 300 s (Claude Code), so both sync tools report MCP
progress while they apply ([bug 006](bugs/006-screenshot-sync-apply-silent-past-client-timeout.md)).
The tool takes the FastMCP `Context` as `ctx: Context | None = None`, which is injected
and never part of the input schema. It sends `0/N` first, then one report per locale ×
display-type row, and repeats the last state every `PROGRESS_HEARTBEAT_SECONDS` (30)
while one row or the read-back runs long. `ProgressReporter` in
`backend/app/mcp/progress.py` does this and is reusable by any long tool. A client that
sent no `progressToken` gets nothing, and a failed send is logged, never raised.

Only one apply runs per page. A second `apply=true` on the same target version, main
listing or CPP, is refused with a `ToolError` before it plans, while the first still
writes. Dry runs are never refused. The guard is in-process, which fits the backend's
single worker.

The display type comes from the pixel size, portrait or landscape:
`DISPLAY_TYPE_BY_SIZE` in `backend/app/services/asc/asset_sync.py`. The 6.9"
iPhone's 1320×2868 is filed under `APP_IPHONE_67`, because Apple has no
`APP_IPHONE_69`.

Sync folders are per user ([bug 028](bugs/028-dir-sync-reads-server-filesystem.md)).
`SCREENSHOT_SYNC_ROOTS` is a JSON object in `.env` mapping a user's email
(case-insensitive) to the folders their syncs may read, e.g.
`SCREENSHOT_SYNC_ROOTS={"owner@example.com": ["~/JACK"]}`. It defaults to `{}`: a user
with no entry is refused with "No sync folders are configured for your account." A
`dir` outside the caller's folders is refused as "`<dir>` is outside your sync
folders.", which never lists any folder. Both refusals happen before any App Store
Connect call. `run_asset_sync` loads the caller from the PAT's `user_id`
(`resolve_current_user` in `backend/app/mcp/context.py`), then resolves the
directory. Every file, poster and locale directory is then held to that resolved
export directory, at plan time and again at apply.

**Ship a studio variant export as a Custom Product Page's screenshots**

`cpp_screenshots_sync(app_id, cpp_id, dir)` is `screenshots_sync` with a CPP's
editable version as the target ([spec 015](specs/015-cpp-screenshots-sync.md)).
Point it at a studio `out/variants/<name>/`. Every sync runs one plan/apply path,
`run_asset_sync` in `backend/app/mcp/tools/screenshots.py`, over the engine in
`backend/app/services/asc/asset_sync.py` (`LocalizationAssetService`). A service binds
an asset kind (`LocalizationScreenshotService`, `PreviewSyncService`) to a
*localization source*: `MainListingSource`, `CPPSource` or `TreatmentSource`. So the
directory rules, the size table, the allowlist, the MD5 skip and the read-back above
hold unchanged. One difference:

- A locale directory the page has no localization for is planned as
  `create_localization`. On apply, the localization is created at that locale's
  first verified upload, and the locale's other display types reuse it. Only the
  app's own locales can be created, which are those of the newest App Store
  version. Any other directory is an `error` row.
- The reply carries `missing_families` ([bug 008](bugs/008-cpp-sync-hides-missing-device-family.md)):
  per locale, the display types the app's editable main listing holds that the page
  would still lack once the sync is done. App Store Connect refuses to submit a page
  short of a device family the app ships, and a sync of one family plans clean. It
  is computed for the dry run and the apply, from the plan plus what the page holds,
  is empty when complete or when no main version is editable, and never blocks an
  apply. `screenshots_sync` always returns it empty.

`cpp_screenshots_delete(app_id, cpp_id, locale, display_type, screenshot_id |
position | delete_all)` is the CPP twin of `screenshots_delete` and shares its
code. It is consent-gated.

**A CPP is written only on an editable version.** Editable means
`PREPARE_FOR_SUBMISSION`, `REJECTED`, `DEVELOPER_REJECTED` or `METADATA_REJECTED`.
`WAITING_FOR_REVIEW` and `IN_REVIEW` are refused, and nothing falls back to another
version. The error names every state found. This holds for `cpp_ensure_localization`,
`cpp_upload_screenshot`, `cpp_screenshots_sync` and `cpp_screenshots_delete`.
`cpp_upload_screenshot` reads its localization's version with
`?include=appCustomProductPageVersion`. A version that is not returned counts as not
editable.

**A CPP id is checked against the app.** Every `cpp_*` tool that takes a `cpp_id` first
lists the app's pages and refuses an id that is not among them ("Custom Product Page not
found for this app"), before any call names the page: one ASC key reaches every app of
its Apple team. `cpp_list_screenshots` and `cpp_upload_screenshot` take
`(app_id, cpp_id, localization_id, …)` and also refuse a localization that is not on one
of that page's versions ([bug 048](bugs/048-cpp-ids-not-checked-against-the-app.md)).

**Ship a studio variant export as a PPO treatment's screenshots**

`experiment_screenshots_sync(app_id, experiment_id, treatment_id, dir)` is the same
sync with a Product Page Optimization treatment as the target
([spec 016](specs/016-experiment-screenshots-sync.md)). `TreatmentScreenshotService` is
the third localization source. Use it to A/B screenshot sets against the default page:
a CPP only gets the traffic sent to its URL, while a PPO test has Apple split organic
traffic.

- The experiment must be the app's, and the treatment the experiment's. Both are
  checked before any read of the treatment.
- The experiment must be `PREPARE_FOR_SUBMISSION`, `READY_FOR_REVIEW` or `REJECTED`.
  Anything in review, running or finished is refused by name before any write.
- A missing treatment localization is planned as `create_localization`, as for a CPP.
- There is no `missing_families`: a treatment is judged against the original, so sync
  every family the treatment should show.
- `version_id` in the reply is the treatment id.

**Ship app preview videos from an export directory**

`previews_sync(app_id, dir)`, `cpp_previews_sync(app_id, cpp_id, dir)` and
`experiment_previews_sync(app_id, experiment_id, treatment_id, dir)` are the three syncs
above with `appPreviewSets` as the target ([spec 017](specs/017-cpp-keywords-promo-text-and-previews.md)).
Each takes `locales?`, `preview_types?` and `apply=false`, and returns the same rows, with
the `previewType` in `display_type`. The layout is `<dir>/<locale>/NN_*.mp4|mov|m4v`: the
fastlane `previews/` layout, and hero-ai's `appstore-exports/previews/<project_id>/<locale>/01_preview.mp4` (pass the project folder, hero's `export_dir`, as `dir`).

- **Probe first.** Every file is checked with ffprobe (`FFPROBE_BIN`, default `ffprobe`
  on `PATH`) before it is planned. A failure is an `error` row that names each rule broken:
  - an MP4/MOV container: ffprobe parses it with the MOV demuxer only and opens no URL,
    so a renamed MPEG-TS is "not a readable video";
  - 15–30 s long;
  - 886×1920 (`IPHONE_67`) or 1200×1600 (`IPAD_PRO_3GEN_129`), either orientation. A
    1290×2796 screenshot-sized export is refused;
  - H.264 video at ≤30 fps;
  - a stereo audio track;
  - ≤500 MB.

  A missing ffprobe fails the whole call with one message.
- **Poster frame.** An optional `NN_*.poster.txt` beside the video holds `HH:MM:SS:FF`
  (default `00:00:05:00`). It goes into the reservation as `previewFrameTimeCode`. Identity
  is the MD5, so changing only the poster file does not re-upload the video.
- **Limits.** At most 3 previews per type per locale (`PREVIEW_MAX_PER_TYPE`). The
  editability rules of each target, the allowlist, the MD5 skip, the `processing` rule for
  a slot Apple is still transcoding, the read-back and per-row progress are the
  screenshot sync's.
- **One apply per page.** The guard is keyed by asset kind and version, so a preview apply
  and a screenshot apply on one page may run together. `missing_families` is always empty.

The rules live in one place, next to `DISPLAY_TYPE_BY_SIZE`: `PREVIEW_TYPE_BY_SIZE`,
`PREVIEW_MIN_S`, `PREVIEW_MAX_S`, `PREVIEW_MAX_BYTES` and `PREVIEW_MAX_PER_TYPE` in
`asset_sync.py`. The probe is `backend/app/services/asc/previews.py`.

**Give a CPP its own search keywords and promotional text**

`cpp_keywords_get` / `cpp_keywords_set` assign a page's organic-search keywords. Only ids
Apple lists for the app's locale can be linked, and a crowded 4.3(b) term is a warning.
`cpp_ensure_localization` takes `promotional_text` (≤170). See
[013](013-custom-product-pages-and-visual-compare.md#search-keywords-promotional-text-and-previews-spec-017).

There are pre-built MCP prompts (`swap_product_safely`, `optimize_keywords`)
that walk through these flows. Most LLM clients show prompts as quick-pick
templates.

---

## Authorization model

Every tool that takes an `app_id` runs the same ownership chain that the
REST API enforces:

```
PAT → user_id → app.credential_id → credential.user_id == user_id
```

A PAT cannot access another user's apps. Implementation:
[`backend/app/mcp/context.py`](../backend/app/mcp/context.py) → `resolve_app`
delegates to [`_get_verified_app`](../backend/app/api/v1/_deps.py).

There are no scopes (yet). A PAT has full parity with the user's REST
permissions, and writes go through the same App Store Connect / RevenueCat
client paths the REST API uses. **Treat PATs as you would the user's
password** — they grant write access to live App Store metadata, prices,
and review responses.

---

## Operational notes

- **Mounted at** `/mcp` (not `/api/v1/mcp`) — the FastAPI app composes its
  lifespan with `mcp_app.lifespan` so the MCP session manager initializes on
  startup.
- **Long-running ASC operations** (clone/swap, sync_price_points, refresh
  rankings) run synchronously in-tool; expect tool calls to take tens of
  seconds for large operations. The MCP client's request-timeout settings
  apply.
- **Logs**: every tool invocation is logged through the same `app` logger
  the REST API uses. Look for `app.mcp.*` in dev logs.
- **Rate limiting**: the underlying ASCClient has a 150ms min interval
  between requests + 429 backoff. The MCP server inherits this transparently.
- **AI call cap**: `metadata_translate` and `reviews_draft_reply` share one
  per-app budget (500 calls / rolling 30 days, persisted in
  `metadata_translation_cache`; a draft is a `review_draft` usage row). The MCP
  tool returns the same quota-exceeded error that the REST endpoint returns.
- **Index refresh limit**: `indices_refresh` shares the REST bucket
  (`INDEX_REFRESH_BUCKET`, 2 per user per minute) via `allow()` in
  `app/core/ratelimit.py`.
- **ASC errors**: format Apple failures with `asc_error_detail(exc)` (network →
  fixed "could not be reached", 401/403 → "add a new key"). An
  error of Apple, Apple Ads, RevenueCat, Google Play or iTunes that a tool doesn't
  catch is mapped by `AscErrorMiddleware`; a tool's
  own `ToolError(...) from exc` is left as written.

---

## Adding a new tool

1. Add the corresponding REST endpoint first (or pick an existing one).
2. In the matching `backend/app/mcp/tools/<module>.py`, add a function with
   `@mcp.tool(name="<module>_<action>")`. **Use underscores, not dots** — the
   Anthropic tool-name regex is `^[a-zA-Z0-9_-]{1,64}$`, so a dotted name
   (`module.action`) is rejected by Claude Desktop. Claude Code silently
   rewrites `.`→`_`, which hides the bug until someone connects via Desktop.
3. Use `session_scope()` for the DB session, `resolve_app()` for app-scoped
   tools, `get_user_id()` for user-scoped tools.
4. Reuse Pydantic schemas from `backend/app/schemas/`.
5. Convert `HTTPException` from underlying helpers to
   `fastmcp.exceptions.ToolError`.
6. Verify with:
   ```bash
   cd backend && uv run python -c "
   import asyncio
   from app.mcp.server import mcp
   async def main():
       tools = await mcp.list_tools()
       print([t.name for t in tools if t.name.startswith('<module>.')])
   asyncio.run(main())
   "
   ```

---

## Troubleshooting

**"401 Unauthorized" from the MCP client.** Check the PAT is not revoked
(`GET /api/v1/auth/tokens`). Confirm the `Authorization: Bearer aso_pat_...`
header is being sent — some clients lowercase or strip headers.

**Tool list is empty in the client.** Confirm `http://localhost:8002/mcp/`
returns 401 on `GET` (auth-required, mount works). 404 means the mount didn't
register; 200 with no body usually means a stale Vite/CORS proxy in front.

**A tool returns "Stored credential is not a valid PEM private key."** The
encrypted .p8 stored on the credential is corrupt or was uploaded as a fixture.
Add your real .p8 file as a new key on the **Credentials** page and sync apps: the
apps move to the new key and keep their history. Delete the old key only after that,
because deleting a key also deletes the apps that still use it. The validator now
rejects non-parseable PEMs at upload time.

**A tool returns "not found" for an app you own.** The user_id resolution
goes through the PAT → owner chain. If you issued the PAT under a different
account than the one that owns the app, you'll get `App access denied`. Re-issue
the PAT under the right account. `account_whoami` is the fastest way to confirm
which user, PAT, credentials, and app rows the current MCP session can see.

**`metadata_translate` or `reviews_draft_reply` returns quota-exceeded.** 500 calls / 30 days per app, shared by both.
Wait or raise the cap by editing the `MetadataTranslationCache` row.

**Swap tool succeeded but RC steps failed.** The ASC side is done; only RC
linkage is missing. Retry with `clone_retry_operation` (or fix RC by hand —
never detach the old productId from an entitlement), then iOS can proceed per the response's
`ios_checklist`. See [006](006-product-swap-ios-integration.md) §8.


## Destructive tools and consent

52 of the 221 tools are destructive — they delete data, overwrite live App Store
content, or are otherwise not undoable. They are listed in `DESTRUCTIVE` in
`app/mcp/consent.py`, and `ConsentGate` middleware refuses the first call to any
of them:

```
keywords_remove {"app_id": 3, "keyword_id": 42}
-> CONSENT REQUIRED — keywords_remove is destructive and was not confirmed.
   Deletes a tracked keyword and its entire ranking history.
   Arguments this consent covers: { "app_id": 3, "keyword_id": 42 }
   ... repeat the identical call with confirm="<token>".

keywords_remove {"app_id": 3, "keyword_id": 42, "confirm": "<token>"}
-> executes
```

**Consent is per operation, never a session unlock.** The token is single-use,
expires in 300s, and is bound to the exact tool, the exact arguments and the user
it was issued to. Repeating an approved call needs a fresh token; a token minted
for one locale is refused for another. `confirm` is stripped before the tool runs,
so no tool declares it.

Tools are also stamped with `destructiveHint` on `tools/list`, which is what makes
MCP clients prompt before calling them.

**Directory syncs are gated only when they write.** The six `*screenshots_sync` and
`*previews_sync` tools need a token with `apply=true`; their dry run does not
(`GATED_WHEN`). The token does not name how many files go: the dry run does. Clients
may still prompt for a dry run, because MCP marks a whole tool, not one call.

**Adding a destructive tool.** Register it in `DESTRUCTIVE` with a sentence saying
what it destroys. `tests/test_consent.py::test_no_destructive_shaped_tool_escapes_the_gate`
fails the build if a tool named `*delete*`/`*remove*`/`*archive*`/`*detach*`/`*unassign*`/
`*_apply*`/`*sync*` is neither gated nor listed in `REVIEWED_SAFE`.

**`DELETE /api/v1/credentials/{id}`** has no MCP tool and so is not covered by the
gate. It deletes every bound app and everything stored for it, and requires
`?confirm_app_count=N` matching the real count.