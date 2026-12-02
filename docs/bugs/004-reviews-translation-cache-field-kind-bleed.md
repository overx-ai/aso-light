---
id: 004
title: "Reviews module: translation-cache cross-feature bleed via reused field_kind"
status: fixed
severity: critical
priority: p0
created: 2026-08-26
updated: 2026-12-02
source: audit
repo: aso-light
files: backend/app/api/v1/reviews.py, backend/app/mcp/tools/reviews.py, backend/app/services/metadata/translate.py, backend/tests/test_reviews_translate_field_kind.py
---

# BUG 004 - Reviews module: translation-cache cross-feature bleed via reused field_kind

> **TL;DR** — Review translation reused the metadata `"description"` field kind as its cache key, so a review
> body identical to a translated app description was served the cached description (and vice versa).
> Review translations now cache under their own `review_body` kind. Nothing to do.

## Symptom

Review translate (`app/api/v1/reviews.py:305`, `field_kind="description"  # type: ignore`, MCP mirror)
reuses the metadata `"description"` field kind instead of having its own. Same app, review body text
identical to a previously-translated app-description string → the review translate call returns the
cached **metadata description** translation (and vice-versa) — content bleed across features within one
app.

**Repro (expected → actual):** Translate an app's description containing text T to locale L (gets cached
under `field_kind="description"`). Then translate a review body that happens to contain the exact same
text T to the same locale L. Expected: independent translation for the review context. Actual: cache hit
returns the metadata-description translation verbatim.

Combined with BUG 001 (cross-app IDOR), app-B review text could end up persisted under app-A's cache
namespace via the description `field_kind`, though the `app_id` key itself prevents a *direct* cross-tenant
read — the leak axis here is the *content source*, not the app id.

Full analysis: `docs/014-reviews-module-security-findings.md` (finding C4).

## Root cause

No dedicated `field_kind` was ever added for reviews; the review translate path reused the closest existing
one (`"description"`) with a `# type: ignore` rather than extending the `FieldKind` enum.

## Fix

Review translation has its own kind, `REVIEW_BODY_FIELD_KIND = "review_body"` (a `FieldKind` member in
`app/services/metadata/translate.py`), used by `app/api/v1/reviews.py` and `app/mcp/tools/reviews.py`; the
`# type: ignore` is gone. The system prompt says "a customer review" instead of "App Store metadata" for it.

Not as first suggested: `review_body` is **not** in `FIELD_CHAR_LIMITS` — that dict feeds `ALL_FIELDS`, so it
would have become a valid metadata field for validation and bulk edits. It takes `FALLBACK_CHAR_LIMIT` (4000)
like the other non-ASC kinds. `app/models/metadata.py` is untouched: `field_kind` is a free `String(32)`.

Review translations cached before the fix sit under `description` and are not reused — one re-translation
(one billed call) per review. No migration.

## Regression test

`backend/tests/test_reviews_translate_field_kind.py` — REST and MCP: with a cached `description` translation
of the exact review body for the same app and locales, translating the review calls the provider and returns
its text. Before the fix both returned the cached description.
