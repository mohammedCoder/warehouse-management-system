from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password
from app.db.base import Base
from app.demo_seed import seed_demo_data
from app.models import (
    AuditLog,
    CustomerAccount,
    InboundLine,
    InboundOrder,
    InventoryAdjustment,
    InventoryItem,
    InventoryMovement,
    OutboundAllocation,
    OutboundOrder,
    Product,
    User,
    UserSession,
    Warehouse,
    WarehouseMember,
    Location,
)


def test_demo_seed_populates_business_tables_idempotently():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)

    with Session(test_engine, expire_on_commit=False) as db:
        db.add(
            User(
                email="admin@example.test",
                full_name="Test Admin",
                password_hash=hash_password("test-admin-password"),
                role="admin",
                is_active=True,
            )
        )
        db.commit()

        first_summary = seed_demo_data(db)
        db.commit()

        assert first_summary == {
            "customers": 3,
            "warehouses": 3,
            "locations": 7,
            "products": 6,
            "inventory_items": 6,
            "inbound_orders": 4,
            "outbound_orders": 3,
        }
        assert db.query(User).count() == 1
        assert db.query(CustomerAccount).count() == 3
        assert db.query(Warehouse).count() == 3
        assert db.query(WarehouseMember).count() == 3
        assert db.query(Location).count() == 7
        assert db.query(Product).count() == 6
        assert db.query(InventoryItem).count() == 6
        assert db.query(InboundOrder).count() == 4
        assert db.query(InboundLine).count() == 7
        assert db.query(OutboundOrder).count() == 3
        assert db.query(OutboundAllocation).count() == 2
        assert db.query(InventoryAdjustment).count() == 1
        assert db.query(InventoryMovement).count() == 8
        assert db.query(AuditLog).count() >= 20
        assert db.query(UserSession).count() == 0

        shipped_stock = (
            db.query(InventoryItem)
            .join(Product)
            .filter(Product.sku == "DEMO-001")
            .one()
        )
        reserved_stock = (
            db.query(InventoryItem)
            .join(Product)
            .filter(Product.sku == "PEAK-001")
            .one()
        )
        adjusted_stock = (
            db.query(InventoryItem)
            .join(Product)
            .filter(Product.sku == "NOVA-001")
            .one()
        )
        assert shipped_stock.quantity_each == 88
        assert shipped_stock.allocated_quantity == 0
        assert reserved_stock.quantity_each == 48
        assert reserved_stock.allocated_quantity == 8
        assert adjusted_stock.quantity_each == 22

        second_summary = seed_demo_data(db)
        db.commit()

        assert second_summary == first_summary
        assert db.query(User).count() == 1
        assert db.query(CustomerAccount).count() == 3
        assert db.query(Warehouse).count() == 3
        assert db.query(Location).count() == 7
        assert db.query(Product).count() == 6
        assert db.query(InventoryItem).count() == 6
        assert db.query(InboundOrder).count() == 4
        assert db.query(OutboundOrder).count() == 3
        assert db.query(InventoryAdjustment).count() == 1
        assert db.query(InventoryMovement).count() == 8
        assert shipped_stock.quantity_each == 88
        assert reserved_stock.allocated_quantity == 8

    test_engine.dispose()
