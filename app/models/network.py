from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, text
from sqlalchemy.dialects.postgresql import ARRAY, CIDR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.change_event import ChangeEventType

DEFAULT_NOTIFY_ON_TYPES: tuple[str, ...] = tuple(t.value for t in ChangeEventType)


class Network(Base, TimestampMixin):
    __tablename__ = "networks"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    subnet: Mapped[str] = mapped_column(CIDR, nullable=False)
    scan_interval_min: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_scanned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    notify_on_types: Mapped[list[str]] = mapped_column(
        ARRAY(String(32)),
        nullable=False,
        default=list(DEFAULT_NOTIFY_ON_TYPES),
        server_default=text(
            "ARRAY["
            + ",".join(f"'{v}'" for v in DEFAULT_NOTIFY_ON_TYPES)
            + "]::varchar[]"
        ),
    )
    alert_email_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    alert_telegram_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    user: Mapped["User"] = relationship(back_populates="networks")
    hosts: Mapped[list["Host"]] = relationship(
        back_populates="network",
        cascade="all, delete-orphan",
    )
    scan_jobs: Mapped[list["ScanJob"]] = relationship(
        back_populates="network",
        cascade="all, delete-orphan",
    )
    change_events: Mapped[list["ChangeEvent"]] = relationship(
        back_populates="network",
        cascade="all, delete-orphan",
    )
