"""Creative assets in Apple's asset library, placed on a product page (spec 018).

An asset is uploaded once per app and placed on any number of localizations. Which placement
types, groups and file specifications exist is read from Apple's reference data, which changes
without an API version. Apple returns no checksum for a library asset, so the file's MD5 is kept
in its ``referenceName``; that is how a later run recognises it.
"""

from __future__ import annotations

import asyncio
import io
import re
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image, UnidentifiedImageError

from app.schemas.creative_assets import CreativeAction
from app.services.asc import previews
from app.services.asc.asset_sync import (
    ASSET_STATE_AWAITING_UPLOAD,
    ASSET_STATE_FAILED,
    OUTSIDE_SYNC_FOLDER,
    SYNC_SKIPPED_DIRS,
    ExportChangedError,
    ExportFile,
    FileRefused,
    NotEditableError,
    SyncPathError,
    SyncTarget,
    open_within_root,
    require_unchanged,
    reserve_put_commit,
    source_checksum,
    within_root,
)
from app.services.asc.errors import (
    ASCAPIError,
    ASCRequestInvalidError,
    ChildResourceNotFoundError,
    asc_error_detail,
)

if TYPE_CHECKING:
    from app.services.asc.client import ASCClient

NOUN = "creative asset"
CREATIVE_CATEGORY = "CREATIVE_ASSETS"
CREATIVE_DIR = "creative"
UNIVERSAL_STEM = "universal"
PLACEMENT_BY_STEM = {
    "header": "PRODUCT_PAGE_HEADER_ASSET",
    "search": "APP_STORE_SEARCH_RESULTS_ASSET",
}
FEATURE_BY_LOCALIZATION = {
    "appStoreVersionLocalizations": "APP_STORE_VERSIONS",
    "appCustomProductPageLocalizations": "CUSTOM_PRODUCT_PAGES",
    "appStoreVersionExperimentTreatmentLocalizations": "PRODUCT_PAGE_OPTIMIZATIONS",
}
IMAGE_TYPE = "appAssetLibraryImages"
VIDEO_TYPE = "appAssetLibraryVideos"
PLACEMENT_TYPE = "appAssetLibraryPlacements"
RELATIONSHIP_BY_ASSET_TYPE = {IMAGE_TYPE: "image", VIDEO_TYPE: "video"}
VIDEO_SUFFIXES = previews.PREVIEW_SUFFIXES
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg"})
# These hold no usable file; it is uploaded again.
BROKEN_ASSET_STATES = frozenset({ASSET_STATE_AWAITING_UPLOAD, ASSET_STATE_FAILED})
# Retired in App Store Connect: not placed again, but where it is placed it stays.
ASSET_STATE_ARCHIVED = "ARCHIVED"
PLACEMENT_STATE_LIVE = "PARENT_APPROVED"

# Read into memory before Apple's own limit for the size is known.
MAX_IMAGE_BYTES = previews.PREVIEW_MAX_BYTES
REF_DATA_TTL_SECONDS = 3600
# Apple rounds: 1290x2796 is "6:13".
ASPECT_RATIO_TOLERANCE = 0.01

_REFERENCE_MD5 = re.compile(r"\b[0-9a-f]{32}\b")
_ISO_DURATION = re.compile(r"PT(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?")


# ------------------------------------------------------------------
# Reference data
# ------------------------------------------------------------------


@dataclass(frozen=True)
class RefData:
    features: list[dict]
    placement_types: list[dict]
    image_specs: list[dict]
    video_specs: list[dict]

    @classmethod
    def from_attributes(cls, attributes: dict) -> RefData:
        """Only what creative assets need of a catalogue that covers every screenshot size."""
        types = [
            t for t in attributes.get("placementTypes") or []
            if CREATIVE_CATEGORY in (t.get("acceptsAssetCategories") or [])
        ]
        type_ids = {t.get("placementTypeId") for t in types}
        spec_ids = {
            spec for t in types for m in t.get("specMappings") or [] for spec in m.get("specs") or []
        }
        features = []
        for feature in attributes.get("features") or []:
            policies = [
                p for p in feature.get("placementPolicies") or [] if p.get("placementType") in type_ids
            ]
            if policies:
                features.append({**feature, "placementPolicies": policies})
        return cls(
            features=features,
            placement_types=types,
            image_specs=[s for s in attributes.get("imageSpecs") or [] if s.get("specId") in spec_ids],
            video_specs=[s for s in attributes.get("videoSpecs") or [] if s.get("specId") in spec_ids],
        )

    def group_limits(self, feature_id: str) -> dict[str, dict[str, int]]:
        """Per creative placement type of a feature: how many assets each group holds."""
        limits: dict[str, dict[str, int]] = {}
        for feature in self.features:
            if feature.get("featureId") != feature_id:
                continue
            for policy in feature["placementPolicies"]:
                groups = limits.setdefault(policy["placementType"], {})
                for limit in policy.get("groupLimits") or []:
                    groups.update(dict.fromkeys(limit.get("groupIds") or [], limit.get("maxCount") or 0))
        return limits

    def specs(self, placement_type: str, group: str, asset_type: str) -> list[dict]:
        wanted = {
            spec
            for t in self.placement_types if t.get("placementTypeId") == placement_type
            for m in t.get("specMappings") or [] if m.get("placementGroupId") == group
            for spec in m.get("specs") or []
        }
        catalogue = self.image_specs if asset_type == IMAGE_TYPE else self.video_specs
        return [s for s in catalogue if s.get("specId") in wanted]


_ref_data: dict[str, tuple[float, RefData]] = {}


def clear_ref_data_cache() -> None:
    _ref_data.clear()


# ------------------------------------------------------------------
# Files
# ------------------------------------------------------------------


@dataclass(frozen=True)
class CreativeFile:
    export: ExportFile
    asset_type: str
    width: int
    height: int
    mime_type: str | None = None
    has_alpha: bool = False
    duration: float = 0.0
    fps: float | None = None
    has_audio: bool = False

    @property
    def stem(self) -> str:
        return self.export.path.stem.lower()

    @property
    def size_label(self) -> str:
        return f"{self.width}x{self.height}"

    @property
    def reference_name(self) -> str:
        return f"{self.stem} {self.export.md5}"


def _read_image(path: Path, root: Path) -> CreativeFile:
    try:
        with open_within_root(path, root) as handle:
            data = handle.read(MAX_IMAGE_BYTES + 1)
    except OSError as exc:
        raise FileRefused(f"unreadable ({exc.strerror})") from exc
    if len(data) > MAX_IMAGE_BYTES:
        raise FileRefused(f"over the {MAX_IMAGE_BYTES}-byte cap")
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            mime_type = Image.MIME.get(image.format or "")
            has_alpha = "A" in image.getbands() or "transparency" in image.info
    # ValueError: a PNG text chunk that unpacks past Pillow's limit.
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise FileRefused("not a readable image") from exc
    export = ExportFile(path, source_checksum(data), len(data), root)
    return CreativeFile(export, IMAGE_TYPE, width, height, mime_type, has_alpha)


def _read_video(path: Path, root: Path) -> CreativeFile:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise FileRefused(f"unreadable ({exc.strerror})") from exc
    if size > previews.PREVIEW_MAX_BYTES:
        raise FileRefused(f"over the {previews.PREVIEW_MAX_BYTES}-byte cap")
    probe = previews.run_ffprobe(path)
    streams = probe.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise FileRefused("no video stream")
    rate = previews.frame_rate(video)
    return CreativeFile(
        ExportFile(path, previews.md5_of(path, root), size, root),
        VIDEO_TYPE,
        previews.probed_number(video.get("width"), int),
        previews.probed_number(video.get("height"), int),
        duration=previews.probed_number((probe.get("format") or {}).get("duration"), float),
        fps=float(rate) if rate else None,
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
    )


def read_creative_file(path: Path, root: Path) -> CreativeFile:
    if not within_root(path, root):
        raise FileRefused(OUTSIDE_SYNC_FOLDER)
    if not path.is_file():
        raise FileRefused("not a file")
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return _read_image(path, root)
    if suffix in VIDEO_SUFFIXES:
        return _read_video(path, root)
    raise FileRefused("not a PNG, JPEG, MP4, MOV or M4V file")


def _seconds(iso_duration: str | None) -> float | None:
    match = _ISO_DURATION.fullmatch(iso_duration or "")
    if not match or not any(match.groups()):
        return None
    return int(match[1] or 0) * 60 + float(match[2] or 0)


def _size_problem(file: CreativeFile, spec: dict) -> str | None:
    d = spec.get("dimensions") or {}
    low, high = (d.get("minWidth", 0), d.get("minHeight", 0)), (d.get("maxWidth", 0), d.get("maxHeight", 0))
    if not (low[0] <= file.width <= high[0] and low[1] <= file.height <= high[1]):
        wanted = f"{low[0]}x{low[1]}" + ("" if low == high else f" to {high[0]}x{high[1]}")
        return f"{file.size_label}, not {wanted}"
    if low == high:
        return None
    ratio = str(spec.get("aspectRatio") or "")
    across, _, down = ratio.partition(":")
    if across.isdigit() and down.isdigit() and int(down):
        wanted_ratio = int(across) / int(down)
        if abs(file.width / file.height / wanted_ratio - 1) > ASPECT_RATIO_TOLERANCE:
            return f"{file.size_label}, not {ratio}"
    return None


def spec_problems(file: CreativeFile, spec: dict) -> list[str]:
    """Every rule of one of Apple's specifications that the file breaks."""
    problems = [p for p in [_size_problem(file, spec)] if p]
    extensions = {e.lower() for e in spec.get("fileExtensions") or []}
    if extensions and file.export.path.suffix.lower() not in extensions:
        problems.append(f"not one of {', '.join(sorted(extensions))}")
    if spec.get("maxFileSize") and file.export.size > spec["maxFileSize"]:
        problems.append(f"over {spec['maxFileSize']} bytes")
    if file.asset_type == IMAGE_TYPE:
        if spec.get("mimeTypes") and file.mime_type not in spec["mimeTypes"]:
            problems.append(f"content is {file.mime_type or 'unknown'}")
        if file.has_alpha and not spec.get("alphaAllowed"):
            problems.append("has an alpha channel")
        return problems
    allowed = spec.get("duration") or {}
    shortest, longest = _seconds(allowed.get("min")), _seconds(allowed.get("max"))
    if (shortest is not None and file.duration < shortest) or (
        longest is not None and file.duration > longest
    ):
        problems.append(f"{file.duration:.1f} s long, not {shortest or 0:g} to {longest or 0:g} s")
    rates = spec.get("frameRates") or []
    # 29.97 and 23.976 count as 30 and 24.
    if rates and (file.fps is None or not any(
        r.get("minFps", 0) <= round(file.fps) <= r.get("maxFps", 0) for r in rates
    )):
        problems.append(f"{file.fps:.2f} fps" if file.fps else "unknown frame rate")
    if spec.get("audioRequired") and not file.has_audio:
        problems.append("no audio track")
    return problems


# ------------------------------------------------------------------
# Plan
# ------------------------------------------------------------------


@dataclass
class PlacementStep:
    locale: str
    file: CreativeFile | None = None
    file_name: str | None = None
    localization_id: str | None = None
    placement_type: str | None = None
    placement_group: str | None = None
    action: CreativeAction = "error"
    placement_id: str | None = None
    state: str | None = None
    error: str | None = None


@dataclass
class CreativePlan:
    steps: list[PlacementStep]
    skipped: list[str]
    library_id: str
    # MD5 -> library asset id, for the files that are in the library.
    assets: dict[str, str] = field(default_factory=dict)

    @property
    def uploads(self) -> int:
        return sum(step.action == "upload" for step in self.steps)

    @property
    def has_errors(self) -> bool:
        return any(step.action == "error" for step in self.steps)


def _creative_dirs(
    root: Path, target: SyncTarget, locales: list[str] | None,
) -> tuple[dict[str, Path], list[PlacementStep], list[str]]:
    found: dict[str, Path] = {}
    errors: list[PlacementStep] = []
    skipped: list[str] = []
    seen: set[str] = set()
    for entry in sorted(root.iterdir()):
        name = entry.name
        folder = entry / CREATIVE_DIR
        if (
            name.startswith(".") or name in SYNC_SKIPPED_DIRS or (locales and name not in locales)
            or not entry.is_dir() or not folder.is_dir()
        ):
            skipped.append(name)
            continue
        seen.add(name)
        if not within_root(folder, root):
            errors.append(PlacementStep(name, error=f"{name}/{CREATIVE_DIR}/ {OUTSIDE_SYNC_FOLDER}."))
        elif name not in target.localizations:
            errors.append(PlacementStep(name, error=(
                f"{name}/ is not a localization of {target.label}. Add it to the page first; "
                "directories are App Store Connect codes (nl-NL, not nl)."
            )))
        else:
            found[name] = folder
    errors.extend(
        PlacementStep(locale, error=f"{locale}/{CREATIVE_DIR}/ is not in {root}.")
        for locale in locales or [] if locale not in seen
    )
    if not found and not errors:
        raise SyncPathError(f"{root} holds no <locale>/{CREATIVE_DIR}/ directories.")
    return found, errors, skipped


def _groups_for(
    file: CreativeFile, placement_type: str, limits: dict[str, int], ref: RefData,
    wanted: list[str] | None,
) -> list[str]:
    """The placement groups that take the file; raises :class:`FileRefused` for none or too many."""
    fitting: list[str] = []
    closest: list[str] | None = None
    # The names may be meant for the other placement type; this one then has no choice made.
    chosen = [group for group in limits if group in (wanted or ())]
    for group in chosen or limits:
        for spec in ref.specs(placement_type, group, file.asset_type):
            problems = spec_problems(file, spec)
            if not problems:
                fitting.append(group)
                break
            if closest is None or len(problems) < len(closest):
                closest = problems
    if not fitting:
        raise FileRefused(
            f"{'; '.join(closest)} ({placement_type})" if closest
            else f"{placement_type} takes no such file here"
        )
    if len(fitting) > 1 and not chosen:
        raise FileRefused(
            f"fits several placement groups of {placement_type}: {', '.join(fitting)}. "
            "Add the ones to use to placement_groups"
        )
    return fitting


def _placement_types(
    file: CreativeFile, dedicated: set[str], limits: dict[str, dict[str, int]],
) -> list[str]:
    if not limits:
        raise FileRefused("Apple's reference data offers no creative assets for this kind of page")
    if file.stem == UNIVERSAL_STEM:
        return [t for t in PLACEMENT_BY_STEM.values() if t in limits and t not in dedicated]
    # A type Apple adds later works under its own name, without a change here.
    placement_type = PLACEMENT_BY_STEM.get(file.stem, file.stem.upper())
    if placement_type not in limits:
        known = [*(s for s, t in PLACEMENT_BY_STEM.items() if t in limits), UNIVERSAL_STEM]
        known += [t.lower() for t in limits if t not in PLACEMENT_BY_STEM.values()]
        raise FileRefused(f"unknown name, or not offered on this page; use {', '.join(known)}")
    return [placement_type]


def _locale_steps(
    locale: str, folder: Path, root: Path, limits: dict[str, dict[str, int]], ref: RefData,
    groups: list[str] | None,
) -> tuple[list[PlacementStep], list[str]]:
    """The steps of one locale, and the files it does not need."""
    steps: list[PlacementStep] = []
    unused: list[str] = []
    files: list[CreativeFile] = []

    def refuse(path: Path, exc: FileRefused) -> None:
        steps.append(PlacementStep(
            locale, file_name=path.name, error=f"{locale}/{CREATIVE_DIR}/{path.name}: {exc}.",
        ))

    for path in sorted(folder.iterdir()):
        if path.name.startswith("."):
            continue
        try:
            files.append(read_creative_file(path, root))
        except FileRefused as exc:
            refuse(path, exc)
    dedicated = {PLACEMENT_BY_STEM[f.stem] for f in files if f.stem in PLACEMENT_BY_STEM}
    for file in files:
        try:
            placement_types = _placement_types(file, dedicated, limits)
            if not placement_types:
                unused.append(f"{locale}/{CREATIVE_DIR}/{file.export.path.name}")
            for placement_type in placement_types:
                for group in _groups_for(file, placement_type, limits[placement_type], ref, groups):
                    steps.append(PlacementStep(
                        locale, file, file.export.path.name,
                        placement_type=placement_type, placement_group=group,
                    ))
        except FileRefused as exc:
            refuse(file.export.path, exc)
    if not steps:
        steps.append(PlacementStep(locale, error=f"{locale}/{CREATIVE_DIR}/ holds nothing to place."))
    return steps, unused


# ------------------------------------------------------------------
# Service
# ------------------------------------------------------------------


@dataclass(frozen=True)
class Placement:
    id: str
    placement_type: str | None
    placement_group: str | None
    media_type: str | None
    state: str | None
    asset_id: str | None


def _shape_placement(resource: dict) -> Placement:
    attrs = resource.get("attributes") or {}
    relationships = resource.get("relationships") or {}
    asset = next((
        data for name in RELATIONSHIP_BY_ASSET_TYPE.values()
        if (data := (relationships.get(name) or {}).get("data"))
    ), None)
    return Placement(
        id=resource["id"],
        placement_type=attrs.get("placementType"),
        placement_group=attrs.get("placementGroup"),
        media_type=attrs.get("mediaType"),
        state=attrs.get("state"),
        asset_id=asset["id"] if asset else None,
    )


class ASCAssetLibraryService:
    def __init__(self, client: ASCClient) -> None:
        self.client = client

    async def ref_data(self, asc_app_id: str) -> RefData:
        cached = _ref_data.get(asc_app_id)
        if cached is not None and time.monotonic() - cached[0] < REF_DATA_TTL_SECONDS:
            return cached[1]
        resources = await self.client._get_all_pages("/appAssetLibraryRefData")
        ref = RefData.from_attributes((resources[0].get("attributes") or {}) if resources else {})
        if ref.placement_types:
            _ref_data[asc_app_id] = (time.monotonic(), ref)
        return ref

    async def library_id(self, asc_app_id: str) -> str:
        response = await self.client._get(f"/apps/{asc_app_id}/assetLibrary")
        library_id = ((response or {}).get("data") or {}).get("id")
        if not library_id:
            raise ASCAPIError(502, {"errors": [{"detail": "App Store Connect returned no asset library for this app."}]})
        return library_id

    async def creative_assets(self, library_id: str, asset_ids: Iterable[str] = ()) -> dict[str, dict]:
        """``asset id -> attributes`` of the library's creative images and videos."""
        ids = ",".join(asset_ids)
        found: dict[str, dict] = {}
        for asset_type, collection in ((IMAGE_TYPE, "images"), (VIDEO_TYPE, "videos")):
            for resource in await self.client._get_all_pages(
                f"/appAssetLibraries/{library_id}/{collection}",
                params={
                    "filter[category]": CREATIVE_CATEGORY,
                    f"fields[{asset_type}]": "referenceName,state",
                    "limit": 200,
                    **({"filter[id]": ids} if ids else {}),
                },
            ):
                found[resource["id"]] = resource.get("attributes") or {}
        return found

    async def placements(self, localization_type: str, localization_id: str) -> list[Placement]:
        # Apple names a placement's asset only when the asset is included.
        resources = await self.client._get_all_pages(
            f"/{localization_type}/{localization_id}/placements",
            params={"include": "image,video", "limit": 200},
        )
        return [_shape_placement(r) for r in resources]

    async def plan(
        self, asc_app_id: str, root: Path, target: SyncTarget, *,
        locales: list[str] | None = None, groups: list[str] | None = None,
    ) -> CreativePlan:
        ref = await self.ref_data(asc_app_id)
        localization_type = target.service.localization_type
        limits = ref.group_limits(FEATURE_BY_LOCALIZATION[localization_type])
        known_groups = {group for groups_of_type in limits.values() for group in groups_of_type}
        if limits and (unknown := set(groups or ()) - known_groups):
            raise ASCRequestInvalidError(
                f"Unknown placement_groups: {', '.join(sorted(unknown))}. "
                f"This page has {', '.join(sorted(known_groups))}."
            )
        folders, steps, skipped = await asyncio.to_thread(_creative_dirs, root, target, locales)
        for locale, folder in folders.items():
            found, unused = await asyncio.to_thread(
                _locale_steps, locale, folder, root, limits, ref, groups,
            )
            steps += found
            skipped += unused

        library_id = await self.library_id(asc_app_id)
        by_id = await self.creative_assets(library_id)
        plan = CreativePlan(steps, skipped, library_id)
        md5_by_id: dict[str, str] = {}
        for asset_id, attrs in by_id.items():
            match = _REFERENCE_MD5.search(attrs.get("referenceName") or "")
            if not match or attrs.get("state") in BROKEN_ASSET_STATES:
                continue
            md5_by_id[asset_id] = match[0]
            if attrs.get("state") != ASSET_STATE_ARCHIVED:
                plan.assets.setdefault(match[0], asset_id)

        uploading: set[str] = set()
        for locale in folders:
            localization_id = target.localizations[locale]
            existing = await self.placements(localization_type, localization_id)
            for step in steps:
                if step.locale == locale and step.file is not None and step.error is None:
                    step.localization_id = localization_id
                    self._decide(step, existing, md5_by_id, limits, plan, uploading)
        return plan

    @staticmethod
    def _decide(
        step: PlacementStep, existing: list[Placement], md5_by_id: dict[str, str],
        limits: dict[str, dict[str, int]], plan: CreativePlan, uploading: set[str],
    ) -> None:
        md5 = step.file.export.md5
        here = [
            p for p in existing
            if (p.placement_type, p.placement_group) == (step.placement_type, step.placement_group)
        ]
        same = next((
            p for p in here
            if md5_by_id.get(p.asset_id or "") == md5 and p.state != ASSET_STATE_FAILED
        ), None)
        if same is not None:
            step.action, step.placement_id, step.state = "keep", same.id, same.state
            return
        planned = sum(
            other.action in ("place", "upload")
            and (other.locale, other.placement_type, other.placement_group)
            == (step.locale, step.placement_type, step.placement_group)
            for other in plan.steps
        )
        limit = limits[step.placement_type][step.placement_group]
        if len(here) + planned >= limit:
            held = f" Placed now: {', '.join(p.id for p in here)}." if here else ""
            step.action, step.error = "error", (
                f"{step.locale}/{CREATIVE_DIR}/{step.file_name}: {step.placement_type} takes {limit} "
                f"per localization.{held} Apple cannot replace a placement: remove one with "
                "creative_assets_delete, or the file, then sync again."
            )
        elif md5 in plan.assets or md5 in uploading:
            step.action = "place"
        else:
            step.action = "upload"
            uploading.add(md5)

    async def apply(
        self, plan: CreativePlan, target: SyncTarget,
        on_step: Callable[[PlacementStep], Awaitable[None]] | None = None,
    ) -> None:
        """Upload and place; a failure stays on its rows, and the next run does what is missing."""
        failed_uploads: dict[str, str] = {}
        for step in plan.steps:
            if step.action in ("upload", "place"):
                await self._apply_step(step, plan, target, failed_uploads)
            if on_step is not None:
                await on_step(step)
        await self._read_back(plan, target)

    async def _apply_step(
        self, step: PlacementStep, plan: CreativePlan, target: SyncTarget, failed_uploads: dict[str, str],
    ) -> None:
        md5 = step.file.export.md5
        if md5 in failed_uploads:
            step.error = failed_uploads[md5]
            return
        if md5 not in plan.assets:
            try:
                plan.assets[md5] = await self._upload(plan.library_id, step.file)
            except ExportChangedError as exc:
                step.error = str(exc)
                return
            except ASCAPIError as exc:
                step.error = failed_uploads[md5] = f"upload failed: {asc_error_detail(exc)}"
                return
        try:
            step.placement_id = await self._place(plan.assets[md5], step, target)
        except ASCAPIError as exc:
            step.error = f"placing failed: {asc_error_detail(exc)}"

    async def _upload(self, library_id: str, file: CreativeFile) -> str:
        data = await asyncio.to_thread(_planned_bytes, file.export)
        asset = await reserve_put_commit(
            self.client,
            file.asset_type,
            {"assetLibrary": {"data": {"type": "appAssetLibraries", "id": library_id}}},
            data,
            file.export.path.name,
            {"category": CREATIVE_CATEGORY, "referenceName": file.reference_name},
            noun=NOUN,
        )
        return asset["id"]

    async def _place(self, asset_id: str, step: PlacementStep, target: SyncTarget) -> str:
        service, asset_type = target.service, step.file.asset_type
        response = await self.client._post(f"/{PLACEMENT_TYPE}", json={
            "data": {
                "type": PLACEMENT_TYPE,
                "attributes": {
                    "placementType": step.placement_type,
                    "placementGroup": step.placement_group,
                },
                "relationships": {
                    RELATIONSHIP_BY_ASSET_TYPE[asset_type]: {
                        "data": {"type": asset_type, "id": asset_id},
                    },
                    service.set_relationship: {
                        "data": {"type": service.localization_type, "id": step.localization_id},
                    },
                },
            },
        })
        return response["data"]["id"]

    async def _read_back(self, plan: CreativePlan, target: SyncTarget) -> None:
        written = [s for s in plan.steps if s.placement_id and s.action != "keep"]
        states: dict[str, str | None] = {}
        failure: str | None = None
        for localization_id in dict.fromkeys(s.localization_id for s in written):
            try:
                placements = await self.placements(target.service.localization_type, localization_id)
            except ASCAPIError as exc:
                failure = asc_error_detail(exc)
                break
            states.update((placement.id, placement.state) for placement in placements)
        for step in written:
            step.state = states.get(step.placement_id)
            if step.placement_id not in states:
                step.error = (
                    f"placed, but reading it back failed: {failure}" if failure
                    else "Apple accepted the placement but does not list it; run the dry run again"
                )
            elif step.state == ASSET_STATE_FAILED:
                step.error = "Apple rejected the file after the upload"

    async def delete_placement(self, asc_app_id: str, placement_id: str) -> Placement:
        response = await self.client._get(
            f"/{PLACEMENT_TYPE}/{placement_id}", params={"include": "image,video"},
        )
        placement = _shape_placement(response["data"])
        library_id = await self.library_id(asc_app_id)
        # A placement does not name its app, but its asset is in the library of one app only.
        if placement.asset_id is None or placement.asset_id not in await self.creative_assets(
            library_id, [placement.asset_id],
        ):
            raise ChildResourceNotFoundError("Creative asset placement not found for this app")
        # Apple documents no refusal for this call, and art of a live page cannot be put back.
        if placement.state == PLACEMENT_STATE_LIVE:
            raise NotEditableError(
                f"Placement {placement_id} is on an approved page, which takes no new art. "
                "Change the art on its next editable version."
            )
        await self.client._delete(f"/{PLACEMENT_TYPE}/{placement_id}")
        return placement


def _planned_bytes(export: ExportFile) -> bytes:
    try:
        with open_within_root(export.path, export.root) as handle:
            data = handle.read(export.size + 1)
    except (FileRefused, OSError) as exc:
        raise ExportChangedError(f"{export.path}: {exc}.") from exc
    return require_unchanged(export, data)
