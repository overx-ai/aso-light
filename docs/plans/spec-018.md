---
item: docs/specs/018-asset-library-creative-placements.md
kind: spec
created: 2026-12-23
lane: go
---

## Approach
A new service reads Apple's reference data, checks each file against the specifications in it, uploads every distinct file once
and creates the missing placements. The set-based sync engine is not reused for the plan: the library has no sets, no order and
no slots to replace. Reused are the reserve, PUT, commit upload, the folder guard, the target binders and the one-apply guard.

Checked against Apple's documentation on 2026-12-23. Two facts shape the design. Apple returns no checksum for a library asset,
so the MD5 goes into its reference name, which is how a re-run finds it. And a placement cannot be changed, only deleted and
created again, so a full group is an error row that names the placement to delete; the sync itself never deletes.

## Sequence
1. Fake library and failing tests. 2. Upload without a set and checksum. 3. Reference data and file check. 4. Plan and apply.
5. Tools and consent. 6. Contract test, pins, docs.

## Files
| File | Change |
|---|---|
| backend/app/services/asc/asset_library.py | new |
| backend/app/services/asc/asset_sync.py, previews.py | upload without checksum; video helpers public |
| backend/app/schemas/creative_assets.py | new |
| backend/app/mcp/tools/creative.py, screenshots.py, server.py, consent.py | tools, shared guard, registration, classification |
| backend/tests/test_creative_assets.py, backend/tests/contract/test_spec_018_creative_layout.py | new |
| docs/007, docs/PINS.md, docs/000-tasks.md | tools, pins, backlog |

## Tests first
Refusals (alpha, wrong size, unknown name, live version, running test, full group) make no write. Seven locales with the same
art upload it once. A second run plans nothing. A failed row does not stop the others, and the next run finishes it.

## Risks
- The names of the placement groups for creative assets are only in the live reference data. If a file fits several groups, the
  row asks for `placement_groups` instead of guessing.
- Nothing can be tried against Apple from here, so the first real dry run on the organic page stays an open step.

## Deviations
- The tests were written after the code. Four guards were then broken on purpose, and each time a test failed.
- `universal` only fills the header and the search placement, and is skipped when both have a file of their own: the studio
  exports all three.
- Added `placement_groups` and `confirm_running_test` to the sync; the second was in the spec's risk table only.
- In review: a placement on a live page is not deleted, although Apple does not document a refusal; a failed read-back no longer
  hides what was placed.
