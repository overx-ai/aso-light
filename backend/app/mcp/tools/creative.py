"""MCP tools for App Store creative assets: header and search images and videos (spec 018).

They live in the app's asset library and are placed on a Custom Product Page, a PPO treatment or
the editable App Store version. Rules and calls: :mod:`app.services.asc.asset_library`.
"""
from __future__ import annotations

from contextlib import nullcontext
from typing import TYPE_CHECKING

from fastmcp import Context
from fastmcp.exceptions import ToolError

from app.api.v1._deps import _get_asc_client_for_app
from app.mcp.context import resolve_app, resolve_current_user, session_scope
from app.mcp.progress import ProgressReporter
from app.mcp.server import mcp
from app.mcp.tools.cpp import cpp_target
from app.mcp.tools.experiment import treatment_target
from app.mcp.tools.screenshots import (
    asc_tool_error,
    main_listing_target,
    one_apply_per_page,
)
from app.schemas.creative_assets import (
    CreativeDeleteResult,
    CreativePlacement,
    CreativePlacementList,
    CreativeRefData,
    CreativeSyncResult,
    CreativeSyncRow,
    CreativeTarget,
)
from app.services.asc.asset_library import (
    NOUN,
    ASCAssetLibraryService,
    CreativePlan,
    PlacementStep,
)
from app.services.asc.asset_sync import (
    EditableVersion,
    NotEditableError,
    SyncPathError,
    SyncTarget,
    resolve_sync_dir,
    sync_roots_for,
)
from app.services.asc.cpp import CPPScreenshotService
from app.services.asc.errors import ChildResourceNotFoundError
from app.services.asc.experiment import ASCExperimentService, TreatmentScreenshotService
from app.services.asc.screenshots import ASCVersionScreenshotService, version_state

if TYPE_CHECKING:
    from app.models.app import App
    from app.services.asc.client import ASCClient

RUNNING_EXPERIMENT_STATES = frozenset({"ACCEPTED", "APPROVED"})
ALTERNATIVES = (
    "Creative assets can also go on another page that is still editable: the next App Store "
    "version, a Custom Product Page or a PPO treatment."
)


async def _editable_target(client: ASCClient, app: App, target: CreativeTarget) -> SyncTarget:
    try:
        if target.cpp:
            bind = cpp_target(target.cpp, CPPScreenshotService, check_families=False)
        elif target.treatment:
            experiment_id = await TreatmentScreenshotService(client).experiment_of(
                app.asc_app_id, target.treatment,
            )
            bind = treatment_target(experiment_id, target.treatment, TreatmentScreenshotService)
        else:
            bind = main_listing_target(ASCVersionScreenshotService)
        bound = await bind(client, app)
    except NotEditableError as exc:
        raise NotEditableError(f"{exc.message} {ALTERNATIVES}") from exc
    if target.version and bound.version.id != target.version:
        raise NotEditableError(
            f"App Store version {target.version} is not the editable one; that is "
            f"{bound.version.version_string or ''} ({bound.version.id}). {ALTERNATIVES}"
        )
    return bound


async def _readable_target(client: ASCClient, app: App, target: CreativeTarget) -> SyncTarget:
    """Like :func:`_editable_target`, but a live or reviewed page can be read as well."""
    if target.cpp:
        service = CPPScreenshotService(client)
        await service.cpp.assert_cpp_in_app(app.asc_app_id, target.cpp)
        try:
            version = await service.cpp.get_editable_version(target.cpp)
        except NotEditableError:
            versions = await service.cpp.list_versions(target.cpp)
            if not versions:
                raise
            newest = max(versions, key=_version_number)
            version = EditableVersion(newest["id"], (newest.get("attributes") or {}).get("state"), None)
    elif target.treatment:
        service = TreatmentScreenshotService(client)
        await service.experiment_of(app.asc_app_id, target.treatment)
        version = EditableVersion(target.treatment, None, None)
    else:
        service = ASCVersionScreenshotService(client)
        found = next((
            v for v in await service.metadata.list_main_versions(app.asc_app_id)
            if v["id"] == target.version
        ), None)
        if found is None:
            raise ChildResourceNotFoundError("App Store version not found for this app")
        version = EditableVersion(found["id"], version_state(found), None)
    return SyncTarget(
        service, version, await service.localizations_by_locale(version.id), label=f"app {app.name}",
    )


def _version_number(version: dict) -> int:
    number = str((version.get("attributes") or {}).get("version") or "")
    return int(number) if number.isdigit() else 0


async def _running_experiments(client: ASCClient, app: App) -> list[str]:
    return [
        (experiment.get("attributes") or {}).get("name") or experiment["id"]
        for experiment in await ASCExperimentService(client).list_experiments(app.asc_app_id)
        if (experiment.get("attributes") or {}).get("state") in RUNNING_EXPERIMENT_STATES
    ]


def _row(step: PlacementStep) -> CreativeSyncRow:
    return CreativeSyncRow(
        locale=step.locale,
        file=step.file_name,
        size=step.file.size_label if step.file else None,
        placement_type=step.placement_type,
        placement_group=step.placement_group,
        action=step.action,
        placement_id=step.placement_id,
        state=step.state,
        error=step.error,
    )


@mcp.tool(name="creative_assets_refdata")
async def creative_refdata(app_id: int) -> CreativeRefData:
    """Which creative assets the App Store takes today: placement types, groups, limits, file rules.

    Apple's own entries, cut down to the placement types that take creative assets (the
    product page header, the search result image). ``features[].placementPolicies`` holds the
    ``maxCount`` per group for a Custom Product Page (``CUSTOM_PRODUCT_PAGES``), a PPO treatment
    (``PRODUCT_PAGE_OPTIMIZATIONS``) and the App Store version (``APP_STORE_VERSIONS``);
    ``image_specs`` and ``video_specs`` hold sizes, formats, length and frame rate. Read-only.
    """
    async with session_scope() as session:
        app = await resolve_app(app_id, session)
        async with await _get_asc_client_for_app(app, session) as client, asc_tool_error():
            ref = await ASCAssetLibraryService(client).ref_data(app.asc_app_id)
    return CreativeRefData(
        placement_types=ref.placement_types,
        features=ref.features,
        image_specs=ref.image_specs,
        video_specs=ref.video_specs,
    )


@mcp.tool(name="creative_assets_list")
async def list_creative_assets(app_id: int, target: CreativeTarget) -> CreativePlacementList:
    """The creative assets placed on one page, per localization, with their review state.

    ``target`` is one of ``{"cpp": id}``, ``{"treatment": id}`` or ``{"version": id}``. Works on a
    live page too: a Custom Product Page shows its editable version, else its newest.
    ``ASSET_PROCESSING`` turns into ``PARENT_PREPARE_FOR_SUBMISSION`` or ``FAILED`` within minutes
    of an upload. Screenshots and previews are not listed. Read-only.
    """
    async with session_scope() as session:
        app = await resolve_app(app_id, session)
        async with await _get_asc_client_for_app(app, session) as client, asc_tool_error():
            bound = await _readable_target(client, app, target)
            library = ASCAssetLibraryService(client)
            assets = await library.creative_assets(await library.library_id(app.asc_app_id))
            placements: list[CreativePlacement] = []
            for locale, localization_id in sorted(bound.localizations.items()):
                placements += [
                    CreativePlacement(
                        id=p.id, locale=locale, placement_type=p.placement_type,
                        placement_group=p.placement_group, media_type=p.media_type, state=p.state,
                        asset_id=p.asset_id, reference_name=assets[p.asset_id].get("referenceName"),
                    )
                    for p in await library.placements(bound.service.localization_type, localization_id)
                    if p.asset_id in assets
                ]
    return CreativePlacementList(
        app_id=app_id,
        version_id=bound.version.id,
        state=bound.version.state,
        placements=placements,
        empty_locales=sorted(set(bound.localizations) - {p.locale for p in placements}),
    )


@mcp.tool(name="creative_assets_sync")
async def sync_creative_assets(
    app_id: int,
    target: CreativeTarget,
    dir: str,  # noqa: A002 — the name callers and spec 018 use
    locales: list[str] | None = None,
    placement_groups: list[str] | None = None,
    confirm_running_test: bool = False,
    apply: bool = False,
    ctx: Context | None = None,
) -> CreativeSyncResult:
    """Upload header and search art from an export and place it on one App Store page.

    Reads ``<dir>/<locale>/creative/{header,search,universal}.{png,jpg,jpeg,mp4,mov,m4v}``:
    ``header`` is the product page header, ``search`` the search result art, ``universal`` fills
    whichever of the two has no file of its own and is ``skipped`` when both have one. Every file
    is checked against Apple's current rules (``creative_assets_refdata``): size, format, no alpha
    channel, video length and frame rate.
    The same file in several locales is uploaded once.

    Dry run by default; with ``apply=True`` nothing is written while any row is an ``error``.
    What is already placed is kept, so a second run changes nothing. Nothing is ever deleted:
    a page takes one asset per placement and Apple cannot replace it, so remove the old one
    with ``creative_assets_delete`` first. Only an editable page is accepted. Apple reviews the
    art together with the page; this does not submit it.

    Args:
        app_id: The local app id.
        target: One of ``{"cpp": id}``, ``{"treatment": id}`` or ``{"version": id}``.
        dir: Absolute path under your configured sync folders, e.g. a studio ``out``.
        locales: Sync only these locale directories (default: every one with ``creative/``).
        placement_groups: Only needed when a row says that a file fits several groups. A
            placement type with none of its groups named here is planned as without this.
        confirm_running_test: Needed to apply to ``version`` while a PPO test runs, because the
            test compares against this page.
        apply: False (default) returns the plan and writes nothing.
    """
    try:
        async with session_scope() as session:
            user = await resolve_current_user(session)
            root = resolve_sync_dir(dir, sync_roots_for(user.email))
            app = await resolve_app(app_id, session)
            async with await _get_asc_client_for_app(app, session) as client, asc_tool_error():
                bound = await _editable_target(client, app, target)
                warnings = await _test_warnings(client, app, target, apply and not confirm_running_test)
                library = ASCAssetLibraryService(client)
                async with one_apply_per_page(bound, NOUN) if apply else nullcontext():
                    plan = await library.plan(
                        app.asc_app_id, root, bound, locales=locales, groups=placement_groups,
                    )
                    applied = apply and not plan.has_errors
                    if applied:
                        await _apply(library, plan, bound, ctx)
    except SyncPathError as exc:
        raise ToolError(str(exc)) from exc
    return CreativeSyncResult(
        app_id=app_id,
        dir=str(root),
        version_id=bound.version.id,
        applied=applied,
        uploads=plan.uploads,
        rows=[_row(step) for step in plan.steps],
        skipped=plan.skipped,
        warnings=warnings,
    )


async def _test_warnings(
    client: ASCClient, app: App, target: CreativeTarget, refuse: bool,
) -> list[str]:
    running = await _running_experiments(client, app) if target.version else []
    if not running:
        return []
    warning = (
        f"A product page test is running ({', '.join(running)}). Art on the App Store version "
        "changes the page that the test compares against."
    )
    if refuse:
        raise ToolError(f"{warning} Pass confirm_running_test=true to apply anyway.")
    return [warning]


async def _apply(
    library: ASCAssetLibraryService, plan: CreativePlan, bound: SyncTarget, ctx: Context | None,
) -> None:
    async with ProgressReporter(ctx, len(plan.steps)) as progress:
        await library.apply(
            plan, bound,
            on_step=lambda step: progress.advance(f"{step.locale} {step.file_name}: {step.action}"),
        )


@mcp.tool(name="creative_assets_delete")
async def delete_creative_asset(app_id: int, placement_id: str) -> CreativeDeleteResult:
    """Take one creative asset off a page. ``placement_id`` comes from ``creative_assets_list``.

    The file stays in the app's asset library, so a sync can place it again without a new upload.
    A placement on an approved page is refused: change the art on the page's next version.
    """
    async with session_scope() as session:
        app = await resolve_app(app_id, session)
        async with await _get_asc_client_for_app(app, session) as client, asc_tool_error():
            placement = await ASCAssetLibraryService(client).delete_placement(
                app.asc_app_id, placement_id,
            )
    return CreativeDeleteResult(
        placement_id=placement.id,
        placement_type=placement.placement_type,
        asset_id=placement.asset_id or "",
        detail="Placement removed; the file stays in the asset library",
    )
