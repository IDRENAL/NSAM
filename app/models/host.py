import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class HostStatus(str, enum.Enum):
    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    NEW = "NEW"


class Host(Base, TimestampMixin):
    __tablename__ = "hosts"

    id: Mapped[int] = mapped_column(primary_key=True)
    network_id: Mapped[int] = mapped_column(
        ForeignKey("networks.id", ondelete="CASCADE"),
        nullable=False,
    )
    ip_address: Mapped[str] = mapped_column(INET, nullable=False)
    mac_address: Mapped[str | None] = mapped_column(String(17), nullable=True)
    hostname: Mapped[str | None] = mapped_column(String(255), nullable=True)
    os_info: Mapped[str | None] = mapped_column(String(255), nullable=True)
    vendor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[HostStatus] = mapped_column(
        Enum(HostStatus, name="host_status"),
        default=HostStatus.NEW,
        nullable=False,
    )
    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    network: Mapped["Network"] = relationship(back_populates="hosts")
    ports: Mapped[list["HostPort"]] = relationship(
        back_populates="host",
        cascade="all, delete-orphan",
    )
    scan_results: Mapped[list["ScanResult"]] = relationship(
        back_populates="host",
        cascade="all, delete-orphan",
    )
    change_events: Mapped[list["ChangeEvent"]] = relationship(
        back_populates="host",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_hosts_network_id_status", "network_id", "status"),
        Index("ix_hosts_mac_address", "mac_address"),
        Index(
            "uq_hosts_network_id_ip_address",
            "network_id",
            "ip_address",
            unique=True,
        ),
    )
