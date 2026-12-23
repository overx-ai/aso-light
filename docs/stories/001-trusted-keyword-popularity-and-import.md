---
id: 001
title: "Keyword popularity you can trust, with bulk import"
status: in-progress
needs_approval:
priority: p1
release:
created: 2026-12-22
updated: 2026-12-22
specs: [032, 033]
---

# STORY 001 - Keyword popularity you can trust, with bulk import

> **TL;DR** — Ships the ratings-based volume score and the bulk keyword import together. Both change the same popularity blend in `keyword_intel/free.py`, so one review covers both. Nothing for the owner to do.

## Members

| Spec | Title | Priority | Depends on |
|------|-------|----------|------------|
| [032](../specs/032-audience-volume-score.md) | Volume score from the ratings of matching apps | p1 | — |
| [033](../specs/033-bulk-keyword-import.md) | Bulk keyword add and import, with Astro popularity and ranks | p1 | 032 |

## Acceptance

- [ ] every member spec `done`
- [ ] Imported terms with Apple popularity above 5 show that value; the others show the `audience` score, labelled by source
