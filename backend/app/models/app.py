from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, LAZY_RAISE, TimestampMixin

if TYPE_CHECKING:
    from app.models.competitor import CompetitorApp
    from app.models.credential import ASCCredential
    from app.models.iap import InAppPurchase
    from app.models.keyword import KeywordTracking
    from app.models.play import PlayChange, PlayCredential
    from app.models.revenuecat_credential import RevenueCatCredential
    from app.models.subscription import SubscriptionGroup


class App(TimestampMixin, Base):
    __tablename__ = "apps"
    __table_args__ = (
        CheckConstraint(
            "(credential_id IS NULL) <> (play_credential_id IS NULL)",
            name="ck_apps_one_store",
        ),
        UniqueConstraint("play_credential_id", "bundle_id", name="uq_apps_play_credential_bundle"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # NULL on Google Play apps. The Apple ownership check matches on it, which is
    # what makes every Apple route and MCP tool refuse a Play app.
    credential_id: Mapped[int | None] = mapped_column(
        ForeignKey("asc_credentials.id"), index=True, nullable=True,
    )
    play_credential_id: Mapped[int | None] = mapped_column(
        ForeignKey("play_credentials.id", name="fk_apps_play_credential_id"),
        index=True, nullable=True,
    )
    revenuecat_credential_id: Mapped[int | None] = mapped_column(
        ForeignKey("revenuecat_credentials.id"), index=True, nullable=True,
    )
    asc_app_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bundle_id: Mapped[str] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    platform: Mapped[str] = mapped_column(String(10))
    icon_url: Mapped[str | None] = mapped_column(String(1024), nullable=True)

    credential: Mapped[ASCCredential | None] = relationship(back_populates="apps", lazy=LAZY_RAISE)
    play_credential: Mapped[PlayCredential | None] = relationship(
        back_populates="apps", lazy=LAZY_RAISE,
    )
    revenuecat_credential: Mapped[RevenueCatCredential | None] = relationship(
        foreign_keys=[revenuecat_credential_id],
        lazy=LAZY_RAISE,
    )
    subscription_groups: Mapped[list[SubscriptionGroup]] = relationship(
        back_populates="app",
        cascade="all, delete-orphan",
        lazy=LAZY_RAISE,
    )
    iaps: Mapped[list[InAppPurchase]] = relationship(
        back_populates="app",
        cascade="all, delete-orphan",
        lazy=LAZY_RAISE,
    )
    keyword_trackings: Mapped[list[KeywordTracking]] = relationship(
        back_populates="app",
        cascade="all, delete-orphan",
        lazy=LAZY_RAISE,
    )
    competitors: Mapped[list[CompetitorApp]] = relationship(
        back_populates="app",
        cascade="all, delete-orphan",
        lazy=LAZY_RAISE,
    )
    play_changes: Mapped[list[PlayChange]] = relationship(
        back_populates="app",
        cascade="all, delete-orphan",
        lazy=LAZY_RAISE,
    )

    def __repr__(self) -> str:
        return f"<App id={self.id} name={self.name!r} bundle_id={self.bundle_id!r}>"
