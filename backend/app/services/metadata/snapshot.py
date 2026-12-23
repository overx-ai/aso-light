"""Sync App Store Connect metadata to local snapshot tables.

Pulls the editable AppInfo + AppStoreVersion locales from ASC and upserts
them into :class:`AppMetadataLocalization` / :class:`AppMetadataState` so
the metadata editor can render without round-tripping ASC on every read.

Idempotent: re-running ``sync_app(app)`` produces the same snapshot rows
(updates in place, deletes locales that no longer exist in ASC).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app import App
from app.models.metadata import AppMetadataLocalization, AppMetadataState
from app.services.metadata.client import (
    EDITABLE_VERSION_STATES,
    LIVE_VERSION_STATES,
    READ_ONLY_VERSION_STATES_PROMO_ONLY,
    ASCMetadataService,
    newest_version,
    version_state,
)

# Field tuples — exported for the route layer + tests.
APP_INFO_FIELDS: tuple[str, ...] = ("name", "subtitle", "privacy_policy_url")
VERSION_FIELDS: tuple[str, ...] = (
    "description",
    "keywords",
    "promotional_text",
    "whats_new",
    "marketing_url",
    "support_url",
)

# Used to compute the "what's editable right now" projection.
ALL_APP_INFO_FIELDS_FOR_EDITABILITY: list[str] = list(APP_INFO_FIELDS)
ALL_VERSION_FIELDS_FOR_EDITABILITY: list[str] = list(VERSION_FIELDS)

# ASC camelCase → our snake_case column names.
_APP_INFO_ATTR_MAP: dict[str, str] = {
    "name": "name",
    "subtitle": "subtitle",
    "privacyPolicyUrl": "privacy_policy_url",
}
_VERSION_ATTR_MAP: dict[str, str] = {
    "description": "description",
    "keywords": "keywords",
    "promotionalText": "promotional_text",
    "whatsNew": "whats_new",
    "marketingUrl": "marketing_url",
    "supportUrl": "support_url",
}


@dataclass
class SnapshotResult:
    """Summary of a single ``sync_app`` call."""

    app_id: int
    app_info_localizations: int
    version_localizations: int
    editable_version_state: str | None
    editable_fields: list[str]


class MetadataSnapshotService:
    """Pull ASC AppInfo + AppStoreVersion trees into snapshot tables."""

    def __init__(self, asc: ASCMetadataService, session: AsyncSession) -> None:
        self.asc = asc
        self.session = session

    async def sync_app(self, app: App) -> SnapshotResult:
        """Pull current ASC metadata into snapshot tables. Idempotent.

        - Picks the editable AppInfo (any of ``EDITABLE_VERSION_STATES``);
          if none, falls back to the live one.
        - Picks the editable AppStoreVersion (any of
          ``EDITABLE_VERSION_STATES``); if none, falls back to a live
          version (``READY_FOR_DISTRIBUTION``) so the UI can still surface
          the promo-only field.
        - Upserts each locale row keyed by ``(app_id, kind, locale)``.
        - Deletes snapshot rows for locales that no longer exist in ASC.
        - Leaves rows alone that were saved while this sync was reading.
        - Computes ``editable_fields``: AppInfo fields are always included;
          version fields depend on the version state.
        """
        started_at = datetime.now(timezone.utc)

        # ---- Step A: AppInfo + locales ---------------------------------
        app_infos = await self.asc.list_app_infos(app.asc_app_id)
        chosen_app_info = self._pick_editable_app_info(app_infos)
        app_info_id: str | None = None
        app_info_locs: list[dict] = []
        if chosen_app_info is not None:
            app_info_id = chosen_app_info["id"]
            app_info_locs = await self.asc.list_app_info_localizations(
                app_info_id,
            )

        # ---- Step B: editable AppStoreVersion + locales ----------------
        versions = await self.asc.list_main_versions(app.asc_app_id)
        chosen_version = newest_version(versions, EDITABLE_VERSION_STATES) or newest_version(
            versions, READ_ONLY_VERSION_STATES_PROMO_ONLY,
        )
        version_id: str | None = None
        chosen_state: str | None = None
        version_locs: list[dict] = []
        if chosen_version is not None:
            version_id = chosen_version["id"]
            chosen_state = version_state(chosen_version)
            version_locs = await self.asc.list_version_localizations(
                version_id,
            )

        # ---- Step C: compute editable_fields ---------------------------
        editable_fields: list[str] = []
        if app_info_id is not None:
            editable_fields.extend(ALL_APP_INFO_FIELDS_FOR_EDITABILITY)
        if chosen_state in EDITABLE_VERSION_STATES:
            editable_fields.extend(ALL_VERSION_FIELDS_FOR_EDITABILITY)
        elif chosen_state in READ_ONLY_VERSION_STATES_PROMO_ONLY:
            editable_fields.append("promotional_text")

        # ---- Step D: upsert localization rows --------------------------
        if app_info_id is not None:
            await self._upsert_localizations(
                app_id=app.id,
                kind="app_info",
                parent_id=app_info_id,
                asc_locs=app_info_locs,
                attr_map=_APP_INFO_ATTR_MAP,
                started_at=started_at,
            )
        if version_id is not None:
            await self._upsert_localizations(
                app_id=app.id,
                kind="version",
                parent_id=version_id,
                asc_locs=version_locs,
                attr_map=_VERSION_ATTR_MAP,
                started_at=started_at,
            )
        else:
            # Texts of a version in review stay readable, but not those of another platform's version.
            await self.session.execute(
                delete(AppMetadataLocalization).where(
                    AppMetadataLocalization.app_id == app.id,
                    AppMetadataLocalization.kind == "version",
                    AppMetadataLocalization.asc_parent_id.not_in([v["id"] for v in versions]),
                )
            )

        # ---- Step E: upsert AppMetadataState row -----------------------
        state_row = await self._get_state_row(app.id)
        if state_row is None:
            state_row = AppMetadataState(app_id=app.id)
            self.session.add(state_row)
        state_row.editable_version_id = version_id
        state_row.editable_version_state = chosen_state
        state_row.app_info_id = app_info_id
        state_row.editable_fields_json = editable_fields
        state_row.last_synced_at = datetime.now(timezone.utc)

        # ---- Step F: flush + return ------------------------------------
        await self.session.flush()
        return SnapshotResult(
            app_id=app.id,
            app_info_localizations=len(app_info_locs),
            version_localizations=len(version_locs) if version_id else 0,
            editable_version_state=chosen_state,
            editable_fields=editable_fields,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _upsert_localizations(
        self,
        *,
        app_id: int,
        kind: str,
        parent_id: str,
        asc_locs: list[dict],
        attr_map: dict[str, str],
        started_at: datetime,
    ) -> None:
        """Upsert one kind of localization rows; delete stale locales.

        Rows of the same parent written after ``started_at`` stay: a save or another
        sync knows more than the answers read since then. A time in the future (the clock
        was set back) does not count, or the row would be skipped until that time comes.
        """
        # Index existing rows for this (app_id, kind) by locale.
        existing_stmt = select(AppMetadataLocalization).where(
            AppMetadataLocalization.app_id == app_id,
            AppMetadataLocalization.kind == kind,
        ).execution_options(populate_existing=True)
        existing_result = await self.session.execute(existing_stmt)
        existing_by_locale: dict[str, AppMetadataLocalization] = {
            row.locale: row for row in existing_result.scalars().all()
        }

        now = datetime.now(timezone.utc)
        newer_locales = {
            locale for locale, row in existing_by_locale.items()
            if started_at < row.synced_at <= now and row.asc_parent_id == parent_id
        }

        seen_locales: set[str] = set()
        for resource in asc_locs:
            attrs = resource.get("attributes", {}) or {}
            locale = attrs.get("locale")
            if not locale:
                # Defensive: ASC always returns locale, but skip if missing.
                continue
            seen_locales.add(locale)
            if locale in newer_locales:
                continue

            row = existing_by_locale.get(locale)
            if row is None:
                row = AppMetadataLocalization(
                    app_id=app_id,
                    kind=kind,
                    locale=locale,
                )
                self.session.add(row)

            row.asc_localization_id = resource["id"]
            row.asc_parent_id = parent_id
            for asc_key, column in attr_map.items():
                setattr(row, column, attrs.get(asc_key))
            row.synced_at = started_at

        # Delete rows for locales that are no longer in ASC.
        stale_locales = existing_by_locale.keys() - seen_locales - newer_locales
        if stale_locales:
            await self.session.execute(
                delete(AppMetadataLocalization).where(
                    AppMetadataLocalization.app_id == app_id,
                    AppMetadataLocalization.kind == kind,
                    AppMetadataLocalization.locale.in_(stale_locales),
                )
            )

    async def _get_state_row(self, app_id: int) -> AppMetadataState | None:
        stmt = select(AppMetadataState).where(
            AppMetadataState.app_id == app_id,
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    @staticmethod
    def _pick_editable_app_info(app_infos: list[dict]) -> dict | None:
        """The editable record (a draft first), else the live one, else the first.

        A new version brings its own AppInfo beside the live one; Apple does not
        document their order. ``state`` goes first: on an AppInfo, Apple deprecated
        ``appStoreState``, whose values differ.
        """
        for states in ({"PREPARE_FOR_SUBMISSION"}, EDITABLE_VERSION_STATES, LIVE_VERSION_STATES):
            for info in app_infos:
                state = (info.get("attributes") or {}).get("state") or version_state(info)
                if state in states:
                    return info
        return app_infos[0] if app_infos else None
