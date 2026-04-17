"""add change_events table

Revision ID: b9f28d415ac1
Revises: a7e3c9f120bb
Create Date: 2026-04-17 10:00:00.000000+00:00

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "b9f28d415ac1"
down_revision: str | None = "a7e3c9f120bb"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "change_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("network_id", sa.Integer(), nullable=False),
        sa.Column("host_id", sa.Integer(), nullable=False),
        sa.Column(
            "event_type",
            sa.Enum(
                "HOST_APPEARED",
                "HOST_DISAPPEARED",
                "PORT_OPENED",
                "PORT_CLOSED",
                "OS_CHANGED",
                name="change_event_type",
            ),
            nullable=False,
        ),
        sa.Column("old_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.Column(
            "detected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["host_id"], ["hosts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["network_id"], ["networks.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_change_events_network_id_detected_at",
        "change_events",
        ["network_id", "detected_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_change_events_network_id_detected_at",
        table_name="change_events",
    )
    op.drop_table("change_events")
    sa.Enum(name="change_event_type").drop(op.get_bind(), checkfirst=True)
