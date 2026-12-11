---
id: 031
title: "Google Play store listing"
status: approved
priority: p1
created: 2026-12-11
updated: 2026-12-11
repo: aso-light
source: owner request 2026-12-11
release:
story:
depends_on: []
conflicts_with: []
tasks: []
---

# 031 - Google Play store listing

> **TL;DR** — Will edit, AI-translate and publish Play titles, descriptions and images per locale, several locales in one commit. Publishing sends changes to Google review unless the user holds them. Needs spec 029.

## Requirements

- Read and edit title (30), short description (80), full description (4000) and video URL per locale; add a locale.
- List images; replace a set per locale and image type.
- AI translation is suggestion-only, under the same 500-call monthly cap.
- MCP: `play_listing_get`, `play_listing_translate`, `play_listing_update`, `play_images_list`, `play_images_replace` (both writes in `DESTRUCTIVE`, both reads in `READ_ONLY`).
- Add the page to the sidebar under each Play app (deferred from 029).

## Architecture

- **Edits**: Google changes listings through an edit (insert, change, commit). `services/play/listing.py` has one `edit_session` context manager that commits on success and deletes on failure.
- One open edit per user, and a new one invalidates the old, so `edit_session` holds a per-service-account lock: a page load must not kill a running publish.
- Commit always sends `changesInReviewBehavior=ERROR_IF_IN_REVIEW`; Google's default cancels a review in progress. `changesNotSentForReview` is the user's "hold" option.
- Upload: `POST /upload/androidpublisher/v3/applications/{package}/edits/{id}/listings/{language}/{imageType}`, 15 MB max. Types: `phoneScreenshots`, `sevenInchScreenshots`, `tenInchScreenshots`, `tvScreenshots`, `wearScreenshots`, `icon`, `featureGraphic`, `tvBanner`.
- Translation: `play_title`, `play_short_description`, `play_full_description` join `FieldKind` in `services/metadata/translate.py`, with limits in a separate `PLAY_FIELD_LIMITS`. Adding them to `FIELD_CHAR_LIMITS` would make them valid Apple fields.
- Every publish writes a `play_changes` row first.

## Edge Cases & Risks

| Case | Handling |
|------|----------|
| Live text changed since it was loaded | 409; the save carries the values it was edited from |
| A change fails midway | the edit is deleted, nothing is published |
| A review is already running | Google's error is mapped to a clear message |
| Other pending Play Console changes | the publish dialog says they may be submitted too |
| Replaced images | not restorable from here; UI and consent text say so. Files with a matching `sha256` are skipped |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|----|-------------|-------|------------|--------|-------|
| T1 | Edit session, listing and image service | dev | - | pending | backend/app/services/play/listing.py, backend/app/schemas/play_listing.py |
| T2 | Play field kinds in translation | dev | - | pending | backend/app/services/metadata/translate.py |
| T3 | REST and MCP | dev | T1, T2 | pending | backend/app/api/v1/play/listing.py, backend/app/mcp/tools/play_listing.py, backend/app/mcp/consent.py |
| T4 | Listing page | dev | T3 | pending | frontend/src/pages/PlayListingPage.tsx, frontend/src/lib/play-hooks.ts, frontend/src/App.tsx, frontend/src/components/Layout.tsx, frontend/src/components/AppNavItem.tsx |
| T5 | Tests | test-writer | T3 | pending | backend/tests/test_play_listing.py |

## Acceptance Criteria

- [ ] Several locales publish in one commit
- [ ] A failed change deletes its edit and commits nothing
- [ ] Changed live text returns 409
- [ ] Play field kinds are rejected by the Apple metadata editor
- [ ] On a real app, a held change appears in Play Console unsent
- [ ] All tests passing, code review clean
