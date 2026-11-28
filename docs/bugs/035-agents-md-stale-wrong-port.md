---
id: 035
title: "AGENTS.md is a stale copy of CLAUDE.md with the wrong port"
status: open
priority: p2
created: 2026-11-28
updated: 2026-11-28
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
To do. Suggested: make AGENTS.md a pointer to (or symlink of) CLAUDE.md.

## Regression test
AGENTS.md contains no port or rule that contradicts CLAUDE.md.
