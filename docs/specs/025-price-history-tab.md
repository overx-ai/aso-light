---
id: 025
title: "Price history tab on the Pricing page"
status: approved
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

# 025 - Price history tab on the Pricing page

> **TL;DR** — Will add a read-only History view to Pricing that lists recorded price versions and shows one version's per-territory prices. The backend already serves `GET /apps/{id}/price-versions` and `/{version_id}`; nothing reads them. No restore — that needs an apply design and is out of scope.

## Requirements

- A History entry on the Pricing page for the selected product: versions newest first (date, source, territory count).
- Selecting a version shows its territory/price table, with the change against the previous version.
- Loading, empty and error states (error state via the shared pattern on the page).

## Architecture

Two TanStack Query hooks in `src/lib/hooks.ts` (`usePriceVersions`, `usePriceVersion`), types in `src/types/index.ts`, one component `src/components/pricing/PriceHistory.tsx` using `mantine-datatable`, mounted from `PricingPage.tsx`. No backend change.

## Edge Cases & Risks

| Risk | Handling |
|------|----------|
| Version payload shape differs between subscription and IAP | read the response schema in `backend/app/schemas/` first; one table component for both |
| Large version (175 territories) | client-side table, no pagination needed |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|----|-------------|-------|------------|--------|-------|
| T1 | Hooks and types for price versions | dev | - | pending | frontend/src/lib/hooks.ts, frontend/src/types/index.ts |
| T2 | `PriceHistory` component and mount point | dev | T1 | pending | frontend/src/components/pricing/PriceHistory.tsx, frontend/src/pages/PricingPage.tsx |

## Acceptance Criteria

- [ ] A product with two recorded versions shows both, newest first
- [ ] Selecting a version shows per-territory prices and the delta to the previous one
- [ ] `tsc --noEmit` and `npm test` pass
