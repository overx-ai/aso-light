"""Schemas for ASO Check (listing audit)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Severity = Literal["error", "warning", "info"]
ScorePart = Literal["rankings", "listing", "competition"]


class IssueOut(BaseModel):
    severity: Severity
    locale: str | None
    field: str | None
    code: str
    message: str
    suggestion: str | None = None


class IssueSummary(BaseModel):
    errors: int
    warnings: int
    infos: int
    locales_audited: int


class PaidCoverage(BaseModel):
    """ASA paid-keyword coverage of the app's tracked organic terms.

    Populated by ``aso.aso_check`` when ASA data is present for the app.
    ``tracked_with_paid`` lists tracked terms that have non-zero impressions
    in ASA over the last 30 days; ``tracked_without_paid`` lists those that
    do not, surfacing organic-only coverage gaps.
    """

    tracked_with_paid: list[str]
    tracked_without_paid: list[str]


class FixOut(BaseModel):
    """``gain``: popularity times (1 - difficulty) of the keywords in ``terms`` that the fix covers.
    ``value`` is the complete new field, where the fix can give one."""

    code: str
    locale: str
    field: str
    message: str
    suggestion: str
    value: str | None = None
    terms: list[str] = Field(default_factory=list)
    gain: int


class CountryScoreOut(BaseModel):
    """0-100, our own estimate. ``missing`` names the parts that are unknown and left out of
    ``score``. ``terms`` counts the tracked keywords, ``unchecked`` those without a popularity,
    ``uncovered`` those that no field contains."""

    territory_code: str
    name: str
    score: int
    rankings: int | None = None
    listing: int | None = None
    competition: int | None = None
    missing: list[ScorePart] = Field(default_factory=list)
    terms: int
    unchecked: int
    uncovered: int
    fixes: list[FixOut] = Field(default_factory=list)


class AsoCheckOut(BaseModel):
    """``score``: the average of the countries, large markets count more."""

    summary: IssueSummary
    items: list[IssueOut]
    score: int | None = None
    keywords_editable: bool = False
    countries: list[CountryScoreOut] = Field(default_factory=list)
    paid_coverage: PaidCoverage | None = None
