---
id: 024
title: "Real health check, timestamped logs, DB pre-ping and LLM client timeouts"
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

# 024 - Real health check, timestamped logs, DB pre-ping and LLM client timeouts

> **TL;DR** — Will make `/health` check the database, put timestamps in log lines, enable `pool_pre_ping`, give the three Anthropic clients an explicit timeout, and move the hardcoded `claude-haiku-4-5-20251001` id into settings. Small backend hardening; nothing for the owner to do.

## Requirements

- `/health` runs `SELECT 1` and returns 503 with a fixed body when the DB is unreachable.
- Log format carries a timestamp.
- The engine uses `pool_pre_ping=True`.
- Every `AsyncAnthropic(...)` is built with one shared timeout constant.
- One `ANTHROPIC_MODEL` setting replaces the three hardcoded model ids.

## Architecture

All in existing files: `app/main.py` (health, log format), `app/db/session.py` (engine), `app/core/config.py` (`ANTHROPIC_MODEL`, `ANTHROPIC_TIMEOUT_SECONDS`), and the three call sites. No new module, no error-tracking vendor (add one when the app is hosted).

## Edge Cases & Risks

| Risk | Handling |
|------|----------|
| `/health` leaks DB error text | fixed body `{"status": "degraded"}`; the cause goes to the log |
| Timeout too short for long translations | default 60s, overridable by env |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|----|-------------|-------|------------|--------|-------|
| T1 | Health check with DB probe, timestamped log format | dev | - | pending | backend/app/main.py, backend/tests/test_health.py |
| T2 | `pool_pre_ping` on the engine | dev | - | pending | backend/app/db/session.py |
| T3 | `ANTHROPIC_MODEL` + timeout settings used by all three clients | dev | - | pending | backend/app/core/config.py, backend/app/services/metadata/translate.py, backend/app/services/reviews/themes.py, backend/app/services/reviews/draft.py |

## Acceptance Criteria

- [ ] `/health` returns 503 when the DB probe fails, 200 otherwise
- [ ] `grep -rn claude-haiku-4-5 backend/app` finds only `config.py`
- [ ] every `AsyncAnthropic(` call passes `timeout=`
