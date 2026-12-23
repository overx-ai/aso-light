---
id: 153
title: "A half-filled custom product page can stay at Apple without a word"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 075 review
repo: aso-light
files: backend/app/services/asc/cpp.py, backend/app/services/asc/experiment.py, backend/tests/test_cpp_cleanup_reported.py
release:
---

# BUG 153 - A half-filled custom product page can stay at Apple without a word

> **TL;DR** — If uploading the screenshots of a new custom product page fails, the app deletes the page again. If that delete fails too, only the log says so, and a retry makes a second page. Until fixed: after such an error, look for a leftover page in App Store Connect before you retry.

## Symptom

From reading the code, not reproduced. Create a custom product page with screenshots while Apple stops answering or limits requests. Expected: the error says that a page was left behind, with its name. Actual: only the upload error. The same goes for the languages of an experiment's treatment.

Since [bug 075](075-apple-retry-after-has-no-limit.md) this is more likely on a long rate limit: the delete is refused at once by the same pause.

## Root cause

`create_cpp_with_screenshots` (`cpp.py`) and `populate_treatment_from_upload` (`experiment.py`) catch the failed clean-up, log it and raise the first error unchanged.

## Fix

When the clean-up fails, raise the first error with a sentence added that names what was left behind.

## Regression test

`backend/tests/test_cpp_cleanup_reported.py`: upload and delete both fail, and the error names the page; the same for a treatment language.
