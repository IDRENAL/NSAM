"""add unique index on hosts(network_id, ip_address)

Revision ID: a7e3c9f120bb
Revises: 617f670e5251
Create Date: 2026-04-17 09:00:00.000000+00:00

"""
from collections.abc import Sequence

from alembic import op

revision: str = "a7e3c9f120bb"
down_revision: str | None = "617f670e5251"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "uq_hosts_network_id_ip_address",
        "hosts",
        ["network_id", "ip_address"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("uq_hosts_network_id_ip_address", table_name="hosts")
