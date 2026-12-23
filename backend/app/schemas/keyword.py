"""Pydantic schemas for keyword-related API endpoints."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

MAX_IMPORT_ROWS = 500


# ---- Keyword Core ----


class KeywordCreate(BaseModel):
    text: str
    locale: str = "en-US"


class KeywordResponse(BaseModel):
    id: int
    text: str
    locale: str
    popularity: int | None = None
    popularity_updated_at: datetime | None = None
    #: Set where the score is the app's own; the stored one is shared by all apps.
    popularity_source: str | None = None

    model_config = ConfigDict(from_attributes=True)


# ---- Import ----


class KeywordImportRow(BaseModel):
    """``store`` is an alpha-2 country code. ``rank``: leave out if unknown, 1000 for "not ranked"."""

    keyword: str
    store: str
    popularity: int | None = None
    difficulty: int | None = None
    rank: int | None = None
    recorded_at: datetime | None = None


class KeywordImportIn(BaseModel):
    rows: list[KeywordImportRow] = Field(min_length=1, max_length=MAX_IMPORT_ROWS)


class SkippedImportRow(BaseModel):
    row: int
    keyword: str
    reason: str


class KeywordImportOut(BaseModel):
    """``added``, ``updated`` and ``unchanged`` count keywords, ``skipped`` lists rows."""

    added: int
    updated: int
    unchanged: int
    skipped: list[SkippedImportRow] = Field(default_factory=list)


# ---- Keyword Tracking ----


class KeywordPaidMetrics30d(BaseModel):
    """ASA paid metrics for one keyword over the last 30 days.

    Attached to a :class:`KeywordTrackingResponse` only when the caller
    opts in via ``with_paid=True`` and the term has a matching ASA keyword
    with non-zero impressions.
    """

    impressions: int
    taps: int
    installs: int
    spend_amount: float
    spend_currency: str | None = None


class KeywordTrackingResponse(BaseModel):
    id: int
    keyword: KeywordResponse
    app_id: int
    latest_rank: int | None = None
    rank_change: int | None = None
    added_at: datetime
    paid_metrics_30d: KeywordPaidMetrics30d | None = None

    model_config = ConfigDict(from_attributes=True)


# ---- Ranking History ----


class RankDataPoint(BaseModel):
    date: datetime
    rank: int | None = None
    territory_code: str


class KeywordRankingHistory(BaseModel):
    keyword_text: str
    territory_code: str
    data_points: list[RankDataPoint]


# ---- Suggestions / Search ----


class KeywordSearchRequest(BaseModel):
    term: str
    locale: str = "en_us"


class KeywordSuggestion(BaseModel):
    term: str


class SearchResult(BaseModel):
    position: int
    app_id: str
    name: str
    bundle_id: str
    icon_url: str


# ---- Cross-Localization ----


class CrossLocalizationEntry(BaseModel):
    territory_code: str
    locale: str
    is_indexed: bool


# ---- Competitors ----


class CompetitorCreate(BaseModel):
    asc_app_id: str
    name: str
    bundle_id: str | None = None


class CompetitorResponse(BaseModel):
    id: int
    asc_app_id: str
    name: str
    bundle_id: str | None = None
    app_id: int

    model_config = ConfigDict(from_attributes=True)


class CompetitorKeywordResult(BaseModel):
    keyword_text: str
    competitor_rank: int | None = None
    our_rank: int | None = None
    territory_code: str
    search_failed: bool = False
