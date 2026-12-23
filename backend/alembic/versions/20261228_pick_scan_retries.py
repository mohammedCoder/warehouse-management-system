"""Persist scan request ids to make warehouse picking safely retryable.

Revision ID: 20261228_pick_scan_retries
Revises: 20261227_client_integrations
"""
from alembic import op
import sqlalchemy as sa


revision = "20261228_pick_scan_retries"
down_revision = "20261227_client_integrations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "outbound_pick_scan_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("outbound_order_id", sa.UUID(), nullable=False),
        sa.Column("request_id", sa.UUID(), nullable=False),
        sa.Column("location_code", sa.String(100), nullable=False),
        sa.Column("product_code", sa.String(100), nullable=False),
        sa.Column("lot_number", sa.String(100), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("quantity > 0", name="ck_outbound_pick_scan_quantity"),
        sa.ForeignKeyConstraint(
            ["outbound_order_id"], ["outbound_orders.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "outbound_order_id", "request_id", name="uq_outbound_pick_request"
        ),
    )
    op.create_index(
        "ix_outbound_pick_scan_order_created",
        "outbound_pick_scan_events",
        ["outbound_order_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_outbound_pick_scan_order_created",
        table_name="outbound_pick_scan_events",
    )
    op.drop_table("outbound_pick_scan_events")
