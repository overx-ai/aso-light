---
id: 025
title: "Every request loads the user's whole data graph through selectin relationships"
status: fixed
priority: p1
created: 2026-11-28
updated: 2026-11-29
source: audit
repo: aso-light
files: backend/app/db/base.py, backend/app/models/*.py, backend/app/api/v1/credentials.py
release:
---

# BUG 025 - Every request loads the user's whole data graph through selectin relationships

> **TL;DR** — All relationships are `lazy="selectin"`, so `load_active_user` (every REST call), the PAT verifier (every MCP call) and `_get_verified_app` load user → credentials → apps → keyword trackings → all ranking history plus every price row. Per-request cost grows with ranking history on every refresh.

## Symptom
Request latency and memory on any authenticated endpoint grow with the number of keyword ranking rows stored for the user.

## Root cause
models/user.py:27, app.py:42-57, keyword.py:32/56, subscription.py:27/49, iap.py:29 use selectin by default.

## Fix
- Every relationship in `app/models` (all 47, including the many-to-ones and `PersonalAccessToken.user`, which was `joined`) is now `lazy=LAZY_RAISE`. The constant is `"raise_on_sql"`, in `app/db/base.py`. Reading an unloaded relationship that needs SQL raises `InvalidRequestError` instead of issuing it, so each query opts in with `selectinload()`. `"raise_on_sql"` rather than `"raise"`: both block the implicit load behind this bug, but `"raise"` also refuses a many-to-one whose target is already in the session (e.g. `tracking.app` after `_get_verified_app`), which would break untested MCP paths for no gain.
- The existing reads already eager-load. The only implicit read was `len(credential.apps)` in the credential delete guard, which is now a `COUNT(*)` on `apps`.
- The PAT verifier already joins `User` for its `is_active` filter, so dropping `joined` loses nothing.
- Delete cascades are unchanged. The unit of work loads child collections for `cascade="all, delete-orphan"` even under `raise`, so no delete path needed an explicit load and no migration was needed.

## Regression test
`backend/tests/test_relationship_loading.py`, using the `capture_sql` helper in `backend/tests/_query_log.py`:
- `test_load_active_user_does_not_load_the_data_graph`, `test_pat_verifier_does_not_load_the_data_graph`, `test_get_verified_app_does_not_load_the_data_graph`: no statement touches `keyword_rankings`, `subscription_prices`, `iap_prices`, `in_app_purchases` or `keyword_trackings`.
- `test_unloaded_relationship_refuses_implicit_sql` locks in the guard; `test_many_to_one_resolves_from_the_identity_map` locks in the `raise_on_sql` choice (fails under `"raise"`).
- Cascade lock-ins: subscription and IAP deletes remove their prices, and a tracking delete removes its rankings. Credential delete with apps is refused without confirmation (409), succeeds when the credential has no apps, and once confirmed destroys the whole app graph.
