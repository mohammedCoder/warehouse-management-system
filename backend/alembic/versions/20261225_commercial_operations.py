"""Add delivery outcome and 3PL billing records.

Revision ID: 20261225_commercial_operations
Revises: 20261224_fulfillment_returns
"""
from alembic import op
import sqlalchemy as sa


revision = "20261225_commercial_operations"
down_revision = "20261224_fulfillment_returns"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "outbound_orders",
        sa.Column("cod_amount", sa.Numeric(12, 3), nullable=True),
    )
    op.add_column(
        "outbound_orders", sa.Column("cod_currency", sa.String(3), nullable=True)
    )
    op.add_column(
        "outbound_orders",
        sa.Column(
            "cod_status",
            sa.String(20),
            nullable=False,
            server_default="NOT_APPLICABLE",
        ),
    )
    op.create_check_constraint(
        "ck_outbound_cod_details",
        "outbound_orders",
        "(cod_amount IS NULL AND cod_currency IS NULL AND cod_status = 'NOT_APPLICABLE') "
        "OR (cod_amount > 0 AND cod_currency IS NOT NULL AND "
        "cod_status IN ('UNCOLLECTED', 'COLLECTED', 'SETTLED'))",
    )
    op.create_table(
        "delivery_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("outbound_order_id", sa.UUID(), nullable=False),
        sa.Column("event_type", sa.String(30), nullable=False),
        sa.Column("source_reference", sa.String(120), nullable=True),
        sa.Column("failure_reason", sa.String(500), nullable=True),
        sa.Column("collection_reference", sa.String(120), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.CheckConstraint(
            "event_type IN ('ATTEMPT', 'FAILED', 'DELIVERED', 'COD_COLLECTED', 'COD_SETTLED')",
            name="ck_delivery_event_type",
        ),
        sa.ForeignKeyConstraint(
            ["outbound_order_id"], ["outbound_orders.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "outbound_order_id",
            "source_reference",
            name="uq_delivery_order_source_reference",
        ),
    )

    op.create_table(
        "billing_rates",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("unit", sa.String(20), nullable=False),
        sa.Column("unit_rate", sa.Numeric(12, 3), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("unit_rate >= 0", name="ck_billing_rate_nonnegative"),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_billing_rate_period",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customer_accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "customer_id",
            "event_type",
            "unit",
            "effective_from",
            name="uq_billing_rate_effective_version",
        ),
    )
    op.create_table(
        "billable_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("warehouse_id", sa.UUID(), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("source_type", sa.String(40), nullable=False),
        sa.Column("source_id", sa.UUID(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(20), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("rate_id", sa.UUID(), nullable=True),
        sa.Column("unit_rate", sa.Numeric(12, 3), nullable=True),
        sa.Column("currency", sa.String(3), nullable=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="NEEDS_RATE"),
        sa.Column("review_reason", sa.String(500), nullable=True),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("quantity > 0", name="ck_billable_event_quantity"),
        sa.CheckConstraint(
            "status IN ('NEEDS_RATE', 'PENDING', 'APPROVED', 'DISPUTED', 'FINALIZED')",
            name="ck_billable_event_status",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customer_accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["warehouse_id"], ["warehouses.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["rate_id"], ["billing_rates.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "customer_id",
            "source_type",
            "source_id",
            "event_type",
            name="uq_billable_source_event",
        ),
    )
    op.create_index(
        "ix_billable_events_client_period",
        "billable_events",
        ["customer_id", "occurred_at", "status"],
    )
    op.create_table(
        "billing_runs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="DRAFT"),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("period_end >= period_start", name="ck_billing_run_period"),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'FINALIZED')", name="ck_billing_run_status"
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customer_accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "billing_run_lines",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("billing_run_id", sa.UUID(), nullable=False),
        sa.Column("billable_event_id", sa.UUID(), nullable=False),
        sa.Column("rate_id", sa.UUID(), nullable=False),
        sa.Column("rate_version", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(20), nullable=False),
        sa.Column("unit_rate", sa.Numeric(12, 3), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("amount", sa.Numeric(12, 3), nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_billing_run_line_quantity"),
        sa.ForeignKeyConstraint(
            ["billing_run_id"], ["billing_runs.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["billable_event_id"], ["billable_events.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["rate_id"], ["billing_rates.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "billable_event_id", name="uq_billing_run_line_event_once"
        ),
    )


def downgrade() -> None:
    op.drop_table("billing_run_lines")
    op.drop_table("billing_runs")
    op.drop_index("ix_billable_events_client_period", table_name="billable_events")
    op.drop_table("billable_events")
    op.drop_table("billing_rates")
    op.drop_table("delivery_events")
    op.drop_constraint(
        "ck_outbound_cod_details", "outbound_orders", type_="check"
    )
    op.drop_column("outbound_orders", "cod_status")
    op.drop_column("outbound_orders", "cod_currency")
    op.drop_column("outbound_orders", "cod_amount")
