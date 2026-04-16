from sqlalchemy import ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin


class HostPort(Base, TimestampMixin):
    __tablename__ = "host_ports"

    id: Mapped[int] = mapped_column(primary_key=True)
    host_id: Mapped[int] = mapped_column(
        ForeignKey("hosts.id", ondelete="CASCADE"),
        nullable=False,
    )
    port: Mapped[int] = mapped_column(Integer, nullable=False)
    protocol: Mapped[str] = mapped_column(String(16), nullable=False)
    service: Mapped[str | None] = mapped_column(String(255), nullable=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    version: Mapped[str | None] = mapped_column(String(255), nullable=True)

    host: Mapped["Host"] = relationship(back_populates="ports")

    __table_args__ = (
        Index("ix_host_ports_host_id", "host_id"),
        Index(
            "uq_host_ports_host_port_protocol",
            "host_id",
            "port",
            "protocol",
            unique=True,
        ),
    )
