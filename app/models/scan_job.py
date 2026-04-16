import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class ScanJobStatus(str, enum.Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"


class ScanJob(Base, TimestampMixin):
    __tablename__ = "scan_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    network_id: Mapped[int] = mapped_column(
        ForeignKey("networks.id", ondelete="CASCADE"),
        nullable=False,
    )
    status: Mapped[ScanJobStatus] = mapped_column(
        Enum(ScanJobStatus, name="scan_job_status"),
        default=ScanJobStatus.PENDING,
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    hosts_found: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    network: Mapped["Network"] = relationship(back_populates="scan_jobs")
    scan_results: Mapped[list["ScanResult"]] = relationship(
        back_populates="scan_job",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_scan_jobs_network_id_status", "network_id", "status"),
    )
