"""Add jurisdictional trade data and country settings.

Revision ID: 20261226_trade_localization
Revises: 20261225_commercial_operations
"""
from alembic import op
import sqlalchemy as sa


revision = "20261226_trade_localization"
down_revision = "20261225_commercial_operations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "warehouses",
        sa.Column("country_code", sa.String(2), nullable=False, server_default="KW"),
    )
    op.add_column(
        "products", sa.Column("country_of_origin", sa.String(2), nullable=True)
    )
    op.add_column(
        "outbound_orders", sa.Column("ship_to_name", sa.String(200), nullable=True)
    )
    op.add_column(
        "outbound_orders", sa.Column("ship_to_address", sa.Text(), nullable=True)
    )
    op.add_column(
        "outbound_orders", sa.Column("ship_to_country", sa.String(2), nullable=True)
    )
    op.create_table(
        "country_settings",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("country_code", sa.String(2), nullable=False),
        sa.Column("country_name", sa.String(100), nullable=False),
        sa.Column("default_currency", sa.String(3), nullable=False),
        sa.Column("time_zone", sa.String(50), nullable=False),
        sa.Column("languages", sa.Text(), nullable=False),
        sa.Column("address_format", sa.Text(), nullable=True),
        sa.Column("document_template", sa.String(100), nullable=True),
        sa.Column("source", sa.String(300), nullable=False),
        sa.Column("owner", sa.String(100), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("updated_by", sa.UUID(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "country_code", "effective_from", name="uq_country_setting_effective"
        ),
    )
    op.create_index(
        "ix_country_settings_country_effective",
        "country_settings",
        ["country_code", "effective_from"],
    )
    op.execute(
        "INSERT INTO country_settings "
        "(id, country_code, country_name, default_currency, time_zone, languages, "
        "address_format, document_template, source, owner, effective_from) "
        "VALUES "
        "('00000000-0000-4000-8000-000000000001', 'KW', 'Kuwait', 'KWD', "
        "'Asia/Kuwait', '[\"en\", \"ar\"]', NULL, NULL, "
        "'Initial application configuration', 'Platform administrator', '2020-01-01')"
    )
    op.create_table(
        "product_classifications",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("product_id", sa.UUID(), nullable=False),
        sa.Column("jurisdiction", sa.String(2), nullable=False),
        sa.Column("code_system_version", sa.String(40), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("source", sa.String(300), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="UNVERIFIED"),
        sa.Column("review_note", sa.String(500), nullable=True),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('UNVERIFIED', 'REVIEWED', 'SUPERSEDED')",
            name="ck_product_classification_status",
        ),
        sa.CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_product_classification_period",
        ),
        sa.ForeignKeyConstraint(
            ["product_id"], ["products.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "product_id",
            "jurisdiction",
            "code_system_version",
            "effective_from",
            name="uq_product_classification_version",
        ),
    )
    op.create_index(
        "ix_product_classification_lookup",
        "product_classifications",
        ["product_id", "jurisdiction", "effective_from"],
    )


def downgrade() -> None:
    op.drop_index("ix_product_classification_lookup", table_name="product_classifications")
    op.drop_table("product_classifications")
    op.drop_index("ix_country_settings_country_effective", table_name="country_settings")
    op.drop_table("country_settings")
    op.drop_column("outbound_orders", "ship_to_country")
    op.drop_column("outbound_orders", "ship_to_address")
    op.drop_column("outbound_orders", "ship_to_name")
    op.drop_column("products", "country_of_origin")
    op.drop_column("warehouses", "country_code")
