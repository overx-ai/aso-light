# ASO-Light

App Store Optimization SaaS — web-based alternative to aso.dev. Focuses on price management across locales and keyword analysis.

## Tech Stack

- **Backend**: FastAPI (Python 3.12+), SQLAlchemy 2.0 async, Alembic, pydantic-settings, uv
- **Database**: SQLite (dev via `sqlite+aiosqlite`) / PostgreSQL (prod via `asyncpg`)
- **Auth**: JWT HS256 (python-jose), bcrypt direct (NOT passlib — version conflict), Fernet for .p8 key encryption
- **ASC API auth**: ES256 JWT via PyJWT — NOT python-jose (different signing interface needed)
- **HTTP client**: httpx (async)
- **Exchange rates**: rate-cache-api at `api.overx.ai` (166 currencies, no auth, hourly cache)
- **Frontend**: React 19 + TypeScript, Vite, Mantine v8, TanStack Query v5, react-router-dom v7, mantine-datatable, @mantine/charts
- **Package managers**: `uv` (backend), `npm` (frontend)

## Critical Conventions

- **Python imports**: always absolute (`from app.core.config import settings`, never `from .config import settings`)
- **Price math**: use `Decimal` throughout — never `float` for monetary calculations
- **SQLAlchemy**: use `select()` + `session.execute()` style only — never legacy `.query()`
- **ASC ownership**: always verify `app.credential_id → credential.user_id == current_user_id` before any ASC operation
- **Error messages**: never expose raw Python errors to API responses; use `HTTPException`. Signal local guard failures with a dedicated exception type (`ASCRequestInvalidError`, `IAPScheduleUnsyncedError`, `ChildResourceNotFoundError` in `app/services/asc/errors.py`) — **never a bare `ValueError`**: `json.JSONDecodeError` is a `ValueError`, so a caller catching it around any JSON-parsing service call turns a malformed upstream body into a confident 4xx whose detail is a raw Python message
- **ASC errors in REST routes**: `raise asc_http_exception(exc)` from `app/api/v1/_deps.py` — never forward Apple's status (an Apple 401 would log the user out); 401/403 → 502 "add a new key", network → 504 with a fixed detail. MCP and services share the text via `asc_error_detail(exc)` (`app/services/asc/errors.py`; `ASCNetworkError`'s own message is already the fixed text, its cause is on `.cause` and logged in `client.py`); `UPSTREAM_HTTP_EXCEPTIONS` (`_deps.py`) maps every ASC, Apple Ads, RevenueCat, Play or iTunes error that a route (`main.py`) or an MCP tool (`AscErrorMiddleware`) didn't catch, so catch one only to add something
- **Model style**: SQLAlchemy 2.0 mapped_column with `Mapped[type]` annotations
- **Relationships are `lazy="raise_on_sql"`** (`LAZY_RAISE` in `app/db/base.py`): reading an unloaded relationship that would need SQL raises, so opt in per query with `selectinload()`; a many-to-one already in the session resolves from the identity map. Delete cascades still work: the unit of work loads child collections despite the raise
- **FastAPI**: `redirect_slashes=False` — route paths use `""` not `"/"` for root endpoints
- **httpx**: use `aclose()` not `close()` on `AsyncClient`
- **ASC territory codes**: ASC API returns alpha-3 (ARE, USA); our DB uses alpha-2 (AE, US) — use `ALPHA2_TO_ALPHA3` from `app/data/territories.py`
- **Pricing endpoints**: read from DB cache; ASC sync is explicit via `POST .../sync`
- **ASC binary uploads**: use `_put_binary()` (no auth headers) for pre-signed S3 URLs — Apple rejects Bearer tokens on those
- **MCP tool names**: `@mcp.tool(name="module_action")` — **underscores, never dots**. The Anthropic tool-name regex is `^[a-zA-Z0-9_-]{1,64}$`; a dotted name breaks Claude Desktop (Claude Code hides it by rewriting `.`→`_`). Same for the `name=` in `get_tool("…")` test lookups. Enforced by `backend/tests/test_mcp_tool_names.py` (fails on any dotted tool/prompt name). See [docs/007](docs/007-mcp-integration.md#adding-a-new-tool)
- **Scratch code and the dev DB**: a script that imports `app` uses the database of `.env`. In throwaway tests and probes import `tests` first (it switches to a temporary DB), or set `DATABASE_URL` ([bug 117](docs/bugs/117-a-scratch-test-wiped-the-dev-database.md))

## Best Practices

- Encrypt `.p8` keys at rest with Fernet; decrypt in memory only for the duration of an API call
- Use `PriceCalculator` ABC when adding new index types — never add ad-hoc calculation logic in routes
- Use `IndexFetcher` ABC when adding new economic data sources
- Use `apply_currency_rounding()` for local-currency rounding — never hardcode `.99` for non-USD currencies
- Add new currency profiles in `currency_rounding.py` when supporting new currencies with special rounding
- Use `_get_all_pages()` from `ASCClient` for any paginated ASC endpoint
- Frontend API calls always go through TanStack Query hooks in `src/lib/hooks.ts`

## Workflows

- **Start dev**: `make dev` (starts backend on :8002, frontend on :5173)
- **DB init**: migration-first in all environments — app startup runs Alembic `upgrade head` before seeding; `make db-up && make migrate` is the explicit preflight path
- **Run backend alone**: `cd backend && uv run uvicorn app.main:app --reload --port 8002`
- **Run frontend alone**: `cd frontend && npm run dev`
- **Generate Fernet key**: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`

## Architecture Decisions

- `bcrypt` used directly (not passlib) — passlib has a version conflict with bcrypt 4.x
- `PyJWT` used for ASC tokens, `python-jose` used for app auth — do NOT mix them
- `ProportionalCalculator` base class is shared by PPP/BigMac/Netflix/Spotify/ExchangeRate (all use same formula)
- Exchange rate mode fetches live FX rates from `api.overx.ai` — bypasses EconomicIndex table entirely
- Smart currency rounding uses ±10% flex to find the "nicest" local price near the raw converted value
- `ASCClient.from_credential()` is the only place private keys are decrypted
- `seed_territories()` is idempotent — safe to call on every startup
- **IAP endpoints require ASC API v2**: localizations (the paged `inAppPurchaseLocalizations` list, never `?include=`: Apple caps included records), price schedule (`iapPriceSchedule`), and price points all use `/v2/inAppPurchases/{id}/...`; create/update mutations still use v1 top-level resources
- **ASC rate limiter**: 150ms min interval between requests, global backoff on 429, max 6 retries
- **Price point cache**: filesystem-based under `backend/.cache/price_points/`, not DB — per-territory JSON files
- **Price safety limits**: ±50% — skip territory if price change exceeds this threshold in either direction (constant `SAFETY_BAND_PCT` in `backend/app/api/v1/pricing.py`)
- **MCP server**: mounted at `/mcp` on the FastAPI app, exposes 221 tools across all REST domains via `fastmcp`, each carrying a `readOnlyHint`/`destructiveHint` annotation from the allowlists in `backend/app/mcp/consent.py` (unclassified = keeps prompting). Auth uses Personal Access Tokens (`aso_pat_…`, sha256-hashed at rest, model in `backend/app/models/personal_access_token.py`, routes under `/api/v1/auth/tokens`). Tool modules live in `backend/app/mcp/tools/` and call service classes directly (no HTTP hop). App-scope is enforced by `app.mcp.context.resolve_app` mirroring `_get_verified_app`.
- **Google Play**: Play apps are `apps` rows with `play_credential_id` set and `credential_id`/`asc_app_id` NULL, so Apple ownership checks refuse them. Use `_get_verified_play_app`, `PlayClient` and `play_http_exception` on Play paths; never read `App` without one of the two ownership checks. Google's token URL is a constant, never the uploaded key's `token_uri`. Details in `docs/022-google-play.md`.
- **Product swap**: the existing clone subsystem (`POST /apps/{id}/subscriptions/{sub_id}/clone` with `auto_archive=True, swap_revenuecat=True`) IS the swap. The MCP `swap_subscription_product` / `swap_iap` tools wrap it and additionally return an `ios_checklist` tailored to whether RC is wired, whether RC swap succeeded, and which path the iOS app is on. iOS-side guidance lives in `docs/006-product-swap-ios-integration.md`.
- **Product Page Optimization (PPO)**: App Store Version Experiments A/B testing. `ASCExperimentService` (`backend/app/services/asc/experiment.py`) mirrors CPP; `experiment_*` MCP tools (underscored — the Anthropic tool-name regex rejects dots) + `/apps/{id}/experiments…` REST + `frontend/src/pages/Experiments.tsx`. **API version split:** experiment CRUD is `/v2` (via `base_v2`), treatments + treatment localizations are `/v1`. Screenshot upload + `Screenshot`/`ScreenshotSet` schemas are shared with CPP via `app/services/asc/screenshots.py` + `app/schemas/screenshots.py`. **No results via API** — impressions/conversion/confidence are ASC-Analytics-only, so the UI deep-links there; there is no results-reading tool. ≤3 treatments (guarded), one draft experiment per app (Apple 409), delete only before start. Full details in `docs/015-product-page-optimization.md`.

## Project-Specific Rules

- All 202 territories are seeded on startup via `app/data/seed.py` (idempotent)
- Economic indices start empty — call `POST /api/v1/indices/refresh` to populate
- Apple price points are discrete (not arbitrary) — always use `price_point_id` from preview when applying prices
- Cross-localization data is static Python (not DB) — edit `app/services/keywords/cross_localization.py` to update
- Netflix/Spotify indices are seed data — update `app/services/indices/netflix.py` and `spotify.py` quarterly
- `RATE_CACHE_API_URL` defaults to `https://api.overx.ai` — the rate-cache-api from `1B-bots/rate-cache-api`
- Currency rounding profiles are in `app/services/pricing/currency_rounding.py` — update when App Store adds new territories
- **Subscription immutables**: `productId` and `subscriptionPeriod` are immutable in ASC after create — never expose them on update paths (`SubscriptionUpdate` schema enforces this)
- **IAP immutables**: `productId` and `inAppPurchaseType` are immutable in ASC after create — `IAPUpdate` cannot express them. IAP mutations are **v2-only** (`/v2/inAppPurchases/{id}`) but their localizations are still v1 (`/v1/inAppPurchaseLocalizations/{id}`). `family_sharable` is honoured only on `NON_CONSUMABLE`; both create (`IAPCreate`) and update (`_assert_family_sharing_supported`, which reads the immutable locally-mirrored `iap_type`) reject it elsewhere rather than silently dropping it. Apple spells the attribute **`familySharable`** — one `e`, not `familyShareable`; the misspelling is rejected outright as a field name on reads and silently ignored on writes.
- **A never-priced IAP has no `iapPriceSchedule`**: Apple 404s the schedule GET, with a body byte-identical to the one for a nonexistent IAP — do not try to tell them apart from the error text. `list_iap_schedule_entries` probes `get_iap_detail` and returns `[]` if the IAP answers. Every IAP apply re-reads the whole schedule and re-submits untouched territories from that answer, never from the local cache (`refresh_iap_prices_for_apply` in `app/services/pricing/sync.py`). It refuses an empty local cache only when Apple actually holds prices, so a freshly created IAP needs no sync at all: create → preview → apply.
- **Intro offers**: `FREE_TRIAL` rejects `price_point_id`; `PAY_AS_YOU_GO` / `PAY_UP_FRONT` require it; `FREE_TRIAL` and `PAY_UP_FRONT` force `number_of_periods = 1` (validated in `IntroOfferCreate`); `IntroOfferDuration` extends `SubscriptionPeriod` with `THREE_DAYS` and `TWO_WEEKS`
- Submit-for-review is **not** automated — subscription state transitions are done manually in App Store Connect
- **AI translation is suggestion-only**: `AnthropicTranslator` (and any future `AbstractTranslator` impl) returns text for the user to review — the metadata router never auto-applies translations. Per-app monthly soft cap is 500 calls (rolling 30 days, cached); raise via `MetadataTranslationCache` table.
- **Metadata version state machine**: when `editable_version_state == 'READY_FOR_DISTRIBUTION'`, only `promotional_text` is mutable on `appStoreVersionLocalizations`. The `editable_fields` list returned by `GET /apps/{id}/metadata` is the source of truth for the UI.
- Directory sync roots are per user: `SCREENSHOT_SYNC_ROOTS` JSON maps email → folders; unlisted users cannot sync.

## Modes
When I switch to plan mode (shift+tab), you MUST only outline steps and reasoning.
Do NOT execute any tools in plan mode. Wait for me to switch back to act mode before executing.

## See Also

- [docs/000-architecture.md](docs/000-architecture.md) — Full system architecture
- [docs/001-pricing-system.md](docs/001-pricing-system.md) — Pricing system deep dive
- [docs/002-asc-integration.md](docs/002-asc-integration.md) — ASC API integration details
- [docs/003-keyword-analysis.md](docs/003-keyword-analysis.md) — Keyword analysis system
- [docs/004-localization-management.md](docs/004-localization-management.md) — Localization management
- [docs/005-subscription-management.md](docs/005-subscription-management.md) — Subscription / group / intro-offer write paths
- [docs/006-product-swap-ios-integration.md](docs/006-product-swap-ios-integration.md) — Product swap (clone+archive+RC) and what the iOS app must change
- [docs/007-mcp-integration.md](docs/007-mcp-integration.md) — MCP server, PAT lifecycle, tool reference, client config
- [docs/015-product-page-optimization.md](docs/015-product-page-optimization.md) — Product Page Optimization (App Store Version Experiments): CRUD, treatments, screenshot upload, v1/v2 split, results deep-link
- [docs/017-iap-lifecycle-and-price-schedules.md](docs/017-iap-lifecycle-and-price-schedules.md) — IAP write paths, `familySharable`, the never-priced 404 probe, the whole-schedule-replace apply guard
- [docs/022-google-play.md](docs/022-google-play.md) — Google Play credentials, app sync, how Play apps stay out of Apple code

## Code comments

- **A comment is written only when it is essential to understanding intricate logic** — a non-obvious
  algorithm, a workaround and why the obvious way fails, an invariant the code cannot state. If the
  code already says it, the comment is noise and gets deleted.
- **No boilerplate docstrings.** Nothing on getters, setters, DTOs, config, plumbing, or anything the
  signature already says. Never a comment "just in case".
- Comments rot; code does not. A wrong comment is worse than none.
