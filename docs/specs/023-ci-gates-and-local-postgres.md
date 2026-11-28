---
id: 023
title: "CI gates, migration check and local Postgres hardening"
status: approved
priority: p2
created: 2026-11-28
updated: 2026-11-28
repo: aso-light
source: audit 2026-11-28
release:
story:
depends_on: []
conflicts_with: []
tasks: []
---

# 023 - CI gates, migration check and local Postgres hardening

> **TL;DR** — CI runs no lint, never checks Alembic against Postgres, and the frontend ships 5 high-severity npm advisories; local docker-compose publishes Postgres on all interfaces with a password from a public repo. Add lint and migration gates to CI, bump the vulnerable packages, and bind Postgres to loopback.

## Requirements
- Backend CI job runs `uv run ruff check .` and `uv run ruff format --check .`; frontend job runs `npm run lint`.
- A postgres:16 service step runs `uv run alembic upgrade head` then `uv run alembic check`.
- npm audit --omit=dev in frontend shows no high: bump axios, form-data, lodash (via recharts), react-router, react-router-dom (review found the vulnerable surface unreachable, still bump).
- docker-compose binds `127.0.0.1:5432:5432`, reads `${POSTGRES_PASSWORD:-aso_dev}` and has a `pg_isready` healthcheck.

## Architecture
Edits to .github/workflows/ci.yml, docker-compose.yml, frontend/package.json + lockfile, and a ruff section in backend/pyproject.toml so the gate matches local runs.

## Edge Cases & Risks
| Case | Impact | Mitigation | Source |
|------|--------|------------|--------|
| First ruff run fails on existing code | Red CI | Run ruff --fix once in the same change | audit |
| A dependency bump breaks the router API | Frontend breaks | vitest + build in the same CI run | audit |

## Tasks
| ID | Description | Agent | Depends On | Status | Files |
|----|-------------|-------|------------|--------|-------|
| T1 | Ruff config and lint steps in CI (backend + frontend) | dev | - | pending | .github/workflows/ci.yml, backend/pyproject.toml |
| T2 | Postgres service step: alembic upgrade head + alembic check | dev | - | pending | .github/workflows/ci.yml |
| T3 | Bump vulnerable frontend dependencies | dev | - | pending | frontend/package.json, frontend/package-lock.json |
| T4 | Loopback bind, env password and healthcheck for local Postgres | dev | - | pending | docker-compose.yml |

## Acceptance Criteria
- [ ] CI fails on a lint error and on a model change with no migration
- [ ] npm audit --omit=dev reports no high
- [ ] Postgres is not reachable from another host on the network
