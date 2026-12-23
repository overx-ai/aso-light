---
id: 147
title: "Apple Ads ids can outgrow PostgreSQL's integer"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 127
repo: aso-light
files: backend/app/models/asa.py, backend/alembic/versions/, backend/tests/test_asa_models.py
release:
---

# BUG 147 - Apple Ads ids can outgrow PostgreSQL's integer

> **TL;DR** — On PostgreSQL an Apple Ads id above 2,147,483,647 cannot be stored, and the sync is then never complete. SQLite, the local database, is not affected.

## Symptom

From reading, not reproduced. Sync a campaign, ad group, keyword or negative keyword with a larger id on PostgreSQL. Expected: it is stored. Actual: the driver refuses the value.

## Root cause

`asa_org_id`, `asa_campaign_id`, `asa_ad_group_id`, `asa_keyword_id` and `asa_negative_keyword_id` are `Mapped[int]`, a 32-bit `INTEGER` on PostgreSQL. To confirm first: Apple documents these ids as `int64`.

## Fix

`BigInteger` for every column that holds an id from Apple Ads, with a migration for PostgreSQL. SQLite needs no change: its integers have 64 bits.

## Regression test

The columns compile to `BIGINT` on the PostgreSQL dialect.
