"""Contracts of spec 018: the studio's creative export (ox-screenshot-blessing 008, v1) that the
sync reads, and the tool inputs that agents call it with."""
from __future__ import annotations

import pytest

from tests._async_harness import run_async
from tests.test_creative_assets import (  # noqa: F401
    HEADER,
    SEARCH,
    SIZES,
    _art,
    _client,
    _sync,
    out,
)
from tests.test_mcp_screenshots import _tool

PUBLISHED = {
    "creative_assets_refdata": ({"app_id"}, set()),
    "creative_assets_list": ({"app_id", "target"}, set()),
    "creative_assets_delete": ({"app_id", "placement_id"}, set()),
    "creative_assets_sync": (
        {"app_id", "target", "dir"},
        {"locales", "placement_groups", "confirm_running_test", "apply"},
    ),
}


def test_blessing_v1_export_plans_one_header_and_one_search_per_locale(out, monkeypatch):  # noqa: F811
    for locale in ("en-US", "de-DE"):
        for stem in SIZES:
            _art(out, locale, stem)
        (out / locale / "01.png").write_bytes(b"a screenshot of the same export")
    result = _sync(monkeypatch, _client(), out, apply=True)
    assert result.applied and result.uploads == 2
    placed = sorted((row.locale, row.placement_type, row.file) for row in result.rows)
    assert placed == sorted(
        (locale, placement_type, name)
        for locale in ("en-US", "de-DE")
        for placement_type, name in ((HEADER, "header.png"), (SEARCH, "search.png"))
    )
    assert set(result.skipped) == {"en-US/creative/universal.png", "de-DE/creative/universal.png"}


@pytest.mark.parametrize("name", sorted(PUBLISHED))
def test_published_tool_inputs(name):
    required, optional = PUBLISHED[name]
    schema = run_async(_tool(name)).parameters
    assert set(schema.get("required", [])) == required
    assert set(schema["properties"]) == required | optional
    if "apply" in optional:
        assert schema["properties"]["apply"]["default"] is False
