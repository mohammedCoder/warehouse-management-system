"""Add inbound receipt idempotency and per-key API rate limits.

Revision ID: 20261229_receipt_rate_limits
Revises: 20261228_pick_scan_retries
"""
from alembic import op
import sqlalchemy as sa


revision = "20261229_receipt_rate_limits"
down_revision = "20261228_pick_scan_retries"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "integration_credentials",
        sa.Column(
            "rate_limit_per_minute",
            sa.Integer(),
            nullable=False,
            server_default="120",
        ),
    )
    op.add_column(
        "integration_credentials",
        sa.Column("rate_window_start", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "integration_credentials",
        sa.Column(
            "rate_window_requests",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.create_check_constraint(
        "ck_integration_rate_limit_positive",
        "integration_credentials",
        "rate_limit_per_minute > 0",
    )
    op.create_check_constraint(
        "ck_integration_rate_window_nonnegative",
        "integration_credentials",
        "rate_window_requests >= 0",
    )
    op.create_table(
        "inbound_receipt_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("inbound_order_id", sa.UUID(), nullable=False),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["inbound_order_id"], ["inbound_orders.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "inbound_order_id", "request_id", name="uq_inbound_receipt_request"
        ),
    )
    op.create_index(
        "ix_inbound_receipt_order_created",
        "inbound_receipt_events",
        ["inbound_order_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_inbound_receipt_order_created", table_name="inbound_receipt_events"
    )
    op.drop_table("inbound_receipt_events")
    op.drop_constraint(
        "ck_integration_rate_window_nonnegative",
        "integration_credentials",
        type_="check",
    )
    op.drop_constraint(
        "ck_integration_rate_limit_positive",
        "integration_credentials",
        type_="check",
    )
    op.drop_column("integration_credentials", "rate_window_requests")
    op.drop_column("integration_credentials", "rate_window_start")
    op.drop_column("integration_credentials", "rate_limit_per_minute")
