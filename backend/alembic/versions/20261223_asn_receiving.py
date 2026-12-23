"""Extend inbound orders for ASN receiving and discrepancy review.

Revision ID: 20261223_asn_receiving
Revises: 20261222_tenant_access
"""
from alembic import op
import sqlalchemy as sa


revision = "20261223_asn_receiving"
down_revision = "20261222_tenant_access"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "inbound_orders", sa.Column("expected_arrival", sa.String(50), nullable=True)
    )
    op.add_column(
        "inbound_orders", sa.Column("sender_name", sa.String(200), nullable=True)
    )
    op.add_column(
        "inbound_orders",
        sa.Column("transport_reference", sa.String(100), nullable=True),
    )
    op.add_column(
        "inbound_lines",
        sa.Column(
            "unit_of_measure",
            sa.String(20),
            server_default="EA",
            nullable=False,
        ),
    )
    op.create_index(
        "uq_inbound_customer_asn_reference",
        "inbound_orders",
        ["customer_id", "asn_reference"],
        unique=True,
        postgresql_where=sa.text("asn_reference IS NOT NULL"),
        sqlite_where=sa.text("asn_reference IS NOT NULL"),
    )
    op.create_table(
        "inbound_exceptions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("inbound_order_id", sa.UUID(), nullable=False),
        sa.Column("inbound_line_id", sa.UUID(), nullable=True),
        sa.Column("exception_type", sa.String(30), nullable=False),
        sa.Column("expected_quantity", sa.Integer(), nullable=False),
        sa.Column("actual_quantity", sa.Integer(), nullable=False),
        sa.Column(
            "disposition",
            sa.String(30),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("resolved_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "exception_type IN ('SHORT', 'OVER', 'DAMAGED', 'UNKNOWN', 'MISMATCH')",
            name="ck_inbound_exception_type",
        ),
        sa.CheckConstraint(
            "disposition IN ('PENDING', 'ACCEPT', 'QUARANTINE', 'REJECT', 'CLIENT_REVIEW')",
            name="ck_inbound_exception_disposition",
        ),
        sa.CheckConstraint(
            "expected_quantity >= 0 AND actual_quantity >= 0",
            name="ck_inbound_exception_quantities",
        ),
        sa.ForeignKeyConstraint(
            ["inbound_order_id"], ["inbound_orders.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["inbound_line_id"], ["inbound_lines.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_inbound_exceptions_order_disposition",
        "inbound_exceptions",
        ["inbound_order_id", "disposition"],
    )
    op.create_table(
        "logistic_units",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("warehouse_id", sa.UUID(), nullable=False),
        sa.Column("inbound_order_id", sa.UUID(), nullable=True),
        sa.Column("parent_id", sa.UUID(), nullable=True),
        sa.Column("sscc", sa.String(30), nullable=False),
        sa.Column("contents", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), server_default="EXPECTED", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('EXPECTED', 'RECEIVED', 'STORED', 'SHIPPED', 'CANCELLED')",
            name="ck_logistic_unit_status",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customer_accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["warehouse_id"], ["warehouses.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["inbound_order_id"], ["inbound_orders.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["logistic_units.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sscc", name="uq_logistic_units_sscc"),
    )


def downgrade() -> None:
    op.drop_table("logistic_units")
    op.drop_index(
        "ix_inbound_exceptions_order_disposition", table_name="inbound_exceptions"
    )
    op.drop_table("inbound_exceptions")
    op.drop_index(
        "uq_inbound_customer_asn_reference", table_name="inbound_orders"
    )
    op.drop_column("inbound_lines", "unit_of_measure")
    op.drop_column("inbound_orders", "transport_reference")
    op.drop_column("inbound_orders", "sender_name")
    op.drop_column("inbound_orders", "expected_arrival")
