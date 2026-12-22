---
id: 005
title: "ASA sync: every re-sync duplicates metric rows, because a NULL storefront never conflicts"
status: open
severity: high
priority: p1
created: 2026-09-29
updated: 2026-12-22
source: tick
repo: aso-light
files: backend/app/services/asa/sync.py, backend/app/models/asa.py, backend/alembic/versions/
---

# BUG 005 - ASA metric re-sync duplicates NULL-storefront rows

> **TL;DR** — `ASAMetricDaily`'s upsert conflicts on `(dim_kind, dim_id, date, storefront)`,
> but every row stores `storefront = NULL`, and NULL never equals NULL in a unique index. The
> upsert therefore degrades to an INSERT, and each sync multiplies impressions, taps, installs and
> spend in the rollups. The reproduction has been committed (red) since d6850ab.

## Symptom

`backend/tests/test_asa_metric_upsert_dedupe.py::test_resync_does_not_duplicate_null_storefront_rows`
fails on `main` (b353bb8), and has since d6850ab (2026-08-27):

```
AssertionError: re-sync duplicated the grain: 2 rows for one (dim_kind, dim_id, date) -- every sync inflates the rollups
```

**Repro (expected → actual):** run `_upsert_metrics` twice with the same campaign-day row, which
has no `countryOrRegion` (so `storefront = None`). Expected: 1 row with spend 25.50. Actual: 2 rows,
and the `func.sum` rollups double.

It hits every metric row: `reports._selector` sends no `groupBy`, so Apple never returns
`countryOrRegion`.

## Root cause

`_upsert_metrics` (`backend/app/services/asa/sync.py:122-147`) uses
`on_conflict_do_update(index_elements=["dim_kind", "dim_id", "date", "storefront"])`. The unique
constraint on `ASAMetricDaily` (`backend/app/models/asa.py`, around line 351) includes the nullable
`storefront`. SQLite and PostgreSQL both treat NULLs as distinct in a unique index, so two
NULL-storefront rows at the same grain never conflict.

The missing conflict also hid a second fault. Apple's search-term report has one row per keyword that matched a
term, while `asa_search_terms` has one row per term text and ad group. Those rows share a grain; they used to be
inserted side by side, and a working upsert alone would have kept only the last keyword's figures.

## Fix

- `storefront` stays nullable (NULL means "not split by storefront"). The unique constraint is now a unique index
  on `(dim_kind, dim_id, date, coalesce(storefront, ''))`. `ASA_METRIC_GRAIN` in `models/asa.py` defines it once,
  for the index and for the `ON CONFLICT` target.
- Migration `b5e2c8d4f6a1` deletes the existing duplicates (keeps the highest id, the latest sync), then swaps the
  constraint for the index. It has a downgrade.
- `run_sync` sums the search-term rows of one report that share a grain (`_merge_same_grain`) and recomputes the
  ratios, before one upsert per ad group.

"Cannot affect row a second time" on PostgreSQL cannot happen: campaign, ad-group and keyword reports have one row
per entity (no `groupBy`, one page) with one entry per day, and search-term rows are merged first.

**After deploy:** the migration cannot tell old per-keyword search-term rows from re-sync copies, so it keeps one
of them. A sync with `full_backfill` rewrites the last 90 days with the correct sums; older days stay as they are.

## Regression test

- `test_asa_metric_upsert_dedupe.py`: the original reproduction.
- `test_database_bootstrap.py::test_metric_grain_migration_keeps_the_newest_of_each_null_storefront_grain`:
  upgrade and downgrade on seeded duplicates; distinct storefronts untouched.
- `test_asa_search_term_metrics.py`: a term matched by two keywords is summed and stays one row after a re-sync.
