---
id: 060
title: "CPP, experiment and credential-test routes answer an ASC failure with Apple's raw message"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: bug 048 review
repo: aso-light
files: backend/app/api/v1/cpp.py, backend/app/api/v1/credentials.py, backend/app/api/v1/experiment.py, backend/tests/test_asc_error_detail_everywhere.py
---

# BUG 060 - Three routes answered an ASC failure with Apple's raw message

> **TL;DR** — The CPP, experiment and credential-test REST routes built `f"ASC API error: {exc.message}"` by hand (three sites, not the eleven first reported). They now use `asc_http_exception` / `asc_error_detail`, so a revoked key gets the "re-upload your .p8" hint and a network failure is a 504; a guard test fails on any new hand-built site. Nothing to do.

## Symptom

`grep -rn 'ASC API error: {' backend/app`: REST `cpp.py` (`_asc_502`), `credentials.py`, `experiment.py`, `screenshots.py`; MCP `metadata.py` (4), `reviews.py`, `screenshots.py` (2).

## Root cause

Bugs 027/037 converted the modules they listed; these sites were not in either file set. The eleven-site count came from the grep, which over-counts. What the ten matching lines actually were:

- **Raw `exc.message`, fixed 502** (the symptom above): `api/v1/cpp.py` (`_asc_502`), `api/v1/experiment.py` (`_experiment_service`), `api/v1/credentials.py` (credential test).
- **Already on `asc_error_detail` since bug 037, behind an `ASC API error: ` prefix**: `mcp/tools/metadata.py` (4), `mcp/tools/screenshots.py` (2, one of them `asc_tool_error`, shared by the cpp and experiment tools). No raw text and no missing hint there.
- **No Apple text at all**: `mcp/tools/reviews.py` `_wrap_asc` answers `ASC API error: {action}` and only logs the failure.
- `api/v1/screenshots.py` had no site left: bug 057 converted the compare route, and the default-screenshots route swallows the error into an empty list.

## Fix

- REST `cpp.py` (`_asc_502`), `experiment.py` (`_experiment_service`): `raise asc_http_exception(exc) from exc`. Apple's 400/404/409/422/429 now pass through with Apple's text, 401/403 answer 502 with the "re-upload your .p8" text, a network failure answers 504. `_asc_502` stays: it also maps `ChildResourceNotFoundError` to 404. Both helpers' docstrings no longer promise a 502.
- REST `credentials.py` (credential test): still answers 200 with `success=False`, now with `message=asc_error_detail(exc)`.
- The MCP sites are left as they are: they already use `asc_error_detail` (the `ASC API error: ` prefix is cosmetic), and `reviews.py` `_wrap_asc` shows no Apple text.
- No existing test asserted the old text or status, so none changed.

## Regression test

`backend/tests/test_asc_error_detail_everywhere.py`: no source file under `app/api` or `app/mcp` contains the literal `ASC API error: {exc.message` (grep-style guard, like `test_mcp_tool_names.py`). Failed on the three REST sites before the fix. A second test pins the mapping at a converted site: an Apple 401 inside `_asc_502()` answers 502 with the key-rejected text.
