"""Guard (bugs 060, 063): no REST route or MCP tool shows an upstream's raw error text.

An Apple failure reaches the user as ``asc_http_exception(exc)`` (REST) or
``asc_error_detail(exc)`` (MCP): a rejected key becomes the "add a new
.p8" hint and a network failure fixed text with a 504. Apple Ads, RevenueCat and
Google Play have the same pair.
"""
from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import HTTPException, status

from app.api.v1.cpp import _asc_502
from app.services.asc.errors import ASC_KEY_REJECTED_DETAIL, ASCAPIError
from tests._async_harness import run_async

APP_ROOT = Path(__file__).resolve().parent.parent / "app"
GUARDED_PACKAGES = ("api", "mcp")
MIN_GUARDED_SOURCES = 20
# Their str() is the upstream's own text; RevenueCatAPIError's is made for users.
RAW_ERRORS = {"ASCAPIError", "ASAAPIError", "PlayAPIError"}
UPSTREAM_ERRORS = RAW_ERRORS | {"RevenueCatAPIError"}
RAW_TEXT_ATTRIBUTES = {"message", "body", "response_body"}


def _is_log_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "logger"
    )


def _names(node: ast.AST | None) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} if node else set()


def _errors_in_scope(tree: ast.AST) -> Iterator[tuple[str | None, set[str], list[ast.stmt]]]:
    """Name, types and code of every caught error and of every upstream error passed to a helper."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            yield node.name, _names(node.type), node.body
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            for arg in (*node.args.args, *node.args.kwonlyargs):
                if (types := _names(arg.annotation)) & UPSTREAM_ERRORS:
                    yield arg.arg, types, node.body


def _raw_texts(name: str | None, types: set[str], body: list[ast.stmt]) -> list[int]:
    """Lines of ``body`` that use the raw text of the error ``name`` anywhere but in a log call."""
    raw = types & RAW_ERRORS

    def is_error(node: ast.AST) -> bool:
        return isinstance(node, ast.Name) and node.id == name

    def visit(node: ast.AST) -> list[int]:
        if _is_log_call(node):
            return []
        shown = (isinstance(node, ast.Attribute) and node.attr in RAW_TEXT_ATTRIBUTES and is_error(node.value)) or (
            raw
            and (
                (isinstance(node, ast.FormattedValue) and is_error(node.value))
                or (isinstance(node, ast.Call) and getattr(node.func, "id", "") == "str" and any(map(is_error, node.args)))
            )
        )
        return ([node.lineno] if shown else []) + [n for child in ast.iter_child_nodes(node) for n in visit(child)]

    return [line for statement in body for line in visit(statement)]


def test_no_route_or_tool_shows_an_upstreams_raw_text():
    sources = [
        path
        for package in GUARDED_PACKAGES
        for path in sorted((APP_ROOT / package).rglob("*.py"))
    ]
    assert len(sources) > MIN_GUARDED_SOURCES, f"expected the api and mcp trees, got {len(sources)} files"

    offenders = [
        f"{path.relative_to(APP_ROOT.parent)}:{line}"
        for path in sources
        for error in _errors_in_scope(ast.parse(path.read_text(encoding="utf-8")))
        for line in _raw_texts(*error)
    ]
    assert not offenders, f"use the upstream's *_http_exception or *_error_detail: {offenders}"


def test_an_apple_401_from_a_cpp_route_is_a_502_with_the_key_hint():
    async def reject() -> None:
        async with _asc_502():
            raise ASCAPIError(status.HTTP_401_UNAUTHORIZED, {"errors": [{"detail": "NOT_AUTHORIZED"}]})

    with pytest.raises(HTTPException) as exc_info:
        run_async(reject())

    assert exc_info.value.status_code == status.HTTP_502_BAD_GATEWAY
    assert exc_info.value.detail == ASC_KEY_REJECTED_DETAIL
