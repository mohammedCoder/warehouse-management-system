import json
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    CustomerAccount,
    CustomerFacility,
    InboundLine,
    InboundOrder,
    InventoryAdjustment,
    InventoryItem,
    InventoryMovement,
    Location,
    OutboundAllocation,
    OutboundLine,
    OutboundOrder,
    Product,
    User,
    Warehouse,
    WarehouseMember,
)


def _get_or_create(
    db: Session,
    model: Any,
    filters: dict[str, Any],
    values: dict[str, Any],
) -> tuple[Any, bool]:
    instance = db.query(model).filter_by(**filters).one_or_none()
    if instance is not None:
        return instance, False
    instance = model(**values)
    db.add(instance)
    db.flush()
    return instance, True


def _ensure_customer(
    db: Session, code: str, name: str, contact_email: str
) -> CustomerAccount:
    customer, _ = _get_or_create(
        db,
        CustomerAccount,
        {"code": code},
        {"code": code, "name": name, "contact_email": contact_email},
    )
    if not customer.is_active:
        raise ValueError(f"Demo customer {code} exists but is inactive.")
    return customer


def _ensure_warehouse(
    db: Session, slug: str, code: str, name: str, address: str
) -> Warehouse:
    warehouse, _ = _get_or_create(
        db,
        Warehouse,
        {"slug": slug},
        {
            "slug": slug,
            "code": code,
            "name": name,
            "address": address,
            "time_zone": "UTC",
            "is_active": True,
        },
    )
    if not warehouse.is_active:
        raise ValueError(f"Demo warehouse {slug} exists but is inactive.")
    return warehouse


def _ensure_location(
    db: Session,
    warehouse: Warehouse,
    name: str,
    location_type: str,
    capacity: int,
) -> Location:
    location, _ = _get_or_create(
        db,
        Location,
        {"warehouse_id": warehouse.id, "name": name},
        {
            "warehouse_id": warehouse.id,
            "name": name,
            "type": location_type,
            "capacity": capacity,
            "status": "ACTIVE",
            "description": "Development demo location",
        },
    )
    if location.status != "ACTIVE":
        raise ValueError(f"Demo location {warehouse.slug}/{name} is not active.")
    return location


def _ensure_product(
    db: Session,
    customer: CustomerAccount,
    sku: str,
    name: str,
    description: str,
    *,
    tracks_lot: bool = True,
    tracks_expiry: bool = False,
) -> Product:
    product, _ = _get_or_create(
        db,
        Product,
        {"sku": sku},
        {
            "sku": sku,
            "customer_id": customer.id,
            "name": name,
            "description": description,
            "tracks_lot": tracks_lot,
            "tracks_expiry": tracks_expiry,
            "is_active": True,
        },
    )
    if product.customer_id != customer.id:
        raise ValueError(f"SKU {sku} already belongs to a different customer.")
    if not product.is_active:
        raise ValueError(f"Demo product {sku} exists but is inactive.")
    return product


def _ensure_membership(
    db: Session, warehouse: Warehouse, user: User, assigned_by: User
) -> None:
    membership = (
        db.query(WarehouseMember.id)
        .filter(
            WarehouseMember.warehouse_id == warehouse.id,
            WarehouseMember.user_id == user.id,
        )
        .first()
    )
    if membership is None:
        db.add(
            WarehouseMember(
                warehouse_id=warehouse.id,
                user_id=user.id,
                role="admin" if user.role == "admin" else "member",
                assigned_by=assigned_by.id,
            )
        )


def _ensure_customer_facility(
    db: Session,
    customer: CustomerAccount,
    warehouse: Warehouse,
    assigned_by: User,
) -> None:
    exists = (
        db.query(CustomerFacility.customer_id)
        .filter(
            CustomerFacility.customer_id == customer.id,
            CustomerFacility.warehouse_id == warehouse.id,
        )
        .first()
    )
    if exists is None:
        db.add(
            CustomerFacility(
                customer_id=customer.id,
                warehouse_id=warehouse.id,
                assigned_by=assigned_by.id,
            )
        )


def _ensure_audit(
    db: Session,
    admin: User,
    entity_type: str,
    entity_id: UUID,
    details: dict[str, Any],
) -> None:
    existing = (
        db.query(AuditLog.id)
        .filter(
            AuditLog.entity_type == entity_type,
            AuditLog.entity_id == entity_id,
            AuditLog.action == "DEMO_SEED",
        )
        .first()
    )
    if existing is None:
        db.add(
            AuditLog(
                entity_type=entity_type,
                entity_id=entity_id,
                action="DEMO_SEED",
                changes=json.dumps(details, sort_keys=True),
                performed_by=admin.id,
            )
        )


def _ensure_inventory(
    db: Session,
    admin: User,
    warehouse: Warehouse,
    product: Product,
    location: Location,
    lot_number: str,
    quantity: int,
    expiry_date: str | None,
) -> InventoryItem:
    item, created = _get_or_create(
        db,
        InventoryItem,
        {
            "warehouse_id": warehouse.id,
            "product_id": product.id,
            "location_id": location.id,
            "lot_number": lot_number,
        },
        {
            "warehouse_id": warehouse.id,
            "product_id": product.id,
            "location_id": location.id,
            "quantity_each": quantity,
            "allocated_quantity": 0,
            "lot_number": lot_number,
            "expiry_date": expiry_date,
            "status": "AVAILABLE",
        },
    )
    if created:
        _ensure_audit(
            db, admin, "inventory", item.id, {"source": "development demo seed"}
        )
    return item


def _ensure_received_order(
    db: Session,
    admin: User,
    reference: str,
    customer: CustomerAccount,
    warehouse: Warehouse,
    lines: list[tuple[Product, Location, InventoryItem]],
) -> None:
    order, created = _get_or_create(
        db,
        InboundOrder,
        {"po_reference": reference},
        {
            "warehouse_id": warehouse.id,
            "customer_id": customer.id,
            "created_by": admin.id,
            "po_reference": reference,
            "asn_reference": f"ASN-{reference.removeprefix('PO-')}",
            "storer": customer.name,
            "status": "RECEIVED",
            "expected_date": (date.today() - timedelta(days=4)).isoformat(),
            "received_date": (date.today() - timedelta(days=2)).isoformat(),
            "notes": "Development demo receipt",
        },
    )
    if order.customer_id != customer.id or order.warehouse_id != warehouse.id:
        raise ValueError(f"Inbound reference {reference} is already in use.")
    for product, location, item in lines:
        line = (
            db.query(InboundLine)
            .filter(
                InboundLine.order_id == order.id,
                InboundLine.product_id == product.id,
            )
            .one_or_none()
        )
        if line is None:
            db.add(
                InboundLine(
                    order_id=order.id,
                    product_id=product.id,
                    location_id=location.id,
                    quantity_ordered=item.quantity_each,
                    quantity_received=item.quantity_each,
                    lot_number=item.lot_number,
                    expiry_date=item.expiry_date,
                    status="RECEIVED",
                    notes="Demo receipt line",
                )
            )
        movement = (
            db.query(InventoryMovement.id)
            .filter(
                InventoryMovement.reference_type == "inbound",
                InventoryMovement.reference_id == order.id,
                InventoryMovement.product_id == product.id,
                InventoryMovement.location_id == location.id,
                InventoryMovement.movement_type == "RECEIPT",
            )
            .first()
        )
        if movement is None and item.quantity_each:
            db.add(
                InventoryMovement(
                    warehouse_id=warehouse.id,
                    product_id=product.id,
                    location_id=location.id,
                    quantity_change=item.quantity_each,
                    movement_type="RECEIPT",
                    reference_type="inbound",
                    reference_id=order.id,
                    performed_by=admin.id,
                )
            )
    if created:
        db.flush()
    _ensure_audit(
        db, admin, "inbound_order", order.id, {"source": "development demo seed"}
    )


def _ensure_pending_inbound(
    db: Session,
    admin: User,
    customer: CustomerAccount,
    warehouse: Warehouse,
    product: Product,
    location: Location,
) -> None:
    reference = "PO-DEMO-PENDING-001"
    order, created = _get_or_create(
        db,
        InboundOrder,
        {"po_reference": reference},
        {
            "warehouse_id": warehouse.id,
            "customer_id": customer.id,
            "created_by": admin.id,
            "po_reference": reference,
            "asn_reference": "ASN-DEMO-PENDING-001",
            "storer": customer.name,
            "status": "PENDING",
            "expected_date": (date.today() + timedelta(days=5)).isoformat(),
            "notes": "Demo purchase order awaiting receipt",
        },
    )
    if order.customer_id != customer.id or order.warehouse_id != warehouse.id:
        raise ValueError(f"Inbound reference {reference} is already in use.")
    if created:
        db.add(
            InboundLine(
                order_id=order.id,
                product_id=product.id,
                location_id=location.id,
                quantity_ordered=48,
                quantity_received=0,
                lot_number="PENDING-LOT-001",
                status="PENDING",
                notes="Awaiting warehouse receipt",
            )
        )
    _ensure_audit(
        db, admin, "inbound_order", order.id, {"source": "development demo seed"}
    )


def _ensure_outbound_order(
    db: Session,
    admin: User,
    order_number: str,
    customer: CustomerAccount,
    warehouse: Warehouse,
    product: Product,
    item: InventoryItem,
    quantity: int,
    state: str,
) -> None:
    existing = (
        db.query(OutboundOrder)
        .filter(OutboundOrder.order_number == order_number)
        .one_or_none()
    )
    if existing is not None:
        if existing.customer_id != customer.id or existing.warehouse_id != warehouse.id:
            raise ValueError(f"Outbound number {order_number} is already in use.")
        return
    if quantity <= 0 or item.quantity_each < quantity:
        raise ValueError(f"Not enough demo stock for outbound order {order_number}.")
    if state == "PICKING" and item.quantity_each - item.allocated_quantity < quantity:
        raise ValueError(f"Not enough unallocated demo stock for {order_number}.")

    shipped = state == "SHIPPED"
    order = OutboundOrder(
        warehouse_id=warehouse.id,
        customer_id=customer.id,
        created_by=admin.id,
        order_number=order_number,
        customer_name=customer.name,
        storer=customer.name,
        status=state,
        priority="NORMAL",
        picking_strategy="FIFO",
        total_quantity=quantity,
        shipped_date=(date.today() - timedelta(days=1)).isoformat() if shipped else None,
        notes=f"Development demo order {order_number}",
    )
    db.add(order)
    db.flush()
    line = OutboundLine(
        order_id=order.id,
        product_id=product.id,
        quantity=quantity,
        quantity_picked=quantity if shipped else 0,
        location_id=item.location_id,
        pick_status="PICKED" if shipped else "NOT_PICKED",
    )
    db.add(line)
    db.flush()
    if shipped or state == "PICKING":
        db.add(
            OutboundAllocation(
                outbound_line_id=line.id,
                inventory_item_id=item.id,
                quantity_allocated=quantity,
                quantity_picked=quantity if shipped else 0,
            )
        )
    if shipped:
        item.quantity_each -= quantity
        db.add(
            InventoryMovement(
                warehouse_id=warehouse.id,
                product_id=product.id,
                location_id=item.location_id,
                quantity_change=-quantity,
                movement_type="DISPATCH",
                reference_type="outbound",
                reference_id=order.id,
                performed_by=admin.id,
            )
        )
    elif state == "PICKING":
        item.allocated_quantity += quantity
    _ensure_audit(
        db, admin, "outbound_order", order.id, {"source": "development demo seed"}
    )


def _ensure_demo_adjustment(
    db: Session, admin: User, warehouse: Warehouse, item: InventoryItem
) -> None:
    existing = (
        db.query(InventoryAdjustment.id)
        .filter(
            InventoryAdjustment.reference_type == "demo_seed",
            InventoryAdjustment.reference_id == item.id,
            InventoryAdjustment.reason == "DAMAGE",
        )
        .first()
    )
    if existing is not None:
        return
    if item.quantity_each - item.allocated_quantity < 2:
        raise ValueError("Not enough unallocated demo stock for the sample adjustment.")
    item.quantity_each -= 2
    db.add(
        InventoryAdjustment(
            warehouse_id=warehouse.id,
            reason="DAMAGE",
            quantity_change=-2,
            reference_type="demo_seed",
            reference_id=item.id,
            created_by=admin.id,
        )
    )
    db.add(
        InventoryMovement(
            warehouse_id=warehouse.id,
            product_id=item.product_id,
            location_id=item.location_id,
            quantity_change=-2,
            movement_type="ADJUSTMENT",
            reference_type="demo_seed",
            reference_id=item.id,
            performed_by=admin.id,
        )
    )
    _ensure_audit(
        db,
        admin,
        "inventory_adjustment",
        item.id,
        {"reason": "DAMAGE", "quantity_change": -2},
    )


def seed_demo_data(db: Session) -> dict[str, int]:
    admin = (
        db.query(User)
        .filter(User.role == "admin", User.is_active.is_(True))
        .order_by(User.created_at, User.email)
        .first()
    )
    if admin is None:
        raise ValueError("Create an administrator before seeding demo data.")

    customers = {
        "DEMO": _ensure_customer(db, "DEMO", "Demo Customer", "ops@demo.example.test"),
        "PEAK": _ensure_customer(
            db, "PEAK", "Pine Ridge Outfitters", "warehouse@peak.example.test"
        ),
        "NOVA": _ensure_customer(
            db, "NOVA", "Nova Home Goods", "logistics@nova.example.test"
        ),
    }
    warehouses = {
        "demo-warehouse": _ensure_warehouse(
            db, "demo-warehouse", "DEMO-WAREHOUSE", "Demo Central Distribution", "100 Market Street"
        ),
        "east-fulfillment": _ensure_warehouse(
            db, "east-fulfillment", "EAST-FULFILLMENT", "East Fulfillment Center", "25 Harbor Road"
        ),
        "west-fulfillment": _ensure_warehouse(
            db, "west-fulfillment", "WEST-FULFILLMENT", "West Fulfillment Center", "80 Valley Avenue"
        ),
    }
    for customer, warehouse in (
        (customers["DEMO"], warehouses["demo-warehouse"]),
        (customers["PEAK"], warehouses["east-fulfillment"]),
        (customers["NOVA"], warehouses["west-fulfillment"]),
    ):
        _ensure_customer_facility(db, customer, warehouse, admin)

    locations = {
        ("demo-warehouse", "A-01"): _ensure_location(
            db, warehouses["demo-warehouse"], "A-01", "BIN", 500
        ),
        ("demo-warehouse", "A-02"): _ensure_location(
            db, warehouses["demo-warehouse"], "A-02", "BIN", 350
        ),
        ("demo-warehouse", "PICK-01"): _ensure_location(
            db, warehouses["demo-warehouse"], "PICK-01", "PICK", 120
        ),
        ("east-fulfillment", "B-01"): _ensure_location(
            db, warehouses["east-fulfillment"], "B-01", "BIN", 450
        ),
        ("east-fulfillment", "PICK-02"): _ensure_location(
            db, warehouses["east-fulfillment"], "PICK-02", "PICK", 100
        ),
        ("west-fulfillment", "C-01"): _ensure_location(
            db, warehouses["west-fulfillment"], "C-01", "BIN", 400
        ),
        ("west-fulfillment", "PICK-03"): _ensure_location(
            db, warehouses["west-fulfillment"], "PICK-03", "PICK", 100
        ),
    }
    products = {
        "DEMO-001": _ensure_product(
            db, customers["DEMO"], "DEMO-001", "Insulated Water Bottle",
            "Reusable stainless-steel bottle, 750 ml.", tracks_expiry=False,
        ),
        "DEMO-002": _ensure_product(
            db, customers["DEMO"], "DEMO-002", "Trail Lunch Container",
            "Stackable food container set.", tracks_expiry=False,
        ),
        "PEAK-001": _ensure_product(
            db, customers["PEAK"], "PEAK-001", "Day Hiking Backpack",
            "Lightweight 24-litre hiking backpack.", tracks_lot=False,
        ),
        "PEAK-002": _ensure_product(
            db, customers["PEAK"], "PEAK-002", "Trekking Pole Set",
            "Adjustable pair of trekking poles.", tracks_lot=False,
        ),
        "NOVA-001": _ensure_product(
            db, customers["NOVA"], "NOVA-001", "Cotton Towel Set",
            "Four-piece cotton bath towel set.", tracks_expiry=False,
        ),
        "NOVA-002": _ensure_product(
            db, customers["NOVA"], "NOVA-002", "Ceramic Table Lamp",
            "Table lamp with a ceramic base.", tracks_lot=False,
        ),
    }

    for warehouse in warehouses.values():
        _ensure_membership(db, warehouse, admin, admin)
        _ensure_audit(
            db, admin, "warehouse", warehouse.id, {"source": "development demo seed"}
        )
    _ensure_audit(
        db, admin, "customer", customers["DEMO"].id,
        {"source": "development demo seed"},
    )
    _ensure_audit(
        db, admin, "customer", customers["PEAK"].id,
        {"source": "development demo seed"},
    )
    _ensure_audit(
        db, admin, "customer", customers["NOVA"].id,
        {"source": "development demo seed"},
    )
    locations_by_key = locations
    inventory_specs = [
        ("DEMO-001", "demo-warehouse", "A-01", "DEMO-LOT", 100, None),
        ("DEMO-002", "demo-warehouse", "A-02", "DEMO-LOT-002", 70, None),
        ("PEAK-001", "east-fulfillment", "B-01", "PEAK-LOT-001", 48, None),
        ("PEAK-002", "east-fulfillment", "B-01", "PEAK-LOT-002", 36, None),
        ("NOVA-001", "west-fulfillment", "C-01", "NOVA-LOT-001", 24, None),
        ("NOVA-002", "west-fulfillment", "C-01", "NOVA-LOT-002", 18, None),
    ]
    inventory: dict[str, InventoryItem] = {}
    for sku, warehouse_slug, location_name, lot, quantity, expiry in inventory_specs:
        key = (warehouse_slug, location_name)
        item = _ensure_inventory(
            db,
            admin,
            warehouses[warehouse_slug],
            products[sku],
            locations_by_key[key],
            lot,
            quantity,
            expiry,
        )
        inventory[sku] = item

    received_orders = [
        (
            "PO-DEMO-RECEIVED-001",
            customers["DEMO"],
            warehouses["demo-warehouse"],
            [
                (products["DEMO-001"], locations[("demo-warehouse", "A-01")], inventory["DEMO-001"]),
                (products["DEMO-002"], locations[("demo-warehouse", "A-02")], inventory["DEMO-002"]),
            ],
        ),
        (
            "PO-DEMO-RECEIVED-002",
            customers["PEAK"],
            warehouses["east-fulfillment"],
            [
                (products["PEAK-001"], locations[("east-fulfillment", "B-01")], inventory["PEAK-001"]),
                (products["PEAK-002"], locations[("east-fulfillment", "B-01")], inventory["PEAK-002"]),
            ],
        ),
        (
            "PO-DEMO-RECEIVED-003",
            customers["NOVA"],
            warehouses["west-fulfillment"],
            [
                (products["NOVA-001"], locations[("west-fulfillment", "C-01")], inventory["NOVA-001"]),
                (products["NOVA-002"], locations[("west-fulfillment", "C-01")], inventory["NOVA-002"]),
            ],
        ),
    ]
    for reference, customer, warehouse, lines in received_orders:
        _ensure_received_order(db, admin, reference, customer, warehouse, lines)

    _ensure_pending_inbound(
        db,
        admin,
        customers["PEAK"],
        warehouses["east-fulfillment"],
        products["PEAK-002"],
        locations[("east-fulfillment", "B-01")],
    )
    _ensure_outbound_order(
        db,
        admin,
        "DEMO-SO-1001",
        customers["DEMO"],
        warehouses["demo-warehouse"],
        products["DEMO-001"],
        inventory["DEMO-001"],
        12,
        "SHIPPED",
    )
    _ensure_outbound_order(
        db,
        admin,
        "DEMO-SO-1002",
        customers["PEAK"],
        warehouses["east-fulfillment"],
        products["PEAK-001"],
        inventory["PEAK-001"],
        8,
        "PICKING",
    )
    _ensure_outbound_order(
        db,
        admin,
        "DEMO-SO-1003",
        customers["NOVA"],
        warehouses["west-fulfillment"],
        products["NOVA-002"],
        inventory["NOVA-002"],
        4,
        "PENDING",
    )
    _ensure_demo_adjustment(
        db, admin, warehouses["west-fulfillment"], inventory["NOVA-001"]
    )

    return {
        "customers": len(customers),
        "warehouses": len(warehouses),
        "locations": len(locations),
        "products": len(products),
        "inventory_items": len(inventory),
        "inbound_orders": len(received_orders) + 1,
        "outbound_orders": 3,
    }
