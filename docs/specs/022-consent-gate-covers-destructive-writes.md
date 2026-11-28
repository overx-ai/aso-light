---
id: 022
title: "Consent gate covers every destructive App Store write"
status: approved
priority: p1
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

# 022 - Consent gate covers every destructive App Store write

> **TL;DR** — Close the remaining consent gaps found by the 2026-11-28 audit: the screenshot and preview sync tools with `apply=True`, `asa_unassign_cpp` and `pricing_update_*_localization` delete or overwrite live assets with no consent, and the frontend's "Apply to all territories" replaces every live intro offer with no confirmation.

## Requirements
- The consent gate is argument-aware: `screenshots_sync`, `cpp_screenshots_sync`, `experiment_screenshots_sync`, `previews_sync`, `cpp_previews_sync` and `experiment_previews_sync` are gated when `apply=True` (they replace changed slots and delete extra live assets).
- `asa_unassign_cpp` and `pricing_update_subscription_localization` / `pricing_update_iap_localization` are registered as DESTRUCTIVE, like `metadata_update_locale`.
- The consent tripwire test (test_consent.py:207) includes the verb `sync`.
- IntroOffersModal's "Apply to all territories" opens a confirm modal naming the territory count and that existing offers will be replaced.

## Architecture
Extend app/mcp/consent.py so a tool can declare a predicate over its arguments (gate only when it returns true); register the sync tools with `lambda a: a.get('apply')`. Frontend: one Mantine confirm modal in IntroOffersModal.tsx before handleBulkApply.

## Edge Cases & Risks
| Case | Impact | Mitigation | Source |
|------|--------|------------|--------|
| An agent relies on ungated apply=True in an automation | Automation now pauses for consent | Consent prompt names the tool and the asset counts it will delete | audit |
| Dry-run (apply=False) accidentally gated | Extra prompts | Predicate tested both ways | audit |

## Tasks
| ID | Description | Agent | Depends On | Status | Files |
|----|-------------|-------|------------|--------|-------|
| T1 | Argument-aware consent predicates; register the six sync tools (apply=True) | dev | - | pending | backend/app/mcp/consent.py, backend/app/services/asc/asset_sync.py |
| T2 | Register asa_unassign_cpp and pricing_update_*_localization as destructive | dev | - | pending | backend/app/mcp/consent.py |
| T3 | Add 'sync' to the tripwire verbs and test the predicate | dev | - | pending | backend/tests/test_consent.py |
| T4 | Confirm modal for Apply to all territories | dev | - | pending | frontend/src/components/pricing/IntroOffersModal.tsx |

## Acceptance Criteria
- [ ] screenshots_sync with apply=True asks for consent; with apply=False it does not
- [ ] asa_unassign_cpp and pricing localization updates ask for consent
- [ ] Apply to all territories requires a confirmation click
