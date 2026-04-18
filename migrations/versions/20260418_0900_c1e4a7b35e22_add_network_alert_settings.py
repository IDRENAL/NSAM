"""add network alert settings

Revision ID: c1e4a7b35e22
Revises: b9f28d415ac1
Create Date: 2026-04-18 09:00:00.000000+00:00

"""
from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

revision: str = "c1e4a7b35e22"
down_revision: str | None = "b9f28d415ac1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_DEFAULT_TYPES_SQL = (
    "ARRAY['HOST_APPEARED','HOST_DISAPPEARED',"
    "'PORT_OPENED','PORT_CLOSED','OS_CHANGED']::varchar[]"
)


def upgrade() -> None:
    op.add_column(
        "networks",
        sa.Column(
            "notify_on_types",
            sa.ARRAY(sa.String(length=32)),
            nullable=False,
            server_default=sa.text(_DEFAULT_TYPES_SQL),
        ),
    )
    op.add_column(
        "networks",
        sa.Column(
            "alert_email_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "networks",
        sa.Column(
            "alert_telegram_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )


def downgrade() -> None:
    op.drop_column("networks", "alert_telegram_enabled")
    op.drop_column("networks", "alert_email_enabled")
    op.drop_column("networks", "notify_on_types")
