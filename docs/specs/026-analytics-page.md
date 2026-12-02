---
id: 026
title: "Analytics page for the ASC Analytics data already synced"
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

# 026 - Analytics page for the ASC Analytics data already synced

> **TL;DR** — Will add an Analytics page showing enrollment status, a sync button, and engagement, downloads and CPP performance from the six existing `/apps/{id}/analytics/*` routes, which today are reachable only over MCP.

## Requirements

- Status card: enrolled or not, last sync; Enroll and Sync buttons.
- Engagement and downloads as time series (`@mantine/charts`), CPP performance as a table.
- Date-range control matching the routes' query parameters.
- Nav entry next to Growth.

## Architecture

`src/pages/AnalyticsPage.tsx`, hooks in `src/lib/hooks.ts`, types in `src/types/index.ts`, route in `App.tsx`, nav link in `components/Layout.tsx`. No backend change. Apple report data lags by days: show the data's last date, never "today".

## Edge Cases & Risks

| Risk | Handling |
|------|----------|
| Not enrolled yet | status card explains enrollment and that the first report takes about a day |
| Empty report windows | empty state, not an error |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|----|-------------|-------|------------|--------|-------|
| T1 | Hooks and types for the six analytics routes | dev | - | pending | frontend/src/lib/hooks.ts, frontend/src/types/index.ts |
| T2 | Analytics page, route and nav link | dev | T1 | pending | frontend/src/pages/AnalyticsPage.tsx, frontend/src/App.tsx, frontend/src/components/Layout.tsx |

## Acceptance Criteria

- [ ] An enrolled app shows engagement and downloads charts and the CPP table
- [ ] A non-enrolled app shows the enroll action and no charts
- [ ] `tsc --noEmit` and `npm test` pass
