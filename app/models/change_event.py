import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ChangeEventType(str, enum.Enum):
    HOST_APPEARED = "HOST_APPEARED"
    HOST_DISAPPEARED = "HOST_DISAPPEARED"
    PORT_OPENED = "PORT_OPENED"
    PORT_CLOSED = "PORT_CLOSED"
    OS_CHANGED = "OS_CHANGED"


class ChangeEvent(Base):
    __tablename__ = "change_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    network_id: Mapped[int] = mapped_column(
        ForeignKey("networks.id", ondelete="CASCADE"),
        nullable=False,
    )
    host_id: Mapped[int] = mapped_column(
        ForeignKey("hosts.id", ondelete="CASCADE"),
        nullable=False,
    )
    event_type: Mapped[ChangeEventType] = mapped_column(
        Enum(ChangeEventType, name="change_event_type"),
        nullable=False,
    )
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    detected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    network: Mapped["Network"] = relationship(back_populates="change_events")
    host: Mapped["Host"] = relationship(back_populates="change_events")

    __table_args__ = (
        Index("ix_change_events_network_id_detected_at", "network_id", "detected_at"),
    )
