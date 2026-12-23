from fastmcp.exceptions import ToolError

DEFAULT_PAGE = 100
MAX_PAGE = 500


def require_page(limit: int, offset: int) -> None:
    if not 1 <= limit <= MAX_PAGE:
        raise ToolError(f"limit must be between 1 and {MAX_PAGE}")
    if offset < 0:
        raise ToolError("offset must be 0 or more")
