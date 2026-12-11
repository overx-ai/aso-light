from __future__ import annotations

from typing import Annotated, Final, Literal, get_args

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from app.services.metadata.validation import is_valid_url

PLAY_TITLE_LIMIT: Final = 30
PLAY_SHORT_DESCRIPTION_LIMIT: Final = 80
PLAY_FULL_DESCRIPTION_LIMIT: Final = 4000
# BCP-47 as Google uses it (en-US, fr-FR, zh-Hant-TW). It goes into a URL path, so
# anything else is refused before a request is built.
PLAY_LANGUAGE_PATTERN: Final = r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}$"

PlayLanguage = Annotated[str, StringConstraints(pattern=PLAY_LANGUAGE_PATTERN)]
PlayImageType = Literal[
    "phoneScreenshots",
    "sevenInchScreenshots",
    "tenInchScreenshots",
    "tvScreenshots",
    "wearScreenshots",
    "icon",
    "featureGraphic",
    "tvBanner",
]
PLAY_IMAGE_TYPES: Final[tuple[str, ...]] = get_args(PlayImageType)
PlayTranslateFieldKind = Literal[
    "play_title",
    "play_short_description",
    "play_full_description",
]


class PlayListingText(BaseModel):
    title: str = ""
    short_description: str = ""
    full_description: str = ""
    video: str | None = ""


class PlayListingTextIn(PlayListingText):
    title: str = Field("", max_length=PLAY_TITLE_LIMIT)
    short_description: str = Field("", max_length=PLAY_SHORT_DESCRIPTION_LIMIT)
    full_description: str = Field("", max_length=PLAY_FULL_DESCRIPTION_LIMIT)

    @field_validator("video")
    @classmethod
    def _video_is_url(cls, value: str | None) -> str | None:
        if value and not is_valid_url(value):
            raise ValueError("video must be an http(s) URL or empty.")
        return value


class PlayListing(PlayListingText):
    language: str


class PlayListingResponse(BaseModel):
    default_language: str | None
    listings: list[PlayListing]


class PlayListingChange(BaseModel):
    language: PlayLanguage
    before: PlayListingText | None
    after: PlayListingTextIn


class PlayListingUpdateRequest(BaseModel):
    changes: list[PlayListingChange] = Field(min_length=1)
    send_for_review: bool = True

    @model_validator(mode="after")
    def _languages_unique(self) -> PlayListingUpdateRequest:
        languages = [change.language for change in self.changes]
        if len(set(languages)) != len(languages):
            raise ValueError("Each language may appear only once in changes.")
        return self


class PlayListingUpdateResponse(BaseModel):
    languages: list[str]
    sent_for_review: bool


class PlayListingTranslateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=PLAY_FULL_DESCRIPTION_LIMIT)
    source_language: PlayLanguage
    target_language: PlayLanguage
    field_kind: PlayTranslateFieldKind


class PlayListingTranslateResponse(BaseModel):
    text: str


class PlayImage(BaseModel):
    id: str
    url: str
    sha256: str


class PlayImagesResponse(BaseModel):
    language: str
    images: dict[str, list[PlayImage]]


class PlayImagesReplaceResponse(BaseModel):
    uploaded: int
    skipped: bool
