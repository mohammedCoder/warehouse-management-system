"""Add scan-led fulfillment and returns.

Revision ID: 20261224_fulfillment_returns
Revises: 20261223_asn_receiving
"""
from alembic import op
import sqlalchemy as sa


revision = "20261224_fulfillment_returns"
down_revision = "20261223_asn_receiving"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "outbound_orders", sa.Column("client_reference", sa.String(100), nullable=True)
    )
    op.add_column(
        "outbound_orders", sa.Column("carrier", sa.String(100), nullable=True)
    )
    op.add_column(
        "outbound_orders", sa.Column("carrier_service", sa.String(100), nullable=True)
    )
    op.add_column(
        "outbound_orders",
        sa.Column("tracking_reference", sa.String(150), nullable=True),
    )
    op.create_unique_constraint(
        "uq_outbound_client_reference",
        "outbound_orders",
        ["customer_id", "client_reference"],
    )

    op.drop_constraint("uq_inv_wpl_lot", "inventory_items", type_="unique")
    op.create_unique_constraint(
        "uq_inv_wpl_lot",
        "inventory_items",
        ["warehouse_id", "product_id", "location_id", "lot_number", "status"],
    )

    op.create_table(
        "return_orders",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("warehouse_id", sa.UUID(), nullable=False),
        sa.Column("outbound_order_id", sa.UUID(), nullable=True),
        sa.Column("rma_reference", sa.String(100), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="OPEN"),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('OPEN', 'INSPECTING', 'COMPLETED', 'CANCELLED')",
            name="ck_return_order_status",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customer_accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["warehouse_id"], ["warehouses.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["outbound_order_id"], ["outbound_orders.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "customer_id", "rma_reference", name="uq_return_client_rma"
        ),
    )
    op.create_index(
        "ix_return_orders_warehouse_status", "return_orders", ["warehouse_id", "status"]
    )
    op.create_table(
        "return_lines",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("return_order_id", sa.UUID(), nullable=False),
        sa.Column("product_id", sa.UUID(), nullable=False),
        sa.Column("outbound_line_id", sa.UUID(), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column(
            "received_quantity", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("lot_number", sa.String(100), nullable=False, server_default=""),
        sa.Column(
            "disposition", sa.String(20), nullable=False, server_default="PENDING"
        ),
        sa.Column("location_id", sa.UUID(), nullable=True),
        sa.Column("inspection_note", sa.Text(), nullable=True),
        sa.Column("inspected_by", sa.UUID(), nullable=True),
        sa.Column("inspected_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("quantity > 0", name="ck_return_line_quantity"),
        sa.CheckConstraint(
            "received_quantity >= 0 AND received_quantity <= quantity",
            name="ck_return_line_received_quantity",
        ),
        sa.CheckConstraint(
            "disposition IN ('PENDING', 'RESTOCK', 'QUARANTINE', 'REPAIR', 'DISPOSE')",
            name="ck_return_line_disposition",
        ),
        sa.ForeignKeyConstraint(
            ["return_order_id"], ["return_orders.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["outbound_line_id"], ["outbound_lines.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["location_id"], ["locations.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["inspected_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_return_lines_order_disposition",
        "return_lines",
        ["return_order_id", "disposition"],
    )


def downgrade() -> None:
    op.drop_index("ix_return_lines_order_disposition", table_name="return_lines")
    op.drop_table("return_lines")
    op.drop_index("ix_return_orders_warehouse_status", table_name="return_orders")
    op.drop_table("return_orders")
    op.drop_constraint("uq_inv_wpl_lot", "inventory_items", type_="unique")
    op.create_unique_constraint(
        "uq_inv_wpl_lot",
        "inventory_items",
        ["warehouse_id", "product_id", "location_id", "lot_number"],
    )
    op.drop_constraint(
        "uq_outbound_client_reference", "outbound_orders", type_="unique"
    )
    op.drop_column("outbound_orders", "tracking_reference")
    op.drop_column("outbound_orders", "carrier_service")
    op.drop_column("outbound_orders", "carrier")
    op.drop_column("outbound_orders", "client_reference")
