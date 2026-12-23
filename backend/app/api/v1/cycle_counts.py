import json
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.api.deps import (
    AdminUser,
    StaffUser,
    accessible_customer_ids,
    accessible_warehouse_ids,
    require_customer_access,
    require_customer_facility,
    require_warehouse_access,
)
from app.db.session import get_db
from app.models import (
    AuditLog,
    CustomerAccount,
    CycleCountLine,
    CycleCountLocation,
    CycleCountTask,
    InventoryItem,
    InventoryMovement,
    Location,
    Product,
    Warehouse,
)
from app.schemas.runtime import (
    CycleCountCreate,
    CycleCountItemInput,
    CycleCountLocationComplete,
)


router = APIRouter(tags=["cycle-counts"])
MAX_COUNT_LOCATIONS = 500
MAX_COUNT_ITEMS = 20_000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Cycle count not found.")


def _audit(
    db: Session,
    request: Request,
    actor_id: UUID,
    entity_type: str,
    entity_id: UUID,
    action: str,
    changes: dict[str, Any],
) -> None:
    db.add(
        AuditLog(
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            changes=json.dumps(changes, sort_keys=True),
            performed_by=actor_id,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent", "")[:500],
        )
    )


def _load_task(db: Session, task_id: UUID, *, lock: bool = False) -> CycleCountTask:
    query = db.query(CycleCountTask).filter(CycleCountTask.id == task_id)
    if lock:
        query = query.with_for_update()
    task = query.one_or_none()
    if task is None:
        raise _not_found()
    return task


def _require_task_access(db: Session, user, task: CycleCountTask) -> None:
    require_warehouse_access(db, user, task.warehouse_id)
    if task.customer_id is None:
        if user.role != "admin":
            raise _not_found()
        return
    require_customer_facility(db, user, task.customer_id, task.warehouse_id)


def _task_summary(db: Session, task: CycleCountTask) -> dict[str, Any]:
    location_rows = (
        db.query(CycleCountLocation.status)
        .filter(CycleCountLocation.task_id == task.id)
        .all()
    )
    warehouse = db.get(Warehouse, task.warehouse_id)
    customer = db.get(CustomerAccount, task.customer_id) if task.customer_id else None
    return {
        "id": task.id,
        "warehouse_id": task.warehouse_id,
        "warehouse_code": warehouse.code if warehouse else None,
        "warehouse_name": warehouse.name if warehouse else None,
        "customer_id": task.customer_id,
        "customer_name": customer.name if customer else None,
        "status": task.status,
        "blind_count": task.blind_count,
        "total_locations": len(location_rows),
        "completed_locations": sum(row.status == "COUNTED" for row in location_rows),
        "created_at": task.created_at,
        "completed_at": task.completed_at,
    }


def _task_detail(db: Session, task: CycleCountTask) -> dict[str, Any]:
    summary = _task_summary(db, task)
    location_rows = (
        db.query(CycleCountLocation, Location)
        .join(Location, Location.id == CycleCountLocation.location_id)
        .filter(CycleCountLocation.task_id == task.id)
        .order_by(Location.name)
        .all()
    )
    count_lines = (
        db.query(CycleCountLine, Product)
        .join(Product, Product.id == CycleCountLine.product_id)
        .join(
            CycleCountLocation,
            CycleCountLocation.id == CycleCountLine.cycle_count_location_id,
        )
        .filter(CycleCountLocation.task_id == task.id)
        .order_by(Product.sku, CycleCountLine.lot_number)
        .all()
    )
    lines_by_location: dict[UUID, list[dict[str, Any]]] = {}
    expected_visible = not task.blind_count or task.status != "IN_PROGRESS"
    for line, product in count_lines:
        if not expected_visible and line.counted_quantity is None:
            continue
        expected = line.expected_quantity if expected_visible else None
        lines_by_location.setdefault(line.cycle_count_location_id, []).append(
            {
                "id": line.id,
                "product_id": line.product_id,
                "sku": product.sku,
                "product_name": product.name,
                "lot_number": line.lot_number,
                "expiry_date": line.expiry_date,
                "expected_quantity": expected,
                "counted_quantity": line.counted_quantity,
                "variance": (
                    line.counted_quantity - line.expected_quantity
                    if expected_visible and line.counted_quantity is not None
                    else None
                ),
            }
        )

    summary["locations"] = [
        {
            "id": count_location.id,
            "location_id": location.id,
            "location_code": location.name,
            "status": count_location.status,
            "recount_required": count_location.recount_required,
            "recount_completed": count_location.recount_completed,
            "counted_at": count_location.counted_at,
            "lines": lines_by_location.get(count_location.id, []),
        }
        for count_location, location in location_rows
    ]
    return summary


@router.get("/cycle-counts")
def list_cycle_counts(
    user: StaffUser,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(CycleCountTask)
    customer_ids = accessible_customer_ids(db, user)
    warehouse_ids = accessible_warehouse_ids(db, user)
    if customer_ids is not None:
        query = query.filter(CycleCountTask.customer_id.in_(customer_ids))
    if warehouse_ids is not None:
        query = query.filter(CycleCountTask.warehouse_id.in_(warehouse_ids))
    tasks = (
        query
        .order_by(CycleCountTask.created_at.desc())
        .limit(50)
        .all()
    )
    return [_task_summary(db, task) for task in tasks]


@router.post("/cycle-counts", status_code=status.HTTP_201_CREATED)
def create_cycle_count(
    payload: CycleCountCreate,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    warehouse = db.get(Warehouse, payload.warehouse_id)
    if warehouse is None or not warehouse.is_active:
        raise HTTPException(status_code=404, detail="Active warehouse not found.")
    require_warehouse_access(db, user, warehouse.id)

    if payload.customer_id is not None:
        customer = db.get(CustomerAccount, payload.customer_id)
        if customer is None or not customer.is_active:
            raise HTTPException(status_code=404, detail="Active customer not found.")
        require_customer_facility(db, user, customer.id, warehouse.id)
    elif user.role != "admin":
        raise HTTPException(
            status_code=422,
            detail="Select an assigned client when creating a staff cycle count.",
        )

    locations_query = db.query(Location).filter(
        Location.warehouse_id == warehouse.id,
        Location.status == "ACTIVE",
    )
    if payload.location_ids is not None:
        if len(payload.location_ids) != len(set(payload.location_ids)):
            raise HTTPException(status_code=422, detail="Location IDs must be unique.")
        locations_query = locations_query.filter(Location.id.in_(payload.location_ids))
    locations = locations_query.order_by(Location.name).all()
    if payload.location_ids is not None and len(locations) != len(payload.location_ids):
        raise HTTPException(
            status_code=422,
            detail="Every selected location must be active and belong to this warehouse.",
        )
    if not locations:
        raise HTTPException(status_code=422, detail="Select at least one active location.")
    if len(locations) > MAX_COUNT_LOCATIONS:
        raise HTTPException(
            status_code=422,
            detail=f"A count task can include at most {MAX_COUNT_LOCATIONS} locations.",
        )

    location_ids = [location.id for location in locations]
    orphaned_stock = (
        db.query(InventoryItem.id)
        .filter(
            InventoryItem.warehouse_id == warehouse.id,
            InventoryItem.location_id.in_(location_ids),
            InventoryItem.product_id.is_(None),
        )
        .first()
    )
    if orphaned_stock is not None and payload.customer_id is None:
        raise HTTPException(
            status_code=409,
            detail="This warehouse contains stock without a product; resolve it before counting all clients.",
        )

    inventory_query = db.query(InventoryItem).filter(
        InventoryItem.warehouse_id == warehouse.id,
        InventoryItem.location_id.in_(location_ids),
        InventoryItem.product_id.is_not(None),
    )
    if payload.customer_id is not None:
        inventory_query = inventory_query.join(
            Product, Product.id == InventoryItem.product_id
        ).filter(Product.customer_id == payload.customer_id)
    inventory_items = (
        inventory_query.with_for_update().limit(MAX_COUNT_ITEMS + 1).all()
    )
    if len(inventory_items) > MAX_COUNT_ITEMS:
        raise HTTPException(
            status_code=422,
            detail=f"A count task can snapshot at most {MAX_COUNT_ITEMS} stock records.",
        )

    task = CycleCountTask(
        warehouse_id=warehouse.id,
        customer_id=payload.customer_id,
        status="IN_PROGRESS",
        blind_count=payload.blind_count,
        created_by=user.id,
    )
    db.add(task)
    db.flush()
    count_locations = [
        CycleCountLocation(task_id=task.id, location_id=location.id)
        for location in locations
    ]
    db.add_all(count_locations)
    db.flush()
    count_location_ids = {
        count_location.location_id: count_location.id
        for count_location in count_locations
    }
    db.add_all(
        [
            CycleCountLine(
                cycle_count_location_id=count_location_ids[item.location_id],
                inventory_item_id=item.id,
                product_id=item.product_id,
                lot_number=item.lot_number,
                expiry_date=item.expiry_date,
                expected_quantity=item.quantity_each,
                snapshot_version=item.version,
            )
            for item in inventory_items
        ]
    )
    _audit(
        db,
        request,
        user.id,
        "cycle_count",
        task.id,
        "CREATE",
        {
            "warehouse_code": warehouse.code,
            "customer_id": str(task.customer_id) if task.customer_id else None,
            "location_count": len(locations),
            "stock_record_count": len(inventory_items),
            "blind_count": task.blind_count,
        },
    )
    db.commit()
    return _task_detail(db, task)


@router.get("/cycle-counts/{task_id}")
def get_cycle_count(
    task_id: UUID,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = _load_task(db, task_id)
    _require_task_access(db, user, task)
    return _task_detail(db, task)


@router.put("/cycle-counts/{task_id}/locations/{location_id}/items")
def save_cycle_count_item(
    task_id: UUID,
    location_id: UUID,
    payload: CycleCountItemInput,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = _load_task(db, task_id, lock=True)
    _require_task_access(db, user, task)
    _require_task_access(db, user, task)
    if task.status != "IN_PROGRESS":
        raise HTTPException(status_code=409, detail="This count is no longer editable.")
    count_location = (
        db.query(CycleCountLocation)
        .filter(
            CycleCountLocation.task_id == task.id,
            CycleCountLocation.location_id == location_id,
        )
        .with_for_update()
        .one_or_none()
    )
    if count_location is None:
        raise HTTPException(status_code=404, detail="Location is not part of this count.")

    scanned_code = payload.sku.strip().lower()
    matching_products = (
        db.query(Product)
        .filter(
            or_(
                func.lower(Product.sku) == scanned_code,
                func.lower(Product.upc) == scanned_code,
                func.lower(Product.ean13) == scanned_code,
            )
        )
        .limit(2)
        .all()
    )
    if len(matching_products) > 1:
        raise HTTPException(
            status_code=409,
            detail="This barcode matches multiple products; resolve the duplicate identifier.",
        )
    product = matching_products[0] if matching_products else None
    if product is None:
        raise HTTPException(
            status_code=404,
            detail=f"SKU or barcode {payload.sku!r} was not found.",
        )
    if task.customer_id is not None and product.customer_id != task.customer_id:
        raise HTTPException(
            status_code=422,
            detail="The scanned product does not belong to this client count.",
        )
    if product.tracks_lot and not payload.lot_number:
        raise HTTPException(
            status_code=422,
            detail=f"Lot number is required for SKU {product.sku}.",
        )
    if product.tracks_expiry and payload.expiry_date is None:
        raise HTTPException(
            status_code=422,
            detail=f"Expiry date is required for SKU {product.sku}.",
        )

    line = (
        db.query(CycleCountLine)
        .filter(
            CycleCountLine.cycle_count_location_id == count_location.id,
            CycleCountLine.product_id == product.id,
            CycleCountLine.lot_number == payload.lot_number,
        )
        .with_for_update()
        .one_or_none()
    )
    previous_quantity = line.counted_quantity if line is not None else None
    if line is None:
        line = CycleCountLine(
            cycle_count_location_id=count_location.id,
            product_id=product.id,
            lot_number=payload.lot_number,
            expiry_date=(
                payload.expiry_date.isoformat() if payload.expiry_date else None
            ),
            expected_quantity=0,
            snapshot_version=None,
            counted_quantity=payload.counted_quantity,
            counted_by=user.id,
        )
        db.add(line)
    else:
        line.counted_quantity = payload.counted_quantity
        line.counted_by = user.id
        line.expiry_date = (
            payload.expiry_date.isoformat()
            if payload.expiry_date
            else line.expiry_date
        )
        line.updated_at = _now()
    db.flush()
    if task.status == "REVIEW":
        task.status = "IN_PROGRESS"
    count_location.status = "PENDING"
    count_location.counted_by = None
    count_location.counted_at = None
    _audit(
        db,
        request,
        user.id,
        "cycle_count_line",
        line.id,
        "COUNT_ENTRY",
        {
            "task_id": str(task.id),
            "location_id": str(location_id),
            "sku": product.sku,
            "lot_number": payload.lot_number,
            "previous_count": previous_quantity,
            "counted_quantity": payload.counted_quantity,
        },
    )
    try:
        db.commit()
    except (IntegrityError, StaleDataError) as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This count entry changed concurrently; refresh and retry.",
        ) from error
    return _task_detail(db, task)


@router.post("/cycle-counts/{task_id}/locations/{location_id}/complete")
def complete_cycle_count_location(
    task_id: UUID,
    location_id: UUID,
    payload: CycleCountLocationComplete,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = _load_task(db, task_id, lock=True)
    if task.status != "IN_PROGRESS":
        raise HTTPException(status_code=409, detail="This count is no longer editable.")
    count_location = (
        db.query(CycleCountLocation)
        .filter(
            CycleCountLocation.task_id == task.id,
            CycleCountLocation.location_id == location_id,
        )
        .with_for_update()
        .one_or_none()
    )
    if count_location is None:
        raise HTTPException(status_code=404, detail="Location is not part of this count.")

    lines = (
        db.query(CycleCountLine)
        .filter(CycleCountLine.cycle_count_location_id == count_location.id)
        .with_for_update()
        .all()
    )
    has_positive_count = any(
        line.counted_quantity is not None and line.counted_quantity > 0
        for line in lines
    )
    if payload.confirm_empty == has_positive_count:
        raise HTTPException(
            status_code=422,
            detail=(
                "Confirm the location is physically empty before completing it."
                if not has_positive_count
                else "A location with counted stock cannot be marked empty."
            ),
        )
    for line in lines:
        if line.counted_quantity is None:
            line.counted_quantity = 0
            line.counted_by = user.id
            line.updated_at = _now()

    has_variance = any(
        line.counted_quantity != line.expected_quantity for line in lines
    )
    if count_location.recount_required:
        count_location.recount_completed = True
    elif has_variance:
        count_location.recount_required = True
        count_location.recount_completed = False

    count_location.status = "COUNTED"
    count_location.counted_by = user.id
    count_location.counted_at = _now()
    db.flush()
    remaining = (
        db.query(CycleCountLocation.id)
        .filter(
            CycleCountLocation.task_id == task.id,
            CycleCountLocation.status != "COUNTED",
        )
        .count()
    )
    task.status = "REVIEW" if remaining == 0 else "IN_PROGRESS"
    _audit(
        db,
        request,
        user.id,
        "cycle_count_location",
        count_location.id,
        "COMPLETE",
        {"task_id": str(task.id), "location_id": str(location_id)},
    )
    db.commit()
    return _task_detail(db, task)


@router.post("/cycle-counts/{task_id}/locations/{location_id}/recount")
def request_cycle_count_recount(
    task_id: UUID,
    location_id: UUID,
    request: Request,
    admin: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = _load_task(db, task_id, lock=True)
    if task.status != "REVIEW":
        raise HTTPException(
            status_code=409,
            detail="A recount can only be requested while the task is under review.",
        )
    count_location = (
        db.query(CycleCountLocation)
        .filter(
            CycleCountLocation.task_id == task.id,
            CycleCountLocation.location_id == location_id,
        )
        .with_for_update()
        .one_or_none()
    )
    if count_location is None:
        raise HTTPException(status_code=404, detail="Location is not part of this count.")
    if not count_location.recount_required or count_location.recount_completed:
        raise HTTPException(
            status_code=409,
            detail="This location has no outstanding recount requirement.",
        )
    lines = (
        db.query(CycleCountLine)
        .filter(CycleCountLine.cycle_count_location_id == count_location.id)
        .with_for_update()
        .all()
    )
    for line in lines:
        line.counted_quantity = None
        line.counted_by = None
        line.updated_at = _now()
    count_location.status = "PENDING"
    count_location.counted_by = None
    count_location.counted_at = None
    task.status = "IN_PROGRESS"
    task.blind_count = True
    _audit(
        db,
        request,
        admin.id,
        "cycle_count_location",
        count_location.id,
        "RECOUNT_REQUESTED",
        {"task_id": str(task.id), "location_id": str(location_id)},
    )
    db.commit()
    return _task_detail(db, task)


@router.post("/cycle-counts/{task_id}/reconcile")
def reconcile_cycle_count(
    task_id: UUID,
    request: Request,
    admin: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    task = _load_task(db, task_id, lock=True)
    if task.status != "REVIEW":
        raise HTTPException(
            status_code=409,
            detail="Every location must be counted before an administrator can reconcile.",
        )
    if (
        db.query(CycleCountLocation.id)
        .filter(
            CycleCountLocation.task_id == task.id,
            CycleCountLocation.recount_required.is_(True),
            CycleCountLocation.recount_completed.is_(False),
        )
        .first()
    ):
        raise HTTPException(
            status_code=409,
            detail="All variance locations must be recounted before reconciliation.",
        )
    count_locations = (
        db.query(CycleCountLocation)
        .filter(CycleCountLocation.task_id == task.id)
        .all()
    )
    location_ids = [row.location_id for row in count_locations]
    lines_by_location = {
        row.id: row.location_id for row in count_locations
    }
    lines = (
        db.query(CycleCountLine)
        .join(
            CycleCountLocation,
            CycleCountLocation.id == CycleCountLine.cycle_count_location_id,
        )
        .filter(CycleCountLocation.task_id == task.id)
        .order_by(CycleCountLine.id)
        .all()
    )
    snapshot_ids = {
        line.inventory_item_id for line in lines if line.inventory_item_id is not None
    }
    if any(
        line.snapshot_version is not None and line.inventory_item_id is None
        for line in lines
    ):
        raise HTTPException(
            status_code=409,
            detail="Stock changed after the count snapshot; recount this task before reconciling.",
        )

    current_ids_query = db.query(InventoryItem.id).filter(
        InventoryItem.warehouse_id == task.warehouse_id,
        InventoryItem.location_id.in_(location_ids),
        InventoryItem.product_id.is_not(None),
    )
    if task.customer_id is not None:
        current_ids_query = current_ids_query.join(
            Product, Product.id == InventoryItem.product_id
        ).filter(Product.customer_id == task.customer_id)
    current_ids = {
        row.id
        for row in current_ids_query.limit(MAX_COUNT_ITEMS + 1).all()
    }
    if current_ids - snapshot_ids:
        raise HTTPException(
            status_code=409,
            detail="New stock appeared after the count snapshot; recount this task before reconciling.",
        )

    snapshot_items = (
        db.query(InventoryItem)
        .filter(InventoryItem.id.in_(snapshot_ids))
        .with_for_update()
        .all()
        if snapshot_ids
        else []
    )
    items_by_id = {item.id: item for item in snapshot_items}
    for line in lines:
        if line.counted_quantity is None:
            raise HTTPException(
                status_code=409,
                detail="Every count line must have a physical count before reconciliation.",
            )
        if line.inventory_item_id is None:
            continue
        item = items_by_id.get(line.inventory_item_id)
        if (
            item is None
            or item.version != line.snapshot_version
            or item.quantity_each != line.expected_quantity
            or item.warehouse_id != task.warehouse_id
            or item.location_id != lines_by_location.get(line.cycle_count_location_id)
        ):
            raise HTTPException(
                status_code=409,
                detail="Stock changed after the count snapshot; recount this task before reconciling.",
            )
        if item.allocated_quantity > line.counted_quantity:
            product = db.get(Product, line.product_id)
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Count for SKU {product.sku if product else line.product_id} is below its allocated quantity; "
                    "resolve allocations before reconciling."
                ),
            )

    adjustments = 0
    units_adjusted = 0
    signed_delta = 0
    now = _now()
    for line in lines:
        delta = line.counted_quantity - line.expected_quantity
        expiry_before = None
        if line.inventory_item_id is not None:
            item = items_by_id[line.inventory_item_id]
            expiry_before = item.expiry_date
            item.last_counted = now.isoformat()
            if line.expiry_date is not None:
                item.expiry_date = line.expiry_date
            if delta:
                item.quantity_each = line.counted_quantity
                item.status = "AVAILABLE" if line.counted_quantity > 0 else "QUARANTINE"
        elif line.counted_quantity > 0:
            item = InventoryItem(
                warehouse_id=task.warehouse_id,
                product_id=line.product_id,
                location_id=lines_by_location[line.cycle_count_location_id],
                lot_number=line.lot_number,
                expiry_date=line.expiry_date,
                quantity_each=line.counted_quantity,
                allocated_quantity=0,
                status="AVAILABLE",
                last_counted=now.isoformat(),
            )
            db.add(item)
            try:
                db.flush()
            except (IntegrityError, StaleDataError) as error:
                db.rollback()
                raise HTTPException(
                    status_code=409,
                    detail="Inventory changed while reconciling; recount and try again.",
                ) from error
        else:
            continue
        if delta:
            db.add(
                InventoryMovement(
                    warehouse_id=task.warehouse_id,
                    product_id=line.product_id,
                    location_id=lines_by_location[line.cycle_count_location_id],
                    quantity_change=delta,
                    movement_type="CYCLE_COUNT",
                    reference_type="cycle_count",
                    reference_id=task.id,
                    performed_by=admin.id,
                )
            )
        expiry_changed = expiry_before != item.expiry_date
        if delta == 0 and not expiry_changed:
            continue
        _audit(
            db,
            request,
            admin.id,
            "inventory",
            item.id,
            (
                "CYCLE_COUNT_ADJUSTMENT"
                if delta
                else "CYCLE_COUNT_METADATA_UPDATE"
            ),
            {
                "cycle_count_id": str(task.id),
                "expected_quantity": line.expected_quantity,
                "counted_quantity": line.counted_quantity,
                "quantity_change": delta,
                "previous_expiry_date": expiry_before,
                "expiry_date": item.expiry_date,
            },
        )
        adjustments += 1
        units_adjusted += abs(delta)
        signed_delta += delta

    task.status = "COMPLETED"
    task.reviewed_by = admin.id
    task.completed_at = now
    _audit(
        db,
        request,
        admin.id,
        "cycle_count",
        task.id,
        "RECONCILE",
        {
            "adjustment_lines": adjustments,
            "units_adjusted": units_adjusted,
            "signed_delta": signed_delta,
        },
    )
    try:
        db.commit()
    except (IntegrityError, StaleDataError) as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Inventory changed while reconciling; recount and try again.",
        ) from error
    return {
        "task": _task_summary(db, task),
        "adjustment_lines": adjustments,
        "units_adjusted": units_adjusted,
        "signed_delta": signed_delta,
    }
