"""Read + write ASC service for Customer Reviews and their responses."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.services.asc.client import ASCClient


# App Store Connect documents the response body cap as 5970 characters.
RESPONSE_BODY_MAX_LEN = 5970

# Without "response" Apple leaves out the link to the reply and the review looks unanswered.
_REVIEW_FIELDS = "rating,title,body,reviewerNickname,createdDate,territory,response"


def reply_in(payload: dict[str, Any]) -> tuple[str, str] | None:
    """Id and text of the reply in a ``get_review`` answer, pending ones too."""
    for resource in payload.get("included") or []:
        if resource.get("type") == "customerReviewResponses":
            return resource["id"], (resource.get("attributes") or {}).get("responseBody") or ""
    relationships = (payload.get("data") or {}).get("relationships") or {}
    linked = (relationships.get("response") or {}).get("data")
    return (linked["id"], "") if linked else None


class ASCReviewService:
    """Customer Reviews + customerReviewResponses CRUD against ASC.

    All reads return the raw JSON:API ``data`` shape so the route layer
    can serialize directly into Pydantic schemas. Writes return the
    resource dict.
    """

    def __init__(self, client: "ASCClient") -> None:
        self.client = client

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    async def list_reviews(
        self,
        asc_app_id: str,
        *,
        territory: str | None = None,
        rating: int | None = None,
        cursor: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        """List customer reviews for an app.

        Returns the raw single-page payload from ASC (``{data, included, links, meta}``)
        so the caller can pass back ``links.next`` cursor for pagination.

        Apple can filter only by published replies, not by pending ones, so the
        route layer filters ``has_response`` in memory after fetching. Because
        that filter is applied after pagination, a page that looked full-size on
        the wire can shrink (or even empty out) once filtered, while
        ``next_cursor`` still advances a full page at a time — this is a known UX
        quirk, not a data-loss bug.
        """
        params: dict[str, Any] = {
            "limit": min(max(limit, 1), 200),
            "include": "response",
            "sort": "-createdDate",
            "fields[customerReviews]": _REVIEW_FIELDS,
            "fields[customerReviewResponses]": (
                "responseBody,lastModifiedDate,state"
            ),
        }
        if territory:
            params["filter[territory]"] = territory.upper()
        if rating is not None:
            params["filter[rating]"] = str(rating)
        if cursor:
            params["cursor"] = cursor

        return await self.client._get(
            f"/apps/{asc_app_id}/customerReviews", params=params,
        )

    async def get_review(self, review_id: str) -> dict[str, Any]:
        """Fetch a single review with its response (if any)."""
        return await self.client._get(
            f"/customerReviews/{review_id}",
            params={
                "include": "response",
                "fields[customerReviews]": _REVIEW_FIELDS,
                "fields[customerReviewResponses]": (
                    "responseBody,lastModifiedDate,state"
                ),
            },
        )

    # ------------------------------------------------------------------
    # Writes (response CRUD)
    # ------------------------------------------------------------------

    async def create_response(
        self, review_id: str, body: str,
    ) -> dict[str, Any]:
        """Publish the reply to a review. Apple overwrites the one it has, if any."""
        payload = {
            "data": {
                "type": "customerReviewResponses",
                "attributes": {"responseBody": body},
                "relationships": {
                    "review": {
                        "data": {"type": "customerReviews", "id": review_id},
                    },
                },
            },
        }
        result = await self.client._post(
            "/customerReviewResponses", json=payload,
        )
        return result.get("data", {})

    async def delete_response(self, response_id: str) -> None:
        """Remove a response — Apple wipes it from the listing."""
        await self.client._delete(f"/customerReviewResponses/{response_id}")
