"""Add warehouse codes for generated location addresses.

Revision ID: 20261220_warehouse_codes
Revises: 20261219_workflows
"""
import sqlalchemy as sa
from alembic import op


revision = "20261220_warehouse_codes"
down_revision = "20261219_workflows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "warehouses",
        sa.Column("code", sa.String(length=120), nullable=True),
    )
    connection = op.get_bind()
    warehouses = connection.execute(
        sa.text("SELECT id, slug FROM warehouses ORDER BY slug, id")
    ).all()
    used_codes: set[str] = set()
    for warehouse in warehouses:
        code = warehouse.slug.upper()
        if code in used_codes:
            suffix = str(warehouse.id).replace("-", "").upper()[:8]
            code = f"{code[:111]}-{suffix}"
        used_codes.add(code)
        connection.execute(
            sa.text("UPDATE warehouses SET code = :code WHERE id = :id"),
            {"code": code, "id": warehouse.id},
        )
    op.alter_column("warehouses", "code", nullable=False)
    op.create_unique_constraint("uq_warehouses_code", "warehouses", ["code"])


def downgrade() -> None:
    op.drop_constraint("uq_warehouses_code", "warehouses", type_="unique")
    op.drop_column("warehouses", "code")
