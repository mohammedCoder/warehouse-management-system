"""Add client facilities and staff client access assignments.

Revision ID: 20261222_tenant_access
Revises: 20261221_cycle_counts
"""
from alembic import op
import sqlalchemy as sa


revision = "20261222_tenant_access"
down_revision = "20261221_cycle_counts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "customer_accounts",
        sa.Column(
            "time_zone",
            sa.String(length=50),
            server_default="Asia/Kuwait",
            nullable=False,
        ),
    )
    op.create_table(
        "customer_memberships",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("assigned_by", sa.UUID(), nullable=True),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customer_accounts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by"], ["users.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("user_id", "customer_id"),
    )
    op.create_table(
        "customer_facilities",
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("warehouse_id", sa.UUID(), nullable=False),
        sa.Column("assigned_by", sa.UUID(), nullable=True),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customer_accounts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["warehouse_id"], ["warehouses.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by"], ["users.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("customer_id", "warehouse_id"),
    )

    # Preserve the former global staff visibility for existing operator accounts.
    bind = op.get_bind()
    bind.execute(
        sa.text(
            """
            INSERT INTO customer_memberships (user_id, customer_id)
            SELECT u.id, c.id
            FROM users AS u CROSS JOIN customer_accounts AS c
            WHERE u.role = 'operator'
              AND NOT EXISTS (
                  SELECT 1 FROM customer_memberships AS cm
                  WHERE cm.user_id = u.id AND cm.customer_id = c.id
              )
            """
        )
    )
    bind.execute(
        sa.text(
            """
            INSERT INTO warehouse_members (id, warehouse_id, user_id, role)
            SELECT gen_random_uuid(), w.id, u.id, 'operator'
            FROM users AS u CROSS JOIN warehouses AS w
            WHERE u.role = 'operator'
              AND NOT EXISTS (
                  SELECT 1 FROM warehouse_members AS wm
                  WHERE wm.user_id = u.id AND wm.warehouse_id = w.id
              )
            """
        )
    )
    bind.execute(
        sa.text(
            """
            INSERT INTO customer_facilities (customer_id, warehouse_id)
            SELECT historical.customer_id, historical.warehouse_id
            FROM (
                SELECT p.customer_id, i.warehouse_id
                FROM inventory_items AS i
                JOIN products AS p ON p.id = i.product_id
                UNION
                SELECT customer_id, warehouse_id FROM inbound_orders
                UNION
                SELECT customer_id, warehouse_id FROM outbound_orders
            ) AS historical
            WHERE NOT EXISTS (
                SELECT 1 FROM customer_facilities AS cf
                WHERE cf.customer_id = historical.customer_id
                  AND cf.warehouse_id = historical.warehouse_id
            )
            """
        )
    )


def downgrade() -> None:
    op.drop_table("customer_facilities")
    op.drop_table("customer_memberships")
    op.drop_column("customer_accounts", "time_zone")
