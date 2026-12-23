from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, LAZY_RAISE, TimestampMixin, UTCDateTime

if TYPE_CHECKING:
    from app.models.app import App


CLONE_NEW_NAME_MAX_LENGTH = 64


class CloneOperation(TimestampMixin, Base):
    """Tracks a sub/IAP clone-and-version-bump run.

    Persists per-step status so the UI can poll progress and so partial
    failures can be retried without re-running successful steps. The new
    productId is the natural idempotency key — re-running a finished
    operation is a no-op.
    """

    __tablename__ = "clone_operations"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    app_id: Mapped[int] = mapped_column(ForeignKey("apps.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source_kind: Mapped[str] = mapped_column(String(20))  # "subscription" | "iap"
    source_local_id: Mapped[int] = mapped_column()
    source_asc_id: Mapped[str] = mapped_column(String(255))
    source_product_id: Mapped[str] = mapped_column(String(255))
    target_product_id: Mapped[str] = mapped_column(String(255))
    target_asc_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    scope_json: Mapped[dict] = mapped_column(JSON)
    # NULL on rows created before these were stored; a retry reads NULL as
    # "do not rewire RevenueCat".
    swap_revenuecat: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    new_name: Mapped[str | None] = mapped_column(
        String(CLONE_NEW_NAME_MAX_LENGTH), nullable=True,
    )
    asc_steps_json: Mapped[dict] = mapped_column(JSON, default=dict)
    revenuecat_steps_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    error_log_json: Mapped[list] = mapped_column(JSON, default=list)
    completed_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime, nullable=True,
    )

    app: Mapped[App] = relationship(lazy=LAZY_RAISE)

    @classmethod
    def pending(
        cls,
        *,
        app_id: int,
        user_id: int,
        source_kind: str,
        source_local_id: int,
        source_asc_id: str,
        source_product_id: str,
        target_product_id: str,
        scope_json: dict,
        swap_revenuecat: bool,
        new_name: str | None,
    ) -> CloneOperation:
        return cls(
            app_id=app_id,
            user_id=user_id,
            source_kind=source_kind,
            source_local_id=source_local_id,
            source_asc_id=source_asc_id,
            source_product_id=source_product_id,
            target_product_id=target_product_id,
            scope_json=scope_json,
            swap_revenuecat=swap_revenuecat,
            new_name=new_name,
            asc_steps_json=[],
            revenuecat_steps_json=[],
            status="pending",
            error_log_json=[],
        )

    def __repr__(self) -> str:
        return (
            f"<CloneOperation id={self.id} kind={self.source_kind} "
            f"target={self.target_product_id!r} status={self.status}>"
        )
