---
id: 028
title: "One pricing apply service behind REST and MCP"
status: draft
priority: p2
created: 2026-12-02
updated: 2026-12-02
repo: aso-light
source: review 2026-12-02
release:
story:
depends_on: []
conflicts_with: []
tasks: []
---

# 028 - One pricing apply service behind REST and MCP

> **TL;DR** — Draft, not scheduled. Subscription and IAP price apply are implemented twice: `app/api/v1/pricing.py` (3215 lines) and `app/mcp/tools/pricing.py` (2338 lines, importing about 19 private helpers from the router). Proposal: move both flows into `app/services/pricing/` so every fix lands once. Owner must approve: it rewrites the money path.

## Requirements

- `SubscriptionPriceApplyService` and `IAPPriceApplyService` own preview → safety band → apply → version record.
- REST routes and MCP tools become thin adapters; no private-helper imports from the router.
- Behaviour unchanged, proven by the existing suites.

## Architecture

Do it after bugs 043, 044 and 049 land, so their regression tests pin the behaviour being moved. One flow per PR-sized step: subscription first, then IAP.

## Edge Cases & Risks

| Risk | Handling |
|------|----------|
| Silent behaviour drift in the money path | move code without editing it; existing tests plus the new regression tests must pass unchanged |
| Large diff | two steps, each independently shippable |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|----|-------------|-------|------------|--------|-------|
| T1 | Extract subscription apply | dev | - | pending | backend/app/services/pricing/apply_subscription.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py |
| T2 | Extract IAP apply | dev | T1 | pending | backend/app/services/pricing/apply_iap.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py |

## Acceptance Criteria

- [ ] `app/mcp/tools/pricing.py` imports nothing private from `app/api/v1/pricing.py`
- [ ] Full suite passes with no test edited
