---
id: 027
title: "Daily unattended sync job"
status: done
priority: p1
created: 2026-12-02
updated: 2026-12-23
repo: aso-light
source: review 2026-12-02
release:
story:
depends_on: [037]
conflicts_with: []
tasks: []
---

# 027 - Daily unattended sync job

> **TL;DR** — One command refreshes prices, analytics, keyword ranks and visibility watches of every App Store app. It runs daily only after you turn it on with `make install-sync`; `make uninstall-sync` turns it off.

## Requirements

- `uv run python -m app.jobs.daily_sync` syncs each credential's apps in sequence, one domain at a time, by calling service-level sync functions. Price sync comes from spec 037.
- Reviews are not synced: the Reviews page reads them live from Apple and no review text is stored.
- A failure in one app or domain is logged and does not stop the rest; the exit code is non-zero if anything failed, including failed searches in the ranking refresh (the `failed` count from bug 068).
- Keyword-ranking and visibility polling keep the existing Apple `/search` pacing — the job never runs those concurrently.
- `ops/ai.overx.aso-sync.plist` runs it daily; paths are placeholders filled by `make install-sync`.
- No emojis in logs; one summary line per app.

## Architecture

`backend/app/jobs/daily_sync.py` composes existing services only (no new sync logic, no HTTP hop). `Makefile` gets `sync-daily` and `install-sync` (sed the repo path into the plist and `launchctl load` it). Follow how `ops/ai.overx.aso-ideas.plist` invokes its job.

## Edge Cases & Risks

| Risk | Handling |
|------|----------|
| A revoked .p8 for one credential | log `asc_error_detail`, continue with the next credential |
| Apple `/search` bursts | sequential, existing pacing; never parallelise ranking/visibility |
| Job overlaps a manual sync | sync functions are already idempotent upserts |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|----|-------------|-------|------------|--------|-------|
| T1 | `daily_sync` job composing the existing sync services, with per-app error isolation | dev | - | done | backend/app/jobs/daily_sync.py, backend/app/jobs/__init__.py, backend/tests/test_daily_sync.py |
| T2 | launchd plist and Makefile targets | ops | T1 | done | ops/ai.overx.aso-sync.plist, Makefile |

## Acceptance Criteria

- [x] With two apps where the first one's price sync raises, the second app is still synced and the exit code is 1
- [x] The plist contains no absolute user path in the repo
- [x] Ranking and visibility calls are awaited one at a time
