from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, LAZY_RAISE, TimestampMixin

if TYPE_CHECKING:
    from app.models.app import App


class PlayCredential(TimestampMixin, Base):
    __tablename__ = "play_credentials"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    client_email: Mapped[str] = mapped_column(String(320))
    private_key_id: Mapped[str] = mapped_column(String(255))
    private_key_encrypted: Mapped[str] = mapped_column(Text)

    apps: Mapped[list[App]] = relationship(
        back_populates="play_credential",
        cascade="all, delete-orphan",
        lazy=LAZY_RAISE,
    )

    def __repr__(self) -> str:
        return f"<PlayCredential id={self.id} name={self.name!r}>"


class PlayChange(TimestampMixin, Base):
    """Log of writes to Google Play.

    Commit the row before calling Google: Google keeps no copy of the values a
    write replaces, so this is the only place to restore them from.
    """

    __tablename__ = "play_changes"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    app_id: Mapped[int] = mapped_column(
        ForeignKey("apps.id", ondelete="CASCADE"), index=True,
    )
    kind: Mapped[str] = mapped_column(String(16))
    target: Mapped[str] = mapped_column(String(255))
    before: Mapped[dict[str, Any]] = mapped_column(JSON)
    after: Mapped[dict[str, Any]] = mapped_column(JSON)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)

    app: Mapped[App] = relationship(back_populates="play_changes", lazy=LAZY_RAISE)

    def __repr__(self) -> str:
        return f"<PlayChange id={self.id} kind={self.kind!r} target={self.target!r}>"
