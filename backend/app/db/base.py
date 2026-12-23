"""WMS Database base - declarative base shared by all ORM models."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class for all WMS models."""
    pass


# Import model modules below so Alembic autogenerate sees them:
# from app.models import warehouse, user, product, inventory, audit  # noqa: F401
