"""WMS Alembic environment - minimal config, reads DATABASE_URL from env."""

import os
from alembic import context
from sqlalchemy import engine_from_config, pool

config = context.config

# Read DATABASE_URL from environment
database_url = os.environ.get("DATABASE_URL") or "postgresql+psycopg://wms_user:wms_password@localhost:5432/wms_db"

config.set_main_option("sqlalchemy.url", database_url)

# Import all model modules so Autogenerate can detect them
from app.models import Base  # noqa: F401

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations offline (emit SQL without DB connection)."""
    url = context.config.get_main_option("sqlalchemy.url")
    if not url:
        url = "postgresql+psycopg://wms_user:wms_password@localhost:5432/wms_db"
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations online against the database."""
    connectable = engine_from_config(
        {"sqlalchemy.url": context.config.get_main_option("sqlalchemy.url") or
         "postgresql+psycopg://wms_user:wms_password@localhost:5432/wms_db"},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
