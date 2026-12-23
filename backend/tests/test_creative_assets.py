"""Creative assets from Apple's asset library (spec 018), against an in-memory library.

``REF_DATA`` has the shape of Apple's documentation (read 2026-12-23); its ids are made up,
because the real ones are only in the live answer.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest
from fastmcp.exceptions import ToolError
from PIL import Image

from app.mcp.tools import creative
from app.services.asc import asset_library, previews
from app.services.asc.asset_library import CREATIVE_CATEGORY
from app.services.asc.errors import ASCAPIError
from tests._async_harness import run_async
from tests.test_mcp_screenshots import (
    CPP_ID,
    CPP_VERSION,
    WRITES,
    FakeASC,
    _allow_sync,
    _cpp_version,
    _patch_tools,
    _tool,
    _version,
)

HEADER, SEARCH = "PRODUCT_PAGE_HEADER_ASSET", "APP_STORE_SEARCH_RESULTS_ASSET"
GROUP = "CREATIVE_PROFILE"
SIZES = {"header": (3840, 1646), "search": (3840, 2560), "universal": (5244, 2950)}
STATE_OK = "PARENT_PREPARE_FOR_SUBMISSION"


def _image_spec(spec_id: str, low, high, ratio: str, types: list[str], universal: bool = False) -> dict:
    return {
        "specId": spec_id, "aspectRatio": ratio, "compatiblePlacementTypes": types,
        "dimensions": {
            "minWidth": low[0], "minHeight": low[1], "maxWidth": high[0], "maxHeight": high[1],
        },
        "alphaAllowed": False, "fileExtensions": [".jpg", ".jpeg", ".png"],
        "mimeTypes": ["image/jpeg", "image/png"], "maxFileSize": 524288000, "universalAsset": universal,
    }


def _video_spec(spec_id: str) -> dict:
    return {
        "specId": spec_id, "aspectRatio": "21:9",
        "dimensions": {"minWidth": 3840, "minHeight": 1646, "maxWidth": 3840, "maxHeight": 1646},
        "duration": {"min": "PT5S", "max": "PT30S"},
        "frameRates": [{"minFps": 30, "maxFps": 30}, {"minFps": 60, "maxFps": 60}],
        "fileExtensions": [".mp4", ".mov", ".m4v"], "maxFileSize": 524288000,
    }


def _ref_data(groups: tuple[str, ...] = (GROUP,)) -> dict:
    def mapping(specs):
        return [{"placementGroupId": group, "specs": specs} for group in groups]

    def policy(placement_type, category_limit=1):
        return {
            "placementType": placement_type,
            "groupLimits": [{"groupIds": [group], "maxCount": category_limit} for group in groups],
        }

    return {
        "features": [
            {"featureId": feature, "placementPolicies": [
                policy("APP_SCREENSHOT", 10), policy(HEADER), policy(SEARCH),
            ]}
            for feature in ("APP_STORE_VERSIONS", "CUSTOM_PRODUCT_PAGES", "PRODUCT_PAGE_OPTIMIZATIONS")
        ],
        "placementTypes": [
            {"placementTypeId": "APP_SCREENSHOT", "acceptsAssetCategories": ["APP_SCREENSHOTS_AND_PREVIEWS"],
             "specMappings": mapping(["shot"])},
            {"placementTypeId": HEADER, "acceptsAssetCategories": [CREATIVE_CATEGORY],
             "specMappings": mapping(["header", "universal", "header-video"])},
            {"placementTypeId": SEARCH, "acceptsAssetCategories": [CREATIVE_CATEGORY],
             "specMappings": mapping(["search", "universal"])},
        ],
        "imageSpecs": [
            _image_spec("shot", (1290, 2796), (1290, 2796), "6:13", ["APP_SCREENSHOT"]),
            _image_spec("header", (3840, 1646), (3840, 1646), "21:9", [HEADER]),
            _image_spec("search", (1920, 1280), (3840, 2560), "3:2", [SEARCH]),
            _image_spec("universal", (5244, 2950), (5244, 2950), "16:9", [HEADER, SEARCH], True),
        ],
        "videoSpecs": [_video_spec("header-video")],
        "placementProfileGroups": [], "displayClasses": [],
    }


class LibraryASC(FakeASC):
    """``assets``: id -> {"type", "name", "state"}; ``placed``: id -> the placement and its page."""

    def __init__(self, *, ref: dict | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self.ref = ref or _ref_data()
        self.assets: dict[str, dict] = {}
        self.placed: dict[str, dict] = {}
        self.refuse: set[tuple[str, str]] = set()
        self.commits: list[dict] = []

    def _maybe_refuse(self, method: str, path: str) -> None:
        if (method, path) in self.refuse:
            raise ASCAPIError(409, {"errors": [{"detail": "refused by the test"}]})

    def _placement(self, placement_id: str) -> dict:
        p = self.placed[placement_id]
        key = "image" if p["asset_type"] == "appAssetLibraryImages" else "video"
        return {
            "type": "appAssetLibraryPlacements", "id": placement_id,
            "attributes": {
                "placementType": p["type"], "placementGroup": p["group"], "state": p["state"],
                "mediaType": key.upper(),
            },
            "relationships": {key: {"data": {"type": p["asset_type"], "id": p["asset"]}}},
        }

    async def _get(self, path, params=None):
        parts = path.strip("/").split("/")
        if parts[0] == "appAssetLibraryRefData":
            self.calls.append(("GET", path))
            return {"data": [{"id": "ref", "attributes": self.ref}]}
        if parts[-1] == "assetLibrary":
            return {"data": {"type": "appAssetLibraries", "id": f"lib-{parts[1]}"}}
        if parts[0] == "appAssetLibraries":
            assert params["filter[category]"] == CREATIVE_CATEGORY
            wanted = params.get("filter[id]")
            kind = "appAssetLibraryImages" if parts[-1] == "images" else "appAssetLibraryVideos"
            return {"data": [
                {"type": kind, "id": i, "attributes": {"referenceName": a["name"], "state": a["state"]}}
                for i, a in self.assets.items()
                if a["type"] == kind and a["library"] == parts[1] and (not wanted or i in wanted.split(","))
            ]}
        if parts[-1] == "placements":
            assert params["include"] == "image,video"
            self._maybe_refuse("GET", path)
            return {"data": [self._placement(i) for i, p in self.placed.items() if p["localization"] == parts[1]]}
        if parts[0] == "appAssetLibraryPlacements":
            assert params["include"] == "image,video"
            return {"data": self._placement(parts[1])}
        return await super()._get(path, params)

    async def _post(self, path, json=None):
        parts = path.strip("/")
        data = (json or {}).get("data", {})
        attrs, relationships = data.get("attributes", {}), data.get("relationships", {})
        if parts in ("appAssetLibraryImages", "appAssetLibraryVideos"):
            self.calls.append(("POST", path))
            self._maybe_refuse("POST", path)
            assert attrs["category"] == CREATIVE_CATEGORY
            asset_id = self._next_id("asset")
            self.assets[asset_id] = {
                "type": parts, "name": attrs["referenceName"], "state": "AWAITING_UPLOAD",
                "library": relationships["assetLibrary"]["data"]["id"],
            }
            return {"data": {"id": asset_id, "attributes": {"uploadOperations": [
                {"url": "https://upload.apple/put", "offset": 0, "length": attrs["fileSize"]},
            ]}}}
        if parts == "appAssetLibraryPlacements":
            self.calls.append(("POST", path))
            asset = relationships.get("image") or relationships["video"]
            [page] = [v["data"] for k, v in relationships.items() if k not in ("image", "video")]
            self._maybe_refuse("POST", f"{path}:{page['id']}")
            placement_id = self._next_id("placement")
            self.placed[placement_id] = {
                "type": attrs["placementType"], "group": attrs["placementGroup"], "state": STATE_OK,
                "asset_type": asset["data"]["type"], "asset": asset["data"]["id"],
                "localization": page["id"], "page_type": page["type"],
            }
            return {"data": {"id": placement_id}}
        return await super()._post(path, json)

    async def _patch(self, path, json=None):
        parts = path.strip("/").split("/")
        if parts[0] in ("appAssetLibraryImages", "appAssetLibraryVideos"):
            self.calls.append(("PATCH", path))
            self.commits.append(json["data"]["attributes"])
            self.assets[parts[1]]["state"] = "PREPARE_FOR_SUBMISSION"
            return {"data": {"id": parts[1]}}
        return await super()._patch(path, json)

    async def _delete(self, path, json=None):
        parts = path.strip("/").split("/")
        if parts[0] == "appAssetLibraryPlacements":
            self.calls.append(("DELETE", path))
            del self.placed[parts[1]]
            return
        await super()._delete(path)

    def count(self, method: str, prefix: str) -> int:
        return sum(m == method and p.startswith(prefix) for m, p in self.calls)

    @property
    def writes(self) -> list[tuple[str, str]]:
        return [call for call in self.calls if call[0] in WRITES]


LOCALES = ("en-US", "de-DE", "fr-FR")


def _client(*, cpp_state: str = "PREPARE_FOR_SUBMISSION", version_state: str = "READY_FOR_SALE", **kwargs):
    return LibraryASC(
        versions=[_version(state=version_state)],
        localizations={"ver-1": {locale: f"loc-{locale}" for locale in LOCALES}},
        cpp_versions={CPP_ID: [_cpp_version(cpp_state)]},
        cpp_localizations={CPP_VERSION: {locale: f"cloc-{locale}" for locale in LOCALES}},
        treatment_localizations={"treat-1": {"en-US": "tloc-en-US"}},
        **kwargs,
    )


@pytest.fixture
def out(tmp_path, monkeypatch) -> Path:
    asset_library.clear_ref_data_cache()
    root = tmp_path / "allowed"
    _allow_sync(monkeypatch, root)
    directory = root / "out"
    directory.mkdir(parents=True)
    return directory


def _art(out: Path, locale: str, stem: str, *, size=None, color="navy", mode="RGB", suffix=".png") -> Path:
    path = out / locale / "creative" / f"{stem}{suffix}"
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new(mode, size or SIZES[stem], color).save(path, compress_level=1)
    return path


def _call(monkeypatch, client: LibraryASC, name: str, **kwargs):
    _patch_tools(monkeypatch, client)
    screenshot_tools = creative.main_listing_target.__globals__
    for patched in ("session_scope", "resolve_app", "resolve_current_user", "_get_asc_client_for_app"):
        monkeypatch.setattr(creative, patched, screenshot_tools[patched])

    async def go():
        arguments = {"app_id": 7, **kwargs}
        if "target" in arguments:
            arguments["target"] = creative.CreativeTarget(**arguments["target"])
        return await (await _tool(name)).fn(**arguments)

    return run_async(go())


def _sync(monkeypatch, client, out, target=None, **kwargs):
    return _call(
        monkeypatch, client, "creative_assets_sync", target=target or {"cpp": CPP_ID}, dir=str(out), **kwargs,
    )


def _actions(result) -> list[tuple]:
    return [(r.locale, r.placement_type, r.action) for r in result.rows]


def test_the_same_art_in_every_locale_is_uploaded_once_and_a_second_run_changes_nothing(out, monkeypatch):
    for locale in LOCALES:
        _art(out, locale, "header")
        _art(out, locale, "search", color="teal")
    client = _client()

    plan = _sync(monkeypatch, client, out)
    assert (plan.applied, plan.uploads, client.writes) == (False, 2, [])
    assert sorted(_actions(plan)) == sorted(
        (locale, kind, "upload" if locale == "de-DE" else "place")
        for locale in LOCALES for kind in (HEADER, SEARCH)
    )
    assert plan.rows[0].size == "3840x1646"

    done = _sync(monkeypatch, client, out, apply=True)
    assert done.applied and not any(row.error for row in done.rows)
    assert {row.state for row in done.rows} == {STATE_OK}
    assert client.count("POST", "/appAssetLibraryImages") == 2
    assert client.count("POST", "/appAssetLibraryPlacements") == 6
    # Apple's library commit has no checksum attribute.
    assert client.commits == [{"uploaded": True}] * 2
    assert {p["page_type"] for p in client.placed.values()} == {"appCustomProductPageLocalizations"}

    client.calls.clear()
    again = _sync(monkeypatch, client, out, apply=True)
    assert {row.action for row in again.rows} == {"keep"}
    assert (again.uploads, client.writes) == (0, [])


def test_universal_fills_only_the_placement_without_a_file_of_its_own(out, monkeypatch):
    _art(out, "en-US", "universal")
    _art(out, "de-DE", "universal")
    _art(out, "de-DE", "header", color="teal")
    client = _client()
    result = _sync(monkeypatch, client, out, apply=True)
    assert {(r.locale, r.file, r.placement_type) for r in result.rows} == {
        ("en-US", "universal.png", HEADER), ("en-US", "universal.png", SEARCH),
        ("de-DE", "header.png", HEADER), ("de-DE", "universal.png", SEARCH),
    }
    assert client.count("POST", "/appAssetLibraryImages") == 2


@pytest.mark.parametrize(("art", "reason"), [
    ({"stem": "header", "mode": "RGBA"}, "has an alpha channel"),
    ({"stem": "header", "size": (3840, 1600)}, "3840x1600, not 3840x1646"),
    ({"stem": "search", "size": (2000, 2000)}, "2000x2000, not 3:2"),
    ({"stem": "banner", "size": (10, 10)}, "use header, search, universal"),
    ({"stem": "header", "suffix": ".gif"}, "not a PNG, JPEG, MP4, MOV or M4V file"),
])
def test_a_refused_file_is_named_and_nothing_is_written(out, monkeypatch, art, reason):
    _art(out, "en-US", art.pop("stem"), **art)
    _art(out, "de-DE", "header")
    client = _client()
    result = _sync(monkeypatch, client, out, apply=True)
    [refused] = [row for row in result.rows if row.action == "error"]
    assert reason in refused.error and refused.locale == "en-US"
    assert (result.applied, client.writes) == (False, [])


@pytest.mark.parametrize(("changes", "reason"), [
    ({}, None),
    ({"duration": 4.0}, "4.0 s long, not 5 to 30 s"),
    ({"fps": "25/1"}, "25.00 fps"),
    ({"fps": "30000/1001"}, None),
    ({"height": 1080}, "3840x1080, not 3840x1646"),
])
def test_a_header_video_is_checked_against_apples_video_rules(out, monkeypatch, changes, reason):
    path = out / "en-US" / "creative" / "header.mp4"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"video")
    probe = {"duration": 10.0, "fps": "30/1", "height": 1646} | changes
    monkeypatch.setattr(previews, "run_ffprobe", lambda _path: {
        "format": {"duration": str(probe["duration"])},
        "streams": [{
            "codec_type": "video", "width": 3840, "height": probe["height"], "avg_frame_rate": probe["fps"],
        }],
    })
    client = _client()
    [row] = _sync(monkeypatch, client, out, apply=True).rows
    if reason:
        assert reason in row.error
        assert client.writes == []
    else:
        assert row.error is None and client.count("POST", "/appAssetLibraryVideos") == 1


def test_new_art_for_a_full_placement_names_the_one_to_delete(out, monkeypatch):
    _art(out, "en-US", "header")
    client = _client()
    [first] = _sync(monkeypatch, client, out, apply=True).rows
    client.calls.clear()
    _art(out, "en-US", "header", color="teal")

    result = _sync(monkeypatch, client, out, apply=True)
    assert first.placement_id in result.rows[0].error and "creative_assets_delete" in result.rows[0].error
    assert client.writes == []

    deleted = _call(monkeypatch, client, "creative_assets_delete", placement_id=first.placement_id)
    assert deleted.placement_type == HEADER
    [row] = _sync(monkeypatch, client, out, apply=True).rows
    assert (row.action, row.error) == ("upload", None)


def test_a_failed_row_does_not_stop_the_others_and_the_next_run_finishes_it(out, monkeypatch):
    for locale in LOCALES:
        _art(out, locale, "header")
    client = _client()
    client.refuse = {("POST", "/appAssetLibraryPlacements:cloc-en-US")}
    result = _sync(monkeypatch, client, out, apply=True)
    assert {r.locale: r.error for r in result.rows} == {
        "de-DE": None, "fr-FR": None, "en-US": "placing failed: refused by the test",
    }
    client.refuse = set()
    client.calls.clear()
    again = _sync(monkeypatch, client, out, apply=True)
    assert {r.locale: r.action for r in again.rows} == {"de-DE": "keep", "fr-FR": "keep", "en-US": "place"}
    assert client.writes == [("POST", "/appAssetLibraryPlacements")]


def test_a_failed_upload_is_tried_once_for_all_its_rows(out, monkeypatch):
    for locale in LOCALES:
        _art(out, locale, "header")
    client = _client()
    client.refuse = {("POST", "/appAssetLibraryImages")}
    result = _sync(monkeypatch, client, out, apply=True)
    assert {r.error for r in result.rows} == {"upload failed: refused by the test"}
    assert client.writes == [("POST", "/appAssetLibraryImages")]


def test_a_failed_read_back_keeps_the_result_of_the_apply(out, monkeypatch):
    _art(out, "en-US", "header")
    client = _client()
    place = client._post

    async def place_then_break_reads(path, json=None):
        answer = await place(path, json)
        if path == "/appAssetLibraryPlacements":
            client.refuse = {("GET", "/appCustomProductPageLocalizations/cloc-en-US/placements")}
        return answer

    monkeypatch.setattr(client, "_post", place_then_break_reads)
    [row] = _sync(monkeypatch, client, out, apply=True).rows
    assert row.placement_id in client.placed
    assert row.error == "placed, but reading it back failed: refused by the test"
    client.refuse = set()
    [row] = _sync(monkeypatch, client, out, apply=True).rows
    assert (row.action, row.error) == ("keep", None)


def test_a_file_that_fits_several_groups_asks_which_to_use(out, monkeypatch):
    _art(out, "en-US", "header")
    _art(out, "en-US", "search")
    ref = _ref_data(("PHONE", "PAD"))
    # The search result art has a single group, with a name of its own.
    ref["placementTypes"][2]["specMappings"] = [{"placementGroupId": "SEARCH", "specs": ["search"]}]
    for feature in ref["features"]:
        feature["placementPolicies"][2]["groupLimits"] = [{"groupIds": ["SEARCH"], "maxCount": 1}]
    client = _client(ref=ref)
    [error] = [row.error for row in _sync(monkeypatch, client, out, apply=True).rows if row.error]
    assert "PHONE, PAD" in error and "placement_groups" in error
    with pytest.raises(ToolError, match="Unknown placement_groups: TABLET. This page has PAD, PHONE, SEARCH"):
        _sync(monkeypatch, client, out, apply=True, placement_groups=["TABLET"])
    assert client.writes == []
    rows = _sync(monkeypatch, client, out, apply=True, placement_groups=["PAD"]).rows
    assert [(row.placement_group, row.error) for row in rows] == [("PAD", None), ("SEARCH", None)]


def test_a_page_kind_missing_from_the_reference_data_is_said_so(out, monkeypatch):
    _art(out, "en-US", "header")
    client = _client(ref=_ref_data() | {"features": []})
    [row] = _sync(monkeypatch, client, out, apply=True).rows
    assert "offers no creative assets for this kind of page" in row.error


def test_an_archived_asset_stays_where_it_is_placed_and_is_not_placed_again(out, monkeypatch):
    _art(out, "en-US", "header")
    client = _client()
    _sync(monkeypatch, client, out, apply=True)
    for asset in client.assets.values():
        asset["state"] = "ARCHIVED"
    _art(out, "de-DE", "header")
    assert _actions(_sync(monkeypatch, client, out)) == [("de-DE", HEADER, "upload"), ("en-US", HEADER, "keep")]


def test_hostile_files_are_refused_rows(out, monkeypatch):
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    text_bomb = _art(out, "en-US", "header")
    text_bomb.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 3840, 1646, 8, 2, 0, 0, 0))
        + chunk(b"zTXt", b"a\0\0" + zlib.compress(b"x" * 5_000_000)) + chunk(b"IDAT", b"")
    )
    huge = out / "en-US" / "creative" / "search.mp4"
    huge.write_bytes(b"video")
    monkeypatch.setattr(previews, "PREVIEW_MAX_BYTES", 4)
    monkeypatch.setattr(previews, "run_ffprobe", lambda _path: pytest.fail("probed a file over the cap"))
    outside = out.parent.parent / "secret.png"
    Image.new("RGB", SIZES["universal"]).save(outside)
    (out / "en-US" / "creative" / "universal.png").symlink_to(outside)

    client = _client()
    errors = {row.file: row.error for row in _sync(monkeypatch, client, out, apply=True).rows}
    assert "not a readable image" in errors["header.png"]
    assert "over the 4-byte cap" in errors["search.mp4"]
    assert "outside the sync folder" in errors["universal.png"]
    assert client.writes == []


@pytest.mark.parametrize("target", [{"cpp": CPP_ID}, {"version": "ver-1"}, {"treatment": "treat-1"}])
def test_a_page_that_is_not_editable_is_refused_before_any_write(out, monkeypatch, target):
    _art(out, "en-US", "header")
    client = _client(
        cpp_state="APPROVED",
        experiments={"exp-1": {"app": "asc-777", "state": "APPROVED", "treatments": ["treat-1"]}},
    )
    with pytest.raises(ToolError, match="next App Store version, a Custom Product Page or a PPO treatment"):
        _sync(monkeypatch, client, out, target, apply=True)
    assert client.writes == []


def test_art_on_the_version_needs_a_confirmation_while_a_test_runs(out, monkeypatch):
    _art(out, "en-US", "header")
    client = _client(
        version_state="PREPARE_FOR_SUBMISSION",
        experiments={"exp-1": {"app": "asc-777", "state": "ACCEPTED", "treatments": []}},
    )
    assert "exp-1" in _sync(monkeypatch, client, out, {"version": "ver-1"}).warnings[0]
    with pytest.raises(ToolError, match="confirm_running_test"):
        _sync(monkeypatch, client, out, {"version": "ver-1"}, apply=True)
    assert client.writes == []
    result = _sync(monkeypatch, client, out, {"version": "ver-1"}, apply=True, confirm_running_test=True)
    assert result.applied and result.warnings


def test_a_treatment_of_a_draft_test_takes_art(out, monkeypatch):
    _art(out, "en-US", "header")
    client = _client(experiments={
        "exp-0": {"app": "asc-777", "state": "COMPLETED", "treatments": []},
        "exp-1": {"app": "asc-777", "state": "PREPARE_FOR_SUBMISSION", "treatments": ["treat-1"]},
    })
    assert _sync(monkeypatch, client, out, {"treatment": "treat-1"}, apply=True).applied
    [placed] = client.placed.values()
    assert placed["page_type"] == "appStoreVersionExperimentTreatmentLocalizations"


def test_list_shows_a_live_page_and_a_placement_of_another_app_is_not_deleted(out, monkeypatch):
    _art(out, "en-US", "header")
    client = _client()
    _sync(monkeypatch, client, out, apply=True)
    client.cpp_versions[CPP_ID][0]["attributes"]["state"] = "APPROVED"
    listed = _call(monkeypatch, client, "creative_assets_list", target={"cpp": CPP_ID})
    assert [(p.locale, p.placement_type, p.state) for p in listed.placements] == [("en-US", HEADER, STATE_OK)]
    assert (listed.state, listed.empty_locales) == ("APPROVED", ["de-DE", "fr-FR"])

    client.placed[listed.placements[0].id]["state"] = "PARENT_APPROVED"
    with pytest.raises(ToolError, match="on an approved page"):
        _call(monkeypatch, client, "creative_assets_delete", placement_id=listed.placements[0].id)
    client.placed[listed.placements[0].id]["state"] = STATE_OK

    for asset in client.assets.values():
        asset["library"] = "lib-other"
    with pytest.raises(ToolError, match="not found for this app"):
        _call(monkeypatch, client, "creative_assets_delete", placement_id=listed.placements[0].id)
    assert client.placed


def test_refdata_shows_only_creative_types_and_is_read_once(out, monkeypatch):
    client = _client()
    for _ in range(2):
        ref = _call(monkeypatch, client, "creative_assets_refdata")
    assert [t["placementTypeId"] for t in ref.placement_types] == [HEADER, SEARCH]
    assert {s["specId"] for s in ref.image_specs} == {"header", "search", "universal"}
    assert {p["placementType"] for f in ref.features for p in f["placementPolicies"]} == {HEADER, SEARCH}
    assert client.count("GET", "/appAssetLibraryRefData") == 1


def test_target_takes_exactly_one_page():
    for bad in ({}, {"cpp": "1", "version": "2"}):
        with pytest.raises(ValueError, match="exactly one"):
            creative.CreativeTarget(**bad)
