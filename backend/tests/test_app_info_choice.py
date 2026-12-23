"""Bug 095: names and subtitles are read from and saved to the record that can be edited."""
from __future__ import annotations

import pytest

from app.services.metadata.snapshot import MetadataSnapshotService


def _choice(*states: str, attribute: str = "state") -> str:
    infos = [{"id": state, "attributes": {attribute: state}} for state in states]
    return MetadataSnapshotService._pick_editable_app_info(infos)["id"]


@pytest.mark.parametrize(
    "state", ["PREPARE_FOR_SUBMISSION", "READY_FOR_REVIEW", "REJECTED", "DEVELOPER_REJECTED"],
)
def test_the_editable_record_wins_over_the_live_one(state):
    assert _choice("READY_FOR_DISTRIBUTION", state) == state


def test_a_rejection_under_the_older_attribute_name_counts_too():
    assert _choice("READY_FOR_SALE", "METADATA_REJECTED", attribute="appStoreState") == "METADATA_REJECTED"


def test_a_draft_wins_over_a_rejected_record():
    assert _choice("REJECTED", "PREPARE_FOR_SUBMISSION") == "PREPARE_FOR_SUBMISSION"


def test_the_current_attribute_wins_over_the_deprecated_one():
    live = {"id": "live", "attributes": {"appStoreState": "READY_FOR_SALE", "state": "READY_FOR_DISTRIBUTION"}}
    rejected = {"id": "rejected", "attributes": {"appStoreState": "INVALID_BINARY", "state": "REJECTED"}}
    assert MetadataSnapshotService._pick_editable_app_info([live, rejected])["id"] == "rejected"


@pytest.mark.parametrize("other", ["REPLACED_WITH_NEW_INFO", "WAITING_FOR_REVIEW"])
def test_without_an_editable_record_the_live_one_is_used(other):
    assert _choice(other, "READY_FOR_DISTRIBUTION") == "READY_FOR_DISTRIBUTION"


def test_without_either_the_first_record_is_used():
    assert _choice("IN_REVIEW") == "IN_REVIEW"
    assert MetadataSnapshotService._pick_editable_app_info([]) is None
