"""Initial WMS database migration.

Revision ID: 20260101_initial
Revises: (none)
Create Date: 2026-01-01 00:00:00.000000
"""
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "20260101_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS \"uuid-ossp\"")

    # Order matters: create parent tables first

    op.create_table(
        "warehouses",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(120), unique=True, nullable=False),
        sa.Column("address", sa.String(500), nullable=True),
        sa.Column("time_zone", sa.String(50), nullable=False, server_default="UTC"),
        sa.Column("operating_hours", sa.String(100), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="1"),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.TIMESTAMP(), server_default=sa.text("NOW()"), onupdate=sa.text("NOW()")),
        sa.CheckConstraint("length(operating_hours) IS NULL OR length(operating_hours) > 0", name="ck_wh_oh_len"),
        sa.UniqueConstraint("slug"),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("email", sa.String(254), unique=True, nullable=False),
        sa.Column("full_name", sa.String(200), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="1"),
        sa.Column("is_superuser", sa.Boolean(), server_default="0"),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.TIMESTAMP(), server_default=sa.text("NOW()"), onupdate=sa.text("NOW()")),
        sa.UniqueConstraint("email"),
    )

    op.create_table(
        "warehouse_members",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("warehouse_id", sa.UUID(), sa.ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(50), nullable=False),
        sa.Column("assigned_at", sa.TIMESTAMP(), server_default=sa.text("NOW()")),
        sa.Column("assigned_by", sa.UUID(), nullable=True),
        sa.UniqueConstraint("warehouse_id", "user_id", name="uq_wh_member"),
    )

    op.create_table(
        "products",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("sku", sa.String(50), unique=True, nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("upc", sa.String(30), unique=True, nullable=True),
        sa.Column("ean13", sa.String(30), unique=True, nullable=True),
        sa.Column("tracks_lot", sa.Boolean(), server_default="0"),
        sa.Column("tracks_expiry", sa.Boolean(), server_default="0"),
        sa.Column("tracks_serial", sa.Boolean(), server_default="0"),
        sa.Column("storage_class", sa.String(50), nullable=True),
        sa.Column("length", sa.Numeric(10, 3), nullable=True),
        sa.Column("width", sa.Numeric(10, 3), nullable=True),
        sa.Column("height", sa.Numeric(10, 3), nullable=True),
        sa.Column("cbm", sa.Numeric(10, 3), nullable=True),
        sa.Column("weight", sa.Numeric(10, 3), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default="1"),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("NOW()")),
        sa.CheckConstraint("length IS NULL OR length > 0", name="ck_product_len_pos"),
        sa.CheckConstraint("width IS NULL OR width > 0", name="ck_product_width_pos"),
        sa.CheckConstraint("height IS NULL OR height > 0", name="ck_product_height_pos"),
        sa.UniqueConstraint("sku"),
        sa.UniqueConstraint("upc"),
        sa.UniqueConstraint("ean13"),
    )

    op.create_table(
        "locations",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("warehouse_id", sa.UUID(), sa.ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("type", sa.String(50), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(50), nullable=False, server_default="ACTIVE"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("NOW()")),
        sa.CheckConstraint("capacity > 0", name="ck_loc_capacity_pos"),
        sa.UniqueConstraint("warehouse_id", "name", name="uq_loc_wh_name"),
    )

    op.create_table(
        "inventory_items",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("warehouse_id", sa.UUID(), sa.ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.UUID(), sa.ForeignKey("products.id", ondelete="SET NULL"), nullable=True),
        sa.Column("location_id", sa.UUID(), sa.ForeignKey("locations.id", ondelete="SET NULL"), nullable=True),
        sa.Column("quantity_each", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quantity_case", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("quantity_pallet", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lot_number", sa.String(100), nullable=True),
        sa.Column("batch_number", sa.String(100), nullable=True),
        sa.Column("serial_number", sa.String(100), nullable=True),
        sa.Column("expiry_date", sa.String(50), nullable=True),
        sa.Column("status", sa.String(50), nullable=False, server_default="AVAILABLE"),
        sa.Column("last_counted", sa.String(50), nullable=True),
        sa.Column("last_updated", sa.TIMESTAMP(), server_default=sa.text("NOW()"), onupdate=sa.text("NOW()")),
        sa.Column("version", sa.Integer(), server_default="1"),
        sa.UniqueConstraint("warehouse_id", "product_id", "location_id", name="uq_inv_wpl"),
        sa.CheckConstraint("quantity_each >= 0", name="ck_inv_qty_each"),
        sa.CheckConstraint("quantity_case >= 0", name="ck_inv_qty_case"),
        sa.CheckConstraint("quantity_pallet >= 0", name="ck_inv_qty_pallet"),
    )

    op.create_table(
        "inbound_orders",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("warehouse_id", sa.UUID(), sa.ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("po_reference", sa.String(100), nullable=True),
        sa.Column("asn_reference", sa.String(100), nullable=True),
        sa.Column("storer", sa.String(200), nullable=True),
        sa.Column("status", sa.String(50), nullable=False, server_default="PENDING"),
        sa.Column("expected_date", sa.String(50), nullable=True),
        sa.Column("received_date", sa.String(50), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.TIMESTAMP(), server_default=sa.text("NOW()"), onupdate=sa.text("NOW()")),
        
    )

    op.create_table(
        "inbound_lines",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("order_id", sa.UUID(), sa.ForeignKey("inbound_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.UUID(), nullable=False),
        sa.Column("quantity_ordered", sa.Integer(), nullable=False),
        sa.Column("quantity_received", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lot_number", sa.String(100), nullable=True),
        sa.Column("batch_number", sa.String(100), nullable=True),
        sa.Column("expiry_date", sa.String(50), nullable=True),
        sa.Column("status", sa.String(50), nullable=False, server_default="PENDING"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("NOW()")),
    )

    op.create_table(
        "outbound_orders",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("warehouse_id", sa.UUID(), sa.ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_number", sa.String(50), unique=True, nullable=False),
        sa.Column("customer_name", sa.String(200), nullable=True),
        sa.Column("storer", sa.String(200), nullable=True),
        sa.Column("status", sa.String(50), nullable=False, server_default="PENDING"),
        sa.Column("priority", sa.String(20), nullable=False, server_default="NORMAL"),
        sa.Column("picking_strategy", sa.String(50), nullable=True),
        sa.Column("total_quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_weight", sa.Numeric(10, 3), nullable=True),
        sa.Column("total_cbm", sa.Numeric(10, 3), nullable=True),
        sa.Column("shipped_date", sa.String(50), nullable=True),
        sa.Column("delivered_date", sa.String(50), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("NOW()")),
        sa.Column("updated_at", sa.TIMESTAMP(), server_default=sa.text("NOW()"), onupdate=sa.text("NOW()")),
        
    )

    op.create_table(
        "outbound_lines",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("order_id", sa.UUID(), sa.ForeignKey("outbound_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.UUID(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("location_id", sa.UUID(), sa.ForeignKey("locations.id"), nullable=True),
        sa.Column("pick_status", sa.String(50), nullable=False, server_default="NOT_PICKED"),
        sa.Column("pick_sequence", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("NOW()")),
    )

    op.create_table(
        "inventory_adjustments",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("warehouse_id", sa.UUID(), sa.ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.String(100), nullable=False),
        sa.Column("quantity_change", sa.Integer(), nullable=False),
        sa.Column("reference_type", sa.String(50), nullable=True),
        sa.Column("reference_id", sa.UUID(), nullable=True),
        sa.Column("created_by", sa.UUID(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(), server_default=sa.text("NOW()")),
        sa.CheckConstraint(
            "reason IN ('RECEIVE', 'DAMAGE', 'THEFT', 'EXPIRY', 'TRANSFER', "
            "'CORRECTION', 'RETURN', 'OTHER')",
            name="ck_adj_reason",
        ),
        sa.CheckConstraint("quantity_change != 0", name="ck_adj_qty_nonzero"),
        
        
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.UUID(), primary_key=True, server_default=sa.text("uuid_generate_v4()")),
        sa.Column("entity_type", sa.String(50), nullable=False),
        sa.Column("entity_id", sa.UUID(), nullable=False),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("changes", sa.Text(), nullable=True),
        sa.Column("performed_by", sa.UUID(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("performed_at", sa.TIMESTAMP(), server_default=sa.text("NOW()")),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(500), nullable=True),
        sa.Index("ix_audit_entity", "entity_type", "entity_id"),
        sa.Index("ix_audit_performed", "performed_by", "performed_at"),
    )


def downgrade() -> None:
    op.drop_table("audit_logs")
    op.drop_table("inventory_adjustments")
    op.drop_table("outbound_lines")
    op.drop_table("outbound_orders")
    op.drop_table("inbound_lines")
    op.drop_table("inbound_orders")
    op.drop_table("inventory_items")
    op.drop_table("locations")
    op.drop_table("products")
    op.drop_table("warehouse_members")
    op.drop_table("users")
    op.drop_table("warehouses")
