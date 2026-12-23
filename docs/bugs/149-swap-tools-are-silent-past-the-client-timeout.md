---
id: 149
title: "Swap tools are silent for longer than an agent waits"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 058 review
repo: aso-light
files: backend/app/mcp/tools/swap.py, backend/app/mcp/tools/clone.py, backend/app/services/asc/clone.py, backend/tests/test_swap_progress.py
release:
---

# BUG 149 - Swap tools are silent for longer than an agent waits

> **TL;DR** — An agent can give up on a long product swap in the middle, because the tool reports nothing while it works. The operation is then `failed` and can be retried. Until fixed: start large swaps on the Pricing page.

## Symptom

From reading, not reproduced. Swap a subscription with prices and offers in many countries through MCP. Expected: it finishes. Actual: the client aborts after its limit without a sign of life (300 seconds in Claude Code, see [bug 006](006-screenshot-sync-apply-silent-past-client-timeout.md)), and the clone is cancelled.

## Root cause

`swap_subscription_product`, `swap_iap` and `clone_retry_operation` never use `ProgressReporter` (`app/mcp/progress.py`), which bug 006 added for the screenshot sync.

## Fix

Pass a reporter into the cloners and report per country while prices and offers are copied, and per step otherwise.

## Regression test

A swap with several countries reports progress more than once before it ends.
