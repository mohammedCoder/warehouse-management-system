"""Add blind cycle counting and approval workflow.

Revision ID: 20261221_cycle_counts
Revises: 20261220_warehouse_codes
"""
import sqlalchemy as sa
from alembic import op


revision = "20261221_cycle_counts"
down_revision = "20261220_warehouse_codes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cycle_count_tasks",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("warehouse_id", sa.UUID(), nullable=False),
        sa.Column("customer_id", sa.UUID(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default="IN_PROGRESS",
            nullable=False,
        ),
        sa.Column(
            "blind_count", sa.Boolean(), server_default=sa.true(), nullable=False
        ),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('IN_PROGRESS', 'REVIEW', 'COMPLETED', 'CANCELLED')",
            name="ck_cycle_count_task_status",
        ),
        sa.ForeignKeyConstraint(
            ["warehouse_id"], ["warehouses.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customer_accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_cycle_count_tasks_warehouse_status",
        "cycle_count_tasks",
        ["warehouse_id", "status"],
    )

    op.create_table(
        "cycle_count_locations",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("task_id", sa.UUID(), nullable=False),
        sa.Column("location_id", sa.UUID(), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default="PENDING", nullable=False
        ),
        sa.Column(
            "recount_required",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column(
            "recount_completed",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("counted_by", sa.UUID(), nullable=True),
        sa.Column("counted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('PENDING', 'COUNTED')",
            name="ck_cycle_count_location_status",
        ),
        sa.ForeignKeyConstraint(
            ["task_id"], ["cycle_count_tasks.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["location_id"], ["locations.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["counted_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("task_id", "location_id", name="uq_cycle_count_location"),
    )
    op.create_index(
        "ix_cycle_count_locations_task_status",
        "cycle_count_locations",
        ["task_id", "status"],
    )

    op.create_table(
        "cycle_count_lines",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("cycle_count_location_id", sa.UUID(), nullable=False),
        sa.Column("inventory_item_id", sa.UUID(), nullable=True),
        sa.Column("product_id", sa.UUID(), nullable=False),
        sa.Column("lot_number", sa.String(length=100), server_default="", nullable=False),
        sa.Column("expiry_date", sa.String(length=50), nullable=True),
        sa.Column("expected_quantity", sa.Integer(), nullable=False),
        sa.Column("counted_quantity", sa.Integer(), nullable=True),
        sa.Column("snapshot_version", sa.Integer(), nullable=True),
        sa.Column("counted_by", sa.UUID(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "expected_quantity >= 0", name="ck_cycle_count_expected"
        ),
        sa.CheckConstraint(
            "counted_quantity IS NULL OR counted_quantity >= 0",
            name="ck_cycle_count_counted",
        ),
        sa.CheckConstraint(
            "snapshot_version IS NULL OR snapshot_version > 0",
            name="ck_cycle_count_version",
        ),
        sa.ForeignKeyConstraint(
            ["cycle_count_location_id"],
            ["cycle_count_locations.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["inventory_item_id"], ["inventory_items.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["product_id"], ["products.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["counted_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "cycle_count_location_id",
            "product_id",
            "lot_number",
            name="uq_cycle_count_line_product_lot",
        ),
    )
    op.create_index(
        "ix_cycle_count_lines_inventory",
        "cycle_count_lines",
        ["inventory_item_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_cycle_count_lines_inventory", table_name="cycle_count_lines")
    op.drop_table("cycle_count_lines")
    op.drop_index(
        "ix_cycle_count_locations_task_status", table_name="cycle_count_locations"
    )
    op.drop_table("cycle_count_locations")
    op.drop_index(
        "ix_cycle_count_tasks_warehouse_status", table_name="cycle_count_tasks"
    )
    op.drop_table("cycle_count_tasks")
