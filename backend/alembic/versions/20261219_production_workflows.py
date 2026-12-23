"""Add secure sessions, customer ownership, and inventory workflow support.

Revision ID: 20261219_workflows
Revises: 20260101_initial
"""
import sqlalchemy as sa
from alembic import op


revision = "20261219_workflows"
down_revision = "20260101_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_accounts",
        sa.Column(
            "id",
            sa.UUID(),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("name", sa.String(200), nullable=False, unique=True),
        sa.Column("code", sa.String(50), nullable=False, unique=True),
        sa.Column("contact_email", sa.String(254), nullable=True),
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), server_default=sa.text("now()")),
    )
    op.execute(
        "INSERT INTO customer_accounts (name, code) "
        "VALUES ('General Storer', 'GENERAL')"
    )
    general_customer = sa.text(
        "SELECT id FROM customer_accounts WHERE code = 'GENERAL'"
    )

    op.add_column(
        "users",
        sa.Column("password_hash", sa.String(255), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "role", sa.String(30), nullable=False, server_default="operator"
        ),
    )
    op.add_column("users", sa.Column("customer_id", sa.UUID(), nullable=True))
    op.execute("UPDATE users SET password_hash = '' WHERE password_hash IS NULL")
    op.alter_column("users", "password_hash", nullable=False)
    op.create_foreign_key(
        "fk_users_customer_id",
        "users",
        "customer_accounts",
        ["customer_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        "ck_users_role", "users", "role IN ('admin', 'operator', 'customer')"
    )

    op.add_column("products", sa.Column("customer_id", sa.UUID(), nullable=True))
    op.execute(
        "UPDATE products SET customer_id = "
        f"({general_customer}) WHERE customer_id IS NULL"
    )
    op.alter_column("products", "customer_id", nullable=False)
    op.create_foreign_key(
        "fk_products_customer_id",
        "products",
        "customer_accounts",
        ["customer_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_products_customer_sku", "products", ["customer_id", "sku"])

    for table in ("inbound_orders", "outbound_orders"):
        op.add_column(table, sa.Column("customer_id", sa.UUID(), nullable=True))
        op.add_column(table, sa.Column("created_by", sa.UUID(), nullable=True))
        op.execute(
            f"UPDATE {table} SET customer_id = ({general_customer}) "
            "WHERE customer_id IS NULL"
        )
        op.alter_column(table, "customer_id", nullable=False)
        op.create_foreign_key(
            f"fk_{table}_customer_id",
            table,
            "customer_accounts",
            ["customer_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        op.create_foreign_key(
            f"fk_{table}_created_by",
            table,
            "users",
            ["created_by"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_index(f"ix_{table}_customer_id", table, ["customer_id"])

    op.add_column(
        "inventory_items",
        sa.Column(
            "allocated_quantity",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.execute("UPDATE inventory_items SET lot_number = '' WHERE lot_number IS NULL")
    op.drop_constraint("uq_inv_wpl", "inventory_items", type_="unique")
    op.alter_column(
        "inventory_items",
        "lot_number",
        existing_type=sa.String(length=100),
        nullable=False,
        server_default="",
    )
    op.create_unique_constraint(
        "uq_inv_wpl_lot",
        "inventory_items",
        ["warehouse_id", "product_id", "location_id", "lot_number"],
    )
    op.create_check_constraint(
        "ck_inv_allocated_quantity",
        "inventory_items",
        "allocated_quantity >= 0 AND allocated_quantity <= quantity_each",
    )

    op.add_column(
        "outbound_lines",
        sa.Column(
            "quantity_picked", sa.Integer(), nullable=False, server_default="0"
        ),
    )
    op.add_column(
        "inbound_lines", sa.Column("location_id", sa.UUID(), nullable=True)
    )
    op.create_foreign_key(
        "fk_inbound_lines_location_id",
        "inbound_lines",
        "locations",
        ["location_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        "fk_inbound_lines_product_id",
        "inbound_lines",
        "products",
        ["product_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_outbound_lines_product_id",
        "outbound_lines",
        "products",
        ["product_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_outbound_line_quantity_picked",
        "outbound_lines",
        "quantity_picked >= 0 AND quantity_picked <= quantity",
    )
    op.create_table(
        "outbound_allocations",
        sa.Column(
            "id",
            sa.UUID(),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("outbound_line_id", sa.UUID(), nullable=False),
        sa.Column("inventory_item_id", sa.UUID(), nullable=False),
        sa.Column("quantity_allocated", sa.Integer(), nullable=False),
        sa.Column(
            "quantity_picked", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.ForeignKeyConstraint(
            ["outbound_line_id"], ["outbound_lines.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["inventory_item_id"], ["inventory_items.id"], ondelete="RESTRICT"
        ),
        sa.UniqueConstraint(
            "outbound_line_id",
            "inventory_item_id",
            name="uq_outbound_alloc_line_stock",
        ),
        sa.CheckConstraint(
            "quantity_allocated > 0 AND quantity_picked >= 0 "
            "AND quantity_picked <= quantity_allocated",
            name="ck_outbound_allocation_quantity",
        ),
    )
    op.create_index(
        "ix_outbound_allocations_inventory_item",
        "outbound_allocations",
        ["inventory_item_id"],
    )

    op.create_table(
        "user_sessions",
        sa.Column(
            "id",
            sa.UUID(),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])

    op.create_table(
        "inventory_movements",
        sa.Column(
            "id",
            sa.UUID(),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("warehouse_id", sa.UUID(), nullable=False),
        sa.Column("product_id", sa.UUID(), nullable=False),
        sa.Column("location_id", sa.UUID(), nullable=True),
        sa.Column("quantity_change", sa.Integer(), nullable=False),
        sa.Column("movement_type", sa.String(40), nullable=False),
        sa.Column("reference_type", sa.String(40), nullable=True),
        sa.Column("reference_id", sa.UUID(), nullable=True),
        sa.Column("performed_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["warehouse_id"], ["warehouses.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["product_id"], ["products.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["location_id"], ["locations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["performed_by"], ["users.id"], ondelete="SET NULL"
        ),
        sa.CheckConstraint("quantity_change != 0", name="ck_movement_nonzero"),
    )
    op.create_index(
        "ix_inventory_movements_product_created",
        "inventory_movements",
        ["product_id", "created_at"],
    )
    op.create_index(
        "ix_inventory_movements_reference",
        "inventory_movements",
        ["reference_type", "reference_id"],
    )


def downgrade() -> None:
    op.drop_table("inventory_movements")
    op.drop_table("user_sessions")
    op.drop_index(
        "ix_outbound_allocations_inventory_item", table_name="outbound_allocations"
    )
    op.drop_table("outbound_allocations")
    op.drop_constraint(
        "ck_outbound_line_quantity_picked", "outbound_lines", type_="check"
    )
    op.drop_constraint("fk_outbound_lines_product_id", "outbound_lines", type_="foreignkey")
    op.drop_constraint("fk_inbound_lines_product_id", "inbound_lines", type_="foreignkey")
    op.drop_constraint(
        "fk_inbound_lines_location_id", "inbound_lines", type_="foreignkey"
    )
    op.drop_column("inbound_lines", "location_id")
    op.drop_column("outbound_lines", "quantity_picked")
    op.drop_constraint(
        "ck_inv_allocated_quantity", "inventory_items", type_="check"
    )
    op.drop_constraint("uq_inv_wpl_lot", "inventory_items", type_="unique")
    op.alter_column(
        "inventory_items",
        "lot_number",
        existing_type=sa.String(length=100),
        nullable=True,
        server_default=None,
    )
    op.create_unique_constraint(
        "uq_inv_wpl",
        "inventory_items",
        ["warehouse_id", "product_id", "location_id"],
    )
    op.drop_column("inventory_items", "allocated_quantity")
    for table in ("inbound_orders", "outbound_orders"):
        op.drop_index(f"ix_{table}_customer_id", table_name=table)
        op.drop_constraint(f"fk_{table}_created_by", table, type_="foreignkey")
        op.drop_constraint(f"fk_{table}_customer_id", table, type_="foreignkey")
        op.drop_column(table, "created_by")
        op.drop_column(table, "customer_id")
    op.drop_index("ix_products_customer_sku", table_name="products")
    op.drop_constraint("fk_products_customer_id", "products", type_="foreignkey")
    op.drop_column("products", "customer_id")
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.drop_constraint("fk_users_customer_id", "users", type_="foreignkey")
    op.drop_column("users", "customer_id")
    op.drop_column("users", "role")
    op.drop_column("users", "password_hash")
    op.drop_table("customer_accounts")
