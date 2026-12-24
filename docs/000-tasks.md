---
status: current
created: 2026-04-26
updated: 2026-12-23
---

# 000 - Tasks

> **TL;DR** — The backlog: Active, Completed and Backlog tables with owner, status and
> priority. Four items are still pending, all low-to-medium priority. Update the table
> when you start or finish work — this is the only place task state lives.

## Active

| # | Task | Area | Status | Priority | Notes |
|---|------|------|--------|----------|-------|
| T-006 | Apple Search Ads API integration (keyword popularity) | Keywords | pending | high | Requires Apple Search Ads account |
| T-007 | Background scheduler for index + ranking refresh | Backend | pending | medium | APScheduler or asyncio tasks |
| T-009 | Code split frontend bundle (1.1MB) | Frontend | pending | low | Dynamic imports for route chunks |
| T-024 | Fix pre-existing pytest-asyncio markers | Backend | pending | low | `test_preview_endpoint.py`, `test_preview_pricing.py` — surfaced during Phase 5 quality gate |

## Completed

| # | Task | Area | Completed | Notes |
|---|------|------|-----------|-------|
| T-001 | Backend scaffolding (FastAPI, config, DB, Makefile) | Backend | 2026-03-23 | |
| T-002 | Frontend scaffolding (React, Vite, Mantine v8, router) | Frontend | 2026-03-23 | |
| T-003 | SQLAlchemy models + territory seed data (202 territories) | Backend | 2026-03-23 | |
| T-004 | Auth API + ASC credential management + ASC client | Backend | 2026-03-23 | |
| T-005 | Frontend auth pages + credential page + dashboard | Frontend | 2026-03-23 | |
| T-006 | ASC pricing service + pricing API endpoints | Backend | 2026-03-23 | |
| T-007 | Price calculators (PPP/BigMac/Netflix/Spotify/FixedPayout) | Backend | 2026-03-23 | |
| T-008 | Economic index fetchers + refresh service | Backend | 2026-03-23 | |
| T-009 | Frontend pricing UI (PriceGrid, MultiplierPanel, PriceDiff) | Frontend | 2026-03-23 | |
| T-010 | Price presets CRUD + Excel/CSV export/import | Full-stack | 2026-03-23 | |
| T-011 | Keyword analysis (iTunes hints, rank tracking, cross-localization) | Full-stack | 2026-03-23 | |
| T-012 | Project init (git, deps, .env, integration tests) | DevOps | 2026-03-23 | bcrypt fixed |
| T-013 | ASC rate limiter (150ms throttle + 429 backoff) | Backend | 2026-04-12 | Global lock, 6 retries |
| T-014 | Price point filesystem cache | Backend | 2026-04-12 | Per-territory JSON, async I/O |
| T-015 | Price safety limits (+20%/-25%) | Backend | 2026-04-12 | Skips territories exceeding threshold |
| T-016 | Localization management (subs + IAPs) | Full-stack | 2026-04-12 | Bulk sync, JSON import, v2 API for IAPs |
| T-017 | Review screenshot upload (subs + IAPs) | Full-stack | 2026-04-12 | 3-step flow, _put_binary for S3 |
| T-018 | Manual price pins | Full-stack | 2026-04-12 | Pin toggle, resolve to nearest Apple tier |
| T-019 | IAP full pricing workflow | Full-stack | 2026-04-12 | Mirrors subs: sync, preview, apply, pins |
| T-020 | GDP-bracket pricing strategy (spec 005) | Full-stack | 2026-04-30 | 4 absolute tiers + World Bank GDP data; safety band → ±50% |
| T-021 | App availability management page | Full-stack | 2026-04-30 | Per-territory availability editor |
| T-022 | Subscription management (groups + subs + group locs + intro offers) | Full-stack | 2026-05-01 | Spec 006; submit-for-review remains manual |
| T-023 | Metadata Editor + Cross-Loc + AI translation (Phase 5) | Full-stack | 2026-05-05 | Spec 007; 17 sub-tasks; `AnthropicTranslator` (Haiku 4.5); cap 500/app/30d; suggestion-only |
| T-010 | Alembic migrations (replace create_all in dev) | Backend | 2026-05-09 | Startup now upgrades via Alembic before seeding territories |
| T-025 | Bulk locale creation + keyword-research fixes (spec 012) | Backend | 2026-08-24 | R1 `create_missing` on bulk metadata (unblocks 31-locale fan-outs); R2 `X-Apple-Store-Front` header — `keywords_suggestions` had silently returned `[]` since day one; R3 real `keyword_intel_*` MCP tools, 2 mislabeled aliases deleted; R5 single `FIELD_CHAR_LIMITS` + retry-then-raise instead of mid-word truncation; R6 search-term report app-scoped. 331 → 347 tests |
| T-026 | Main product-page screenshots over MCP (spec 010) | Backend | 2026-08-24 | `screenshots_list` / `_upload` / `_delete`; `delete_screenshot` / `delete_screenshot_set` are the first deletes in the screenshot service layer. `screenshots_list` is the resume/repair primitive for an interrupted bulk run |
| T-027 | Keyword follow-ups after 014/019 live check | keyword_intel | 2026-11-02 | Bugs 015-018 (retired OpenRouter model, head terms scored 0, generic brainstorm expansion, empty reasoning completion cached); `pack_storefront(spent_texts=)`; pack/localize `warnings`; `source_locale` check; export Blob error parsing |
| T-029 | Google Play base: credentials, app sync, client (spec 029) | Full-stack | 2026-12-11 | /code; untested against a real Google account |
| T-031 | Google Play store listing: text, translation, images, publish with hold (spec 031) | Full-stack | 2026-12-12 | /code; untested against a real Google account |
| B-004 | App preview videos (`appPreviewSets`) | Backend | 2026-10-17 | Spec 017: `previews_sync` / `cpp_previews_sync` / `experiment_previews_sync`, ffprobe-checked before any upload; the screenshot sync engine became `services/asc/asset_sync.py`, shared by both kinds |
| B-071 | `listing_gaps` and `keywords_list_for_app` had no limit | Backend | 2026-12-23 | Spec 034: `limit` and `offset`, 20 keywords and 100 rows by default |

## Backlog

| # | Task | Area | Priority | Notes |
|---|------|------|----------|-------|
| T-028 | Live check of free hints vs ASA popularity (Spearman, share of floor-5 terms rescued) on one ASA app | keyword_intel | medium | blocked: no ASA credential linked (2026-11-02). Free path live-checked on Refresher |
| B-001 | Google Play price management | Backend | high | Spec 030. Base (029) and store listing (031) shipped. Blocked on a real service-account key |
| B-002 | DeepL / OpenAI / Gemini translation providers | Backend | low | Anthropic shipped in Phase 5; ABC ready — formalize `model_name` property when 2nd provider lands |
| B-003 | In-App Events management | Backend | low | Phase 6+ |
| B-014 | Hoist `asc_tool_error` into `app/mcp/context.py` | Backend | low | Defined identically in `mcp/tools/cpp.py` + `mcp/tools/screenshots.py`, a third variant in `experiment.py`, atop ~20 inline `except ASCAPIError → ToolError`. **`screenshots.py`'s copy is a superset** (also maps `VersionNotEditableError`) — a naive hoist loses that. Deferred from spec 012 as partial-DRY churn |
| B-015 | `screenshots_list` reports `complete=True` for a version with zero screenshot sets | Backend | medium | No sets → no display types → no gaps → the "is this submittable?" flag says yes. `total_screenshots: 0` is the only tell. Either require `display_types` or infer required device families |
| B-016 | `run_providers` continues on a poisoned session | Backend | medium | A provider raising a DB error leaves the session unusable, so every later `upsert_intel` fails too. Pre-existing (inherited verbatim from the REST route); a savepoint per provider fixes it |
| B-005 | Review management (read + reply + sentiment) | Backend | low | Recommended Phase 7 |
| B-011 | Competitor Spy (reverse-keyword lookup) | Full-stack | high | Recommended Phase 6; cold-start growth tool |
| B-012 | Keywords Explorer (autocomplete chains, related queries) | Full-stack | high | Recommended Phase 6 |
| B-013 | MCP server exposing metadata read/write to Claude Code | Backend | medium | Recommended Phase 8; depends on Phase 5 metadata layer |
| B-006 | Third-party keyword API (AppTweak/data.ai) | Backend | medium | Optional premium tier |
| B-007 | Docker Compose for full stack | DevOps | medium | Prod deployment |
| B-008 | Admin panel for index data management | Frontend | low | Manual override of Netflix/Spotify data |
| B-009 | Email notifications for rank changes | Backend | low | Alerting system |
| B-010 | Subscription price equalization (Apple's cross-territory sync) | Backend | high | `GET /v1/subscriptionPricePoints/{id}/equalizations` |
| B-017 | ci.yml: add permissions: contents: read, a concurrency group, pin third-party actions to SHAs | CI | low | audit 2026-11-28 |
| B-018 | ops/ai.overx.aso-ideas.plist: absolute /Users paths in a public repo, no install target, unbounded log | Ops | low | audit 2026-11-28 |
| B-019 | Makefile db-up/db-down use docker-compose v1; use docker compose | Ops | low | audit 2026-11-28 |
| B-020 | Backend port 8002 hardcoded in Makefile, vite config and docs; BACKEND_PORT variable | Ops | low | audit 2026-11-28 |
| B-021 | Delete the stale untracked aso_light.db at the repo root (backend uses backend/aso_light.db) | Ops | low | audit 2026-11-28 |
| B-022 | Money pages show empty states on query errors; shared error state (DashboardPage.tsx:141, PricingPage.tsx:406/927, 8 pages ignore isError) | Frontend | low | audit 2026-11-28 |
| B-023 | fetchUser clears tokens on network/5xx errors; only on 401/403 (auth.tsx:52) | Frontend | low | audit 2026-11-28 |
| B-024 | SubscriptionsTab vs IAPsTab near-copies; one panel and hook family with kind; safety band from preview (PricingPage.tsx:102-1075) | Frontend | low | audit 2026-11-28 |
| B-025 | Refresh rankings does not invalidate keywordRankings (hooks.ts:1336) | Frontend | low | audit 2026-11-28 |
| B-026 | withPaid state leaks across apps into another app's saved preference (KeywordsPage.tsx:76) | Frontend | low | audit 2026-11-28 |
| B-027 | Paid search totals summed with parseFloat across currencies; group by currency, integer minor units (PaidSearchPage.tsx:125) | Frontend | low | audit 2026-11-28 |
| B-028 | Manual price input is uncontrolled and shows the typed value, not the snapped price (PriceGrid.tsx:487) | Frontend | low | audit 2026-11-28 |
| B-029 | Frontend tests for money paths (error-message helper and logout cache reset done with bugs 029/030) | Frontend | low | audit 2026-11-28 |
| B-030 | idea_digest_list returns the owner's idea store to every tenant (mcp/tools/ideas.py:29) | Backend | low | audit 2026-11-28 |
| B-031 | MCP keywords_suggestions/keywords_search lack the 30/min per-user limit of their REST twins (mcp/tools/keywords.py:85/106) | Backend | low | audit 2026-11-28 |
| B-032 | Prices stored as float; use Numeric/Decimal (models/subscription.py:75, iap.py:52) | Backend | low | audit 2026-11-28 |
| B-035 | MCP subscription/IAP apply duplicates REST apply (mcp/tools/pricing.py:1038, :1985); one shared service | Backend | low | audit 2026-11-28 |
| B-036 | 72 MCP tool sites call _get_asc_client_for_app instead of resolve_asc_client (mcp/tools/metadata.py:116 etc.) | Backend | low | audit 2026-11-28 |
| B-039 | ASC 429 backoff and throttle are per client instance; module-level registry by key_id (asc/client.py:107/240) | Backend | low | audit 2026-11-28 |
| B-040 | ratelimit _buckets never evicted (core/ratelimit.py:30) | Backend | low | audit 2026-11-28 |
| B-041 | services/reviews/serialize.py unused while REST and MCP keep their own serializers | Backend | low | audit 2026-11-28 |
| B-042 | growth_router included twice under /apps (api/v1/__init__.py:48/52) | Backend | low | audit 2026-11-28 |
| B-043 | PricePointCache.clear has no caller; delete (price_point_cache.py:269) | Backend | low | audit 2026-11-28 |
| B-044 | MCP auth writes last_used_at on every call; update only when older than ~5 min (mcp/auth.py:38) | Backend | low | audit 2026-11-28 |
| B-045 | Backend dependency scan skipped: pip-audit not installed (uv.lock bc72256) | Backend | low | audit 2026-11-28 |
| B-046 | Ads report parsing, check against a real response during the move to Apple's Platform API (v5 ends 2027-01-26): field names (`installs`, `newDownloads`, `conversionRate`), `searchTermType`, time zone `UTC` vs `ORTZ`, and the single page of 1000 rows (`asa/reports.py`, `asa/sync.py`) | Backend | medium | bug 005 review 2026-12-22; unverified, no Ads credential linked |
| B-047 | Store accepted subscription prices locally after an apply, so a second apply to a new territory needs no sync. A changed price starts on the next Pacific day, so it is not in effect at once | Backend | low | bug 049 review 2026-12-22 |
| B-048 | Consent text of `pricing_apply_subscription_prices` (mcp/consent.py) does not say that a free trial can delete and replace live offers; do with spec 022 | Backend | low | bug 076 review 2026-12-22 |
| B-049 | Metadata editor: warn before a locale switch, or a new version after a sync, discards unsaved text | Frontend | medium | bug 051 review 2026-12-22 |
| B-050 | Metadata editor: a second field saved on a new locale before the first create is refetched sends another create, which Apple probably rejects (text stays, a retry works) | Frontend | low | bug 051 review 2026-12-22 |
| B-051 | Clone preview counts RevenueCat entitlements and packages by store id, the swap matches by product id: the preview can count too many (api/v1/clone.py) | Backend | low | bug 062 review 2026-12-23 |
| B-052 | Rank refresh lists every live storefront in `territories`, also those its limit of 10 cut (alphabetical after the US, so GB, JP and FR can be missing); spec 034's rotation should settle the order (listing/service.py) | Backend | low | bug 069 review 2026-12-23 |
| B-053 | Adding a keyword is written twice, in REST and MCP (find or create, duplicate check); merge them in spec 033's importer | Backend | low | bug 069 review 2026-12-23 |
| B-054 | An in-app purchase price apply that times out is reported as failed although Apple may have applied it; say so and suggest a sync (api/v1/pricing.py, mcp/tools/pricing.py) | Backend | low | bug 071 review 2026-12-23 |
| B-055 | Deleting a key while a sync runs: on SQLite the sync can still insert an app with the deleted key's id; an app synced between the count and the delete goes without being counted. Lock the key row (api/v1/credentials.py, services/asc/apps.py) | Backend | low | bug 083 review 2026-12-23 |
| B-056 | Apple marks the text requests for in-app purchases and subscriptions deprecated since API 4.4.1 (list, create, update); move to the `inAppPurchaseVersions` / `subscriptionVersions` lists and the `/v2` writes. No removal date seen; the new lists do not offer `state` (services/asc/pricing.py) | Backend | low | bug 096 review 2026-12-23 |
| B-057 | `list_offerings` returns embedded RevenueCat packages without following their own next page, so a large offering can look short in REST and MCP; swaps and clones are not affected (services/revenuecat/client.py) | Backend | low | bug 096 review 2026-12-23 |
| B-058 | The coverage label "Keywords" also shows when the words of a phrase are split over name and subtitle; a label such as "Combined" would be clearer (KeywordCoverageBadge.tsx, KeywordCoverageDots.tsx, ListingOptimizer.tsx) | Frontend | low | bug 097 review 2026-12-23 |
| B-059 | A clone retry does not reload the subscription and in-app purchase lists, although it can create or archive a product (`useRetryCloneOperation` in lib/hooks.ts) | Frontend | low | bug 104 review 2026-12-23 |
| B-060 | Deleting an Apple Ads key while its sync runs gives a bare 500 on SQLite ("database is locked" after about 5 s); answer 409 with a clear text (api/v1/asa.py, mcp/tools/asa.py) | Backend | low | bug 108 review 2026-12-23 |
| B-061 | The availability page does not reload after a failed save, so a country that was turned on although its answer was lost still shows as off (`useUpdateAppAvailability` in lib/hooks.ts) | Frontend | low | bug 110 review 2026-12-23 |
| B-062 | An availability answer with an unexpected shape (`data: null`) raises a raw Python error instead of the fixed 502 (services/asc/availability.py `get_app_availability`) | Backend | low | bug 110 review 2026-12-23 |
| B-063 | The RevenueCat page is not keyed by app: an attach or edit dialog left open while going back to another app sends the old entitlement id under the new app (pages/RevenueCatEntitlementsPage.tsx, from reading) | Frontend | low | bug 112 review 2026-12-23 |
| B-064 | After a review reply the page says "live", although Apple can still report `PENDING_PUBLISH` and needs some time (`useCreateReply`, `useUpdateReply` in lib/hooks.ts) | Frontend | low | bug 113 review 2026-12-23 |
| B-065 | `services/reviews/serialize.py` is an unused third copy of the review serializer; keep one for REST and MCP | Backend | low | bug 113 review 2026-12-23 |
| B-066 | A RevenueCat-only retry does not check who made the new product, so an operation from before bug 123 can point RevenueCat to a foreign one (`_retry_revenuecat_part` in api/v1/clone.py) | Backend | low | bug 123 review 2026-12-23 |
| B-067 | The Apple Ads MCP tools answer someone else's id differently from an unused one, so it can be detected; `asa_list_campaigns` loads all users' campaigns and filters in Python (mcp/tools/asa.py) | Backend | low | bug 125 review 2026-12-23 |
| B-069 | A failed removal of a negative keyword shows nothing (`useRemoveNegativeKeyword` in lib/hooks.ts has no `onError`) | Frontend | low | bug 125 review 2026-12-23 |
| B-070 | A typed name that RevenueCat already has fails on every retry without advice: on a 409 from `create_new_product`, say "rename the other product in RevenueCat, then retry" (services/revenuecat/swap.py). Also trim `CloneRequest.new_name` (schemas/clone.py) | Backend | low | bug 131 review 2026-12-23 |
| B-072 | First real run of the creative assets: `creative_assets_refdata`, then a dry run of `creative_assets_sync` on Refresher's organic CPP. Check the group names, whether art can be placed right after the upload, and whether archived assets are listed (docs/002, asset library) | Backend | high | spec 018 2026-12-23, needs the restored database |
| B-073 | Move the screenshot and preview syncs from `appScreenshotSets` / `appPreviewSets` to the asset library. Apple marks the set resources as deprecated and names no end date | Backend | low | spec 018 2026-12-23 |
| B-074 | Decide which other MCP writes need consent: `clone_retry_operation` (can move live packages and take the old product off sale), the two review screenshot uploads (delete the old one first), `cpp_keywords_set` with apply, `cpp_update` (can hide a live page), `revenuecat_update_offering` (default offering), `pricing_update_subscription` / `pricing_update_iap`, `experiment_update` (traffic share) | Backend | medium | spec 022 review 2026-12-23, needs a decision |
| B-075 | Rank refresh pace: up to about 12 searches a second for 250 searches, while only 70 searches 3.5 s apart are proven safe. Watch the first real refresh; slow down if Apple refuses | Backend | medium | spec 034 review 2026-12-23 |
| B-076 | An analytics sync downloads the whole window (30 days by default) again on every run. Remember the instances already stored and skip them | Backend | low | spec 027 review 2026-12-23 |
| B-077 | Analytics sync, two rare cases: a second sync of the same app at the same time can write older numbers last (no lock per app), and a corrupt gzip file without a checksum ends the sync with a server error | Backend | low | bug 141 review 2026-12-23 |
| B-078 | Give FastAPI a lower bound in `pyproject.toml` (tested with 0.135.1): `DbSession` needs `Depends(scope=...)`. Run `uv lock` with it | Backend | low | bug 047 review 2026-12-23 |
| B-079 | Price table, small things: a typed price can keep showing when the nearest price is the one already pending; an import blames missing price tiers for any failed lookup, also a network error | Frontend | low | bug 050 review 2026-12-23 |
| B-080 | `ASAClient.request` sends a POST again after a timeout, so an ad, a creative or negative keywords can be sent twice; the App Store Connect client does not (services/asa/client.py) | Backend | low | bug 061 review 2026-12-23 |
| B-081 | Saving an Apple Ads key: an invalid .p8 gives a bare 500 (`build_client_secret` raises `ValueError`), and an outage of Apple Ads answers 400 instead of 504 (api/v1/asa.py, `create_credential`) | Backend | low | bug 063 review 2026-12-23 |
| B-082 | Subscription clone: a planned price change of a country that already has a price is neither copied nor named; and the price count in the clone dialog comes from the local copy, so it can differ from what is copied (services/asc/clone.py, api/v1/clone.py) | Backend | low | bug 066 2026-12-23 |
| B-083 | Outcomes after a done write that the user is not told: an experiment that was submitted reads as failed if the read after it fails (`submit_experiment_for_review`, services/asc/experiment.py); a custom page that could not be made visible and an availability that could not be set after creating a subscription are only logged | Backend | low | bug 074 review 2026-12-23 |
| B-084 | Long rate limit (bug 075), three leftovers: an Apple Ads sync still asks for every remaining report and an IAP apply for every country without cached price tiers; on the last attempt the text lacks the wait; a change that got a 5xx and then a 429 is reported as refused although it may be live | Backend | low | bug 075 review 2026-12-23 |
| B-085 | A metadata language deleted while a sync is running comes back in the editor until the next sync (services/metadata/snapshot.py) | Backend | low | bug 082 2026-12-23 |
| B-086 | Metadata sync, rest of bug 082: a save in the milliseconds between the read of the rows and the commit can be overwritten on PostgreSQL (lock the rows), two writers adding the same language at once end in a database error, and an older sync that ends last writes back its version and editable fields (services/metadata/snapshot.py, bulk.py) | Backend | low | bug 082 review 2026-12-23 |
| B-087 | In-app purchase clone, two leftovers of bug 087: planned price changes are reported as copied without reading them back, which an apply does (`submit_iap_schedule`); the clone dialog counts prices from the local copy, so it shows "0 prices" for a product that was never synced although they are copied | Backend | low | bug 087 2026-12-23 |
| B-088 | RevenueCat key, two leftovers of bug 089: a key with spaces or non-ASCII characters is accepted when saved and only reported at first use; when RevenueCat cannot be read, the clone preview says that the old product was not found there and the swap will be skipped, although the swap would fail | Backend, Frontend | low | bug 089 review 2026-12-23 |
| B-089 | A keyword with "é" as one sign and one with "e" plus an accent sign count as two: adding a keyword (`POST /apps/{id}/keywords`, `keywords_add`, the import) stores and compares the text as sent, and `KeywordsPage.tsx` and `keywordImport.ts` compare without normalizing. The metadata grid also cuts long promotional texts in the middle of an emoji (`truncate`) | Backend, Frontend | low | bug 098 review 2026-12-23 |
| B-090 | Words that the brainstorm and the idea digest take from app titles are shown and tracked in the folded form ("fussball", "ύπνοσ"), because `ngrams` returns the form for comparing (keyword_intel/tokenize.py) | Backend | low | bug 099 2026-12-23 |
| B-091 | A clone reads the price of a paid introductory offer only from the encoded offer id; if that cannot be read, it reports "missing price on source", although the listing also asks Apple for the price point (`services/asc/clone.py`) | Backend | low | bug 103 review 2026-12-23 |
| B-092 | Two leftovers of the bug 105 review: if a subscription or group vanishes at Apple while its edit dialog is open, the dialog turns into an empty "New …" dialog (`PricingPage.tsx`); "Fix missing locales" keeps the source language of another app, looks empty then and can still be run, creating nothing | Frontend | low | bug 105 review 2026-12-23 |
| B-093 | Two leftovers of the bug 109 review: a price apply that still runs while its product is deleted saves a version afterwards (`services/pricing/versions.py`); after SQLite reuses an id, the clone window can show the old product's "Not finished" clone on the new product, because `cloneOperation.ts` matches on `source_local_id` (a retry is refused) | Backend, Frontend | low | bug 109 review 2026-12-23 |
| B-094 | Two leftovers of the bug 111 review on the Paid Search page: a blocked term stays among the suggestions until its spend is older than 30 days, with no sign that it is blocked, and can be sent again; archived campaigns and ad groups can be chosen in "Add negative" and on the Negatives tab | Backend, Frontend | low | bug 111 review 2026-12-23 |
| B-095 | `POST /v1/subscriptionAvailabilities` and its reads are deprecated since App Store Connect API 4.4 in favour of `subscriptionPlanAvailabilities`. Look at a real response first: what the old call does to the monthly plan, whether the new one takes an empty country list, and whether a plan that is off sale keeps its entry in `planAvailabilities` (without it a retry stays at "could not read" and the operation `partial`) (`services/asc/pricing.py`, clone archive) | Backend | medium | bug 119, 2026-12-23 |
| B-096 | After a clone whose only failed step is the archive, the RevenueCat warning says "the new product is incomplete in App Store Connect", which is not true (`RC_SWAP_GATED_WARNING`, `api/v1/clone.py`) | Backend | low | bug 119 review 2026-12-23 |
| B-097 | The MCP Apple Ads tools answer "Campaign not found" for an unused id and "ASA credential not found" for another user's, so a caller can tell that the id exists. Bug 125 closed this for REST only (`mcp/tools/asa.py`) | Backend | low | bug 126 review 2026-12-23 |
| B-098 | Names for screen readers: the close button of every dialog except the confirm dialog has none (set a default in the theme), and "Archive offering" and "Package" repeat on each offering of the RevenueCat page | Frontend | low | bug 128 review 2026-12-23 |
| B-099 | Finishing a subscription swap by hand: the refusal after Apple's approval (`APPROVED_CLONE_NOT_RERUN_DETAIL`, `api/v1/clone.py`) does not say that a clone with every copy option off still runs the archive and RevenueCat, and the MCP swap tools have no copy options at all | Backend | medium | bug 152 review 2026-12-23 |
| B-100 | RevenueCat settings: if the answer to a disconnect is lost, the page keeps saying "Connected" (`useDeleteRevenueCatCredential` does not reload the connection on an error) | Frontend | low | bug 161 review 2026-12-24 |
| B-101 | RevenueCat settings: after the project was changed elsewhere (an agent or another tab), the old project's lists show until the reload on opening the page ends, and stay if it fails; a correct app can then be marked as not in the project | Frontend | low | bug 161 review 2026-12-24 |
| B-102 | Connecting RevenueCat with a new key does not trim spaces or turn an empty app id into none, unlike an update (`RevenueCatCredentialCreate`, MCP `revenuecat_set_credential`); an app id with a stray space is reported as not in the project | Backend | low | bug 161 review 2026-12-24 |
| B-103 | `test_relationship_loading.py` fails now and then with "UNIQUE constraint failed: territories.code": the fixture makes up a three-character country code, and two can be the same. Use a counter or a longer code | Backend | low | bug 161 test run 2026-12-24 |
| B-104 | A price tier sync through a subscription without monthly prices can replace lists filtered for the upfront plan (bug 120) with lists that also hold monthly points; Apple should refuse such a point, not verified | Backend | low | bug 164 review 2026-12-24 |
