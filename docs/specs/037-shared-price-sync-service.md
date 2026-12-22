---
id: 037
title: "One price sync service behind REST, MCP and the daily job"
status: approved
priority: p1
created: 2026-12-22
updated: 2026-12-22
repo: aso-light
source: owner decision 2026-12-22
release:
story:
depends_on: []
conflicts_with: []
tasks: []
---

# 037 - One price sync service behind REST, MCP and the daily job

> **TL;DR** — Will move the "sync prices from Apple" code, written twice today, into one service with unchanged behaviour. The daily sync job (spec 027) needs it, and it is the low-risk first step before spec 028. Nothing to do.

## Requirements

- One service function each for subscription prices and IAP prices: read from Apple, upsert the local rows, return the count.
- REST routes and MCP tools keep their paths, names, arguments, responses and error texts.
- Callable without a request or an MCP context, so `app/jobs/daily_sync.py` can use it.
- It only reads from Apple. It never writes a price there.

## Architecture

- `app/services/pricing/sync.py` exists since bug 044, with `sync_iap_prices(session, client, iap)` and `get_territory_map`. What is left: `sync_subscription_prices(session, client, subscription)`, and the IAP `GET` price routes (REST and MCP), which still have their own upsert loop ([bug 073](../bugs/073-iap-price-read-caches-scheduled-prices.md)).
- Both share one private upsert helper. The subscription loop is still written twice, in `api/v1/pricing.py` and `mcp/tools/pricing.py`.
- Callers keep ownership checks, the ASC client and error mapping (`asc_http_exception` in REST, `ToolError` in MCP). The service lets `ASCAPIError` through.
- **Not in scope:** price-point (tier) sync, which already lives in `PricePointCache`, and price apply (spec 028).

## Edge Cases & Risks

| Case | Impact | Mitigation | Source |
|------|--------|------------|--------|
| Apple read fails midway | Partial prices stored | Fetch everything before the first write, as today | current code |
| Bugs 044 and 067 change nearby code | Merge conflicts, or a lost fix | Move the code as it stands on the base branch; do not fix bugs in the move | open bugs |
| Tests patch names in the old modules | Tests pass without testing the new path | Re-point the patches in `test_iap_price_read_failures.py`; change no assertion | tests |
| Decimal turned into float | Wrong money values | Pass values through untouched | CLAUDE.md |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|----|-------------|-------|------------|--------|-------|
| T1 | Service with the shared upsert; REST and MCP call it | dev | - | pending | backend/app/services/pricing/sync.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py |
| T2 | Test the service directly: insert, update, unknown territory, failed read stores nothing | test-writer | T1 | pending | backend/tests/test_price_sync_service.py, backend/tests/test_iap_price_read_failures.py |

## Acceptance Criteria

- [ ] The upsert loop exists once
- [ ] The service runs in a test with no FastAPI request and no MCP context
- [ ] A failed Apple read leaves the stored prices unchanged
- [ ] No existing assertion is edited
- [ ] All tests passing
- [ ] Code review clean
