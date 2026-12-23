"""Add client-scoped integration credentials.

Revision ID: 20261227_client_integrations
Revises: 20261226_trade_localization
"""
from alembic import op
import sqlalchemy as sa


revision = "20261227_client_integrations"
down_revision = "20261226_trade_localization"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "integration_credentials",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("customer_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("key_prefix", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False),
        sa.Column("scopes", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"], ["customer_accounts.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key_hash", name="uq_integration_credentials_key_hash"),
    )
    op.create_index(
        "ix_integration_credentials_customer_active",
        "integration_credentials",
        ["customer_id", "is_active"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_integration_credentials_customer_active",
        table_name="integration_credentials",
    )
    op.drop_table("integration_credentials")
