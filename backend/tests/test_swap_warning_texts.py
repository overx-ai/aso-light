"""Bug 065: swap texts must describe the archive outcome that actually happened."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.api.v1.clone import (
    ARCHIVE_GATED_WARNING,
    ARCHIVE_INCOMPLETE_WARNING,
    _swap_warnings,
)
from app.mcp.tools import swap as swap_tools
from app.schemas.clone import CloneOperationOut, CloneScope

ARCHIVED_CLAIM = "archived"
BOTH_IDS_GUIDANCE = "accept BOTH old and new productIds"


@pytest.mark.parametrize(
    ("archive_status", "archive_requested", "expected"),
    [
        ("skipped", False, []),
        ("skipped", True, [ARCHIVE_GATED_WARNING]),
        ("failed", True, [ARCHIVE_INCOMPLETE_WARNING]),
        ("done", True, []),
    ],
    ids=["not-requested", "gated-by-earlier-errors", "failed", "done"],
)
def test_subscription_archive_warning_matches_the_outcome(
    archive_status, archive_requested, expected,
):
    warnings = _swap_warnings(
        "subscription", archive_status, archive_requested=archive_requested,
    )

    assert warnings == expected


async def _transition_note(monkeypatch, archive_status: str) -> str:
    async def _health(**_kwargs) -> dict:
        return {"rc_connected": False, "rc_swap_ok": False, "warnings": []}

    op_out = CloneOperationOut(
        id=1, app_id=1, source_kind="subscription", source_local_id=1,
        source_product_id="old.id", target_product_id="new.id",
        source_asc_id="sub_old", target_asc_id="sub_new", scope=CloneScope(),
        asc_steps=[], revenuecat_steps=[], status="done", error_log=[],
        created_at=datetime.now(timezone.utc), completed_at=None,
    )
    monkeypatch.setattr(swap_tools, "finalize_swap", _health)
    monkeypatch.setattr(swap_tools, "_row_to_out", lambda _op: op_out)

    response = await swap_tools._finalize_swap(
        op=type("Op", (), {"target_asc_id": "sub_new"})(), app=None, user_id=1,
        session=None, swap_revenuecat=False, old_product_id="old.id",
        new_product_id="new.id", product_type="subscription", display_name="Pro",
        asc_errs=[], source_kind="subscription", archive_status=archive_status,
    )
    return response.transition_window_note


async def test_transition_note_claims_archived_only_after_a_done_archive(monkeypatch):
    skipped_note = await _transition_note(monkeypatch, "skipped")
    done_note = await _transition_note(monkeypatch, "done")

    assert ARCHIVED_CLAIM not in skipped_note
    assert ARCHIVED_CLAIM in done_note
    assert BOTH_IDS_GUIDANCE in skipped_note
    assert BOTH_IDS_GUIDANCE in done_note
