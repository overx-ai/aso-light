---
id: 035
title: "AGENTS.md is a stale copy of CLAUDE.md with the wrong port"
status: fixed
priority: p2
created: 2026-11-28
updated: 2026-11-29
source: audit
repo: aso-light
files: AGENTS.md
release:
---

# BUG 035 - AGENTS.md is a stale copy of CLAUDE.md with the wrong port

> **TL;DR** — AGENTS.md says the backend runs on :8000 (everything else uses :8002) and lacks the MCP tool-name, ValueError, IAP and PPO rules, so Codex and other AGENTS.md readers start the backend on the wrong port and can write dotted MCP tool names.

## Symptom
An agent following AGENTS.md starts the backend on 8000; the frontend proxy fails.

## Root cause
AGENTS.md:42/44 was copied from an old CLAUDE.md and never updated.

## Fix
AGENTS.md is now a short pointer saying CLAUDE.md is authoritative, plus the backend port (8002) in the same form CLAUDE.md gives it. It no longer carries a copy of the rules, so it has nothing left to go stale. A file rather than a symlink, so it reads the same on every checkout and tool.

## Regression test
No pytest test (doc-only change). The check is `grep -n 8000 AGENTS.md`: before the fix it matched lines 42 and 44; it now matches nothing. AGENTS.md states no rule of its own that could contradict CLAUDE.md.
