"""Schemas for the App Availability API."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, computed_field

CHINA_MAINLAND_CODE = "CN"
CHINA_COMPLIANCE_DEADLINE = date(2027, 1, 31)
CHINA_COMPLIANCE_HELP_URL = (
    "https://developer.apple.com/help/app-store-connect/"
    "manage-compliance-information/view-china-mainland-compliance-information"
)


class TerritoryAvailability(BaseModel):
    territory_code: str  # alpha-2
    territory_name: str
    available: bool
    preorder_enabled: bool = False
    listed: bool = True  # False: Apple does not list it for this app, so it cannot be changed


class TerritoryAvailabilityFailure(BaseModel):
    territory_code: str  # alpha-2
    territory_name: str
    reason: str


class ComplianceDeclaration(BaseModel):
    name: str
    required_if_yes: str


class ChinaComplianceNotice(BaseModel):
    message: str
    deadline: date
    help_url: str
    declarations: list[ComplianceDeclaration]


CHINA_COMPLIANCE_NOTICE = ChinaComplianceNotice(
    message=(
        "This app is on sale in China mainland, so Apple requires two declarations "
        "in App Store Connect (General → App Compliance). Existing apps must have both "
        "completed and verified by the deadline to stay on the China mainland store. "
        "Apple's API does not expose their status, so this reminder stays "
        "after you complete them."
    ),
    deadline=CHINA_COMPLIANCE_DEADLINE,
    help_url=CHINA_COMPLIANCE_HELP_URL,
    declarations=[
        ComplianceDeclaration(
            name="Security Assessment",
            required_if_yes=(
                "A screenshot showing a passed status on the National Internet Security "
                "Management Service Platform, and the sealed assessment report. Both must "
                "show the app name and provider name."
            ),
        ),
        ComplianceDeclaration(
            name="AI Generated or Synthetic Content",
            required_if_yes=(
                "The approved LLM or algorithm filing number and registered name, plus an "
                "authorization or usage agreement if the technology belongs to someone else."
            ),
        ),
    ],
)


class AppAvailabilityResponse(BaseModel):
    available_in_new_territories: bool | None  # None: Apple did not say
    territories: list[TerritoryAvailability]
    # Territories an update did not change or confirm; always empty on a read.
    failed_territories: list[TerritoryAvailabilityFailure] = []

    @computed_field
    @property
    def china_compliance(self) -> ChinaComplianceNotice | None:
        on_sale = any(
            t.territory_code == CHINA_MAINLAND_CODE and t.available for t in self.territories
        )
        return CHINA_COMPLIANCE_NOTICE if on_sale else None


class AppAvailabilityUpdateRequest(BaseModel):
    # Refuses ``available_in_new_territories`` instead of ignoring it: Apple documents no update for it.
    model_config = ConfigDict(extra="forbid")

    disabled_territories: list[str]  # alpha-2 codes the user wants OFF
