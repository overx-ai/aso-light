---
id: 061
title: "asa_assign_cpp sends a cpp_id to Apple Search Ads without checking it belongs to the ad group's app"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: bug 048 review
repo: aso-light
files: backend/app/mcp/tools/asa.py, backend/app/api/v1/asa.py, backend/tests/test_asa_assign_cpp_membership.py
---

# BUG 061 - `asa_assign_cpp` does not check the page against the app

> **TL;DR** — `asa_assign_cpp` (`mcp/tools/asa.py:599-635`) verifies the ad group's ownership but forwards any `cpp_id` to Search Ads. Same class as bug 048. Unverified whether Apple itself rejects a page of another app — reproduce first; if Apple refuses, close as not a bug.

## Symptom

A `cpp_id` of another app on the same Apple team is passed through to the Search Ads creative call unchecked.

## Root cause

The tool resolves the ad group, not the page.

## Fix

Resolve the ad group's app and call `assert_cpp_in_app` (bug 048) before the Search Ads call; mirror in the REST route if it has the same shape.

## Regression test

`backend/tests/test_asa_assign_cpp_membership.py`: foreign page → `ToolError`, no Search Ads call; own page passes.
