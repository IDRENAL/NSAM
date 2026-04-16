from sqlalchemy import ForeignKey, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class ScanResult(Base, TimestampMixin):
    __tablename__ = "scan_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    scan_job_id: Mapped[int] = mapped_column(
        ForeignKey("scan_jobs.id", ondelete="CASCADE"),
        nullable=False,
    )
    host_id: Mapped[int] = mapped_column(
        ForeignKey("hosts.id", ondelete="CASCADE"),
        nullable=False,
    )
    ports_snapshot: Mapped[dict | list | None] = mapped_column(JSONB, nullable=True)

    scan_job: Mapped["ScanJob"] = relationship(back_populates="scan_results")
    host: Mapped["Host"] = relationship(back_populates="scan_results")

    __table_args__ = (
        Index("ix_scan_results_scan_job_id", "scan_job_id"),
        Index("ix_scan_results_host_id", "host_id"),
    )
