"""MCP tools for reading and retrying clone operations.

``swap_iap`` / ``swap_subscription_product`` and the clone endpoints kick off
long multi-step operations. Without these an agent can start a swap and then
go blind — it has no way to read the per-step status or resume a partial
failure. Each tool delegates to the REST handler so the ownership gate and
the retry semantics stay in one place.
"""

from __future__ import annotations

from fastapi import HTTPException

from app.api.v1.clone import (
    get_clone_operation,
    list_clone_operations,
    retry_clone_operation,
)
from app.mcp.context import (
    current_user_claims,
    http_to_tool_error,
    resolve_app,
    session_scope,
)
from app.mcp.server import mcp
from app.schemas.clone import CloneOperationOut


@mcp.tool(name="clone_list_operations")
async def clone_list_operations(app_id: int) -> list[CloneOperationOut]:
    """List the app's 100 most recent clone/swap operations, newest first."""
    async with session_scope() as session:
        app = await resolve_app(app_id, session)
        try:
            return await list_clone_operations(
                app_id=app.id,
                current_user=current_user_claims(),
                session=session,
            )
        except HTTPException as exc:
            raise http_to_tool_error(exc) from exc


@mcp.tool(name="clone_get_operation")
async def clone_get_operation(app_id: int, op_id: int) -> CloneOperationOut:
    """Read one clone/swap operation — per-step status and any ASC errors."""
    async with session_scope() as session:
        app = await resolve_app(app_id, session)
        try:
            return await get_clone_operation(
                app_id=app.id, op_id=op_id,
                current_user=current_user_claims(), session=session,
            )
        except HTTPException as exc:
            raise http_to_tool_error(exc) from exc


@mcp.tool(name="clone_retry_operation")
async def clone_retry_operation(app_id: int, op_id: int) -> CloneOperationOut:
    """Finish a clone/swap for the same target productId.

    Run it after Apple approves the new product to move the RevenueCat packages:
    when the App Store Connect steps all completed, nothing is written at Apple.
    If only the archive is left, the retry runs just that. While the new product lacks
    the monthly plan in a country where the old one sells it, the old one stays on sale.
    After any other failed step the clone runs again and skips most of what exists, unless
    Apple has already approved the new product: then the call is refused and names the
    unfinished steps. Prices and the review screenshot of an in-app purchase do not
    count there: Apple approves none without them, so they were added by hand, and the
    step says to compare them with the old product. It is also refused while a clone onto the same productId is
    running. Ungated by design: it resumes an operation the user already
    consented to.
    """
    async with session_scope() as session:
        app = await resolve_app(app_id, session)
        try:
            return await retry_clone_operation(
                app_id=app.id, op_id=op_id,
                current_user=current_user_claims(), session=session,
            )
        except HTTPException as exc:
            raise http_to_tool_error(exc) from exc
