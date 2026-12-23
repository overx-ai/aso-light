"""Schemas for creative assets placed from the App Store asset library (spec 018)."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

CreativeAction = Literal["keep", "place", "upload", "error"]


class CreativeTarget(BaseModel):
    """One page: ``cpp`` (Custom Product Page id), ``treatment`` (PPO treatment id) or
    ``version`` (App Store version id)."""

    cpp: str | None = None
    treatment: str | None = None
    version: str | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> CreativeTarget:
        if sum(bool(value) for value in (self.cpp, self.treatment, self.version)) != 1:
            raise ValueError("target takes exactly one of cpp, treatment or version")
        return self


class CreativeRefData(BaseModel):
    """Apple's own entries, cut down to the placement types that take creative assets."""

    placement_types: list[dict[str, Any]]
    features: list[dict[str, Any]]
    image_specs: list[dict[str, Any]]
    video_specs: list[dict[str, Any]]


class CreativePlacement(BaseModel):
    id: str
    locale: str
    placement_type: str | None = None
    placement_group: str | None = None
    media_type: str | None = None
    state: str | None = None
    asset_id: str | None = None
    reference_name: str | None = None


class CreativePlacementList(BaseModel):
    app_id: int
    version_id: str
    state: str | None = None
    placements: list[CreativePlacement]
    empty_locales: list[str] = Field(default_factory=list)


class CreativeSyncRow(BaseModel):
    """``upload``: the file is sent to the library once, then placed. ``place``: it is in the
    library, or another row uploads it. ``keep``: already placed."""

    locale: str
    file: str | None = None
    size: str | None = None
    placement_type: str | None = None
    placement_group: str | None = None
    action: CreativeAction
    placement_id: str | None = None
    state: str | None = None
    error: str | None = None


class CreativeSyncResult(BaseModel):
    """``applied`` stays false while the plan holds an ``error`` row: nothing is written then.
    After an apply, ``placement_id`` and ``state`` are read back from Apple, and a row that
    failed carries ``error`` under its planned ``action``."""

    app_id: int
    dir: str
    version_id: str
    applied: bool
    uploads: int
    rows: list[CreativeSyncRow]
    skipped: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CreativeDeleteResult(BaseModel):
    placement_id: str
    placement_type: str | None = None
    asset_id: str
    detail: str
