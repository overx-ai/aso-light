---
status: current
created: 2026-10-17
updated: 2026-12-23
---

# PINS - Consumed Cross-Repo Contracts

> **TL;DR** — The contracts aso-light consumes from sibling repos, each pinned to the
> producer version it was built against. `/go` checks every row against the producer
> before it starts. Nothing to do unless a row goes stale.

| Contract | Producer repo | Pinned | Source of truth (path in producer repo) |
|----------|---------------|--------|------------------------------------------|
| app preview export layout `appstore-exports/previews/<project_id>/<locale>/01_preview.mp4` (pass the project folder, hero's `export_dir`, as `dir`) (+ optional `01_preview.poster.txt`), read by `previews_sync` | hero-ai | spec 069 | docs/specs/069-app-store-preview-export.md (Requirement 6, Cross-Repo Interfaces) |
| creative export layout `<locale>/creative/{header,search,universal}.png`, opaque, 3840x1646 / 3840x2560 / 5244x2950, read by `creative_assets_sync` | ox-screenshot-blessing | spec 008 v1 | docs/specs/008-creative-asset-canvases.md (Export, Cross-Repo Interfaces) |
| App Store Connect API asset library: `assetLibrary`, `appAssetLibraryImages`, `appAssetLibraryVideos`, `appAssetLibraryPlacements`, `appAssetLibraryRefData` | Apple | API 4.5.1, read again 2026-12-23 | developer.apple.com/documentation/appstoreconnectapi/app-asset-library |
