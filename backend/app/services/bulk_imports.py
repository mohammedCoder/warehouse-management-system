import csv
import io
import json
import re
from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, tuple_
from sqlalchemy.orm import Session

from app.models import (
    AuditLog,
    CustomerAccount,
    CustomerFacility,
    InboundLine,
    InboundOrder,
    InventoryItem,
    InventoryMovement,
    Location,
    Product,
    Warehouse,
)


MAX_IMPORT_ROWS = 5_000
PRODUCT_IMPORT_COLUMNS = (
    "customer_code",
    "sku",
    "upc",
    "ean13",
    "name",
    "description",
    "tracks_lot",
    "tracks_expiry",
)
INVENTORY_IMPORT_COLUMNS = (
    "warehouse_code",
    "sku",
    "location_code",
    "lot_number",
    "expiry_date",
    "quantity_each",
)
ASN_IMPORT_COLUMNS = (
    "customer_code",
    "warehouse_code",
    "asn_reference",
    "sender_name",
    "expected_arrival",
    "transport_reference",
    "sku",
    "quantity_ordered",
    "unit_of_measure",
    "location_code",
    "lot_number",
    "expiry_date",
)


def _read_csv(
    content: bytes, expected_columns: tuple[str, ...]
) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], [{"row": 1, "message": "CSV must use UTF-8 encoding."}]

    reader = csv.DictReader(io.StringIO(text, newline=""), strict=True)
    if not reader.fieldnames:
        return [], [{"row": 1, "message": "CSV is missing its header row."}]
    headers = [header.strip().lower() for header in reader.fieldnames]
    if len(headers) != len(set(headers)):
        return [], [{"row": 1, "message": "CSV contains duplicate column names."}]
    missing = sorted(set(expected_columns) - set(headers))
    unexpected = sorted(set(headers) - set(expected_columns))
    if missing or unexpected:
        message = []
        if missing:
            message.append(f"Missing columns: {', '.join(missing)}.")
        if unexpected:
            message.append(f"Unexpected columns: {', '.join(unexpected)}.")
        return [], [{"row": 1, "message": " ".join(message)}]
    reader.fieldnames = headers

    try:
        raw_rows = list(reader)
    except csv.Error:
        return [], [{"row": reader.line_num, "message": "CSV contains malformed quoting."}]
    if len(raw_rows) > MAX_IMPORT_ROWS:
        return [], [
            {
                "row": MAX_IMPORT_ROWS + 2,
                "message": f"CSV exceeds the {MAX_IMPORT_ROWS} row limit.",
            }
        ]

    rows = []
    errors = []
    for row_number, raw in enumerate(raw_rows, start=2):
        if None in raw or any(value is None for value in raw.values()):
            errors.append(
                {
                    "row": row_number,
                    "message": "Row has a different number of values than the header.",
                }
            )
            continue
        if any("\x00" in value for value in raw.values() if value is not None):
            errors.append(
                {"row": row_number, "message": "Row contains an unsupported NUL character."}
            )
            continue
        if not raw or not any((value or "").strip() for value in raw.values()):
            continue
        rows.append(
            {
                key: (value or "").strip()
                for key, value in raw.items()
                if key is not None
            }
        )
    if not rows:
        errors.append({"row": 2, "message": "CSV has no data rows."})
    return rows, errors


def _parse_bool(
    value: str, column: str, row_number: int, errors: list[dict[str, Any]]
) -> bool:
    normalized = value.strip().lower()
    if not normalized:
        return column == "tracks_lot"
    if normalized in {"true", "1", "yes"}:
        return True
    if normalized in {"false", "0", "no"}:
        return False
    errors.append(
        {"row": row_number, "message": f"{column} must be true or false."}
    )
    return False


def validate_product_csv(content: bytes, db: Session) -> dict[str, Any]:
    raw_rows, errors = _read_csv(content, PRODUCT_IMPORT_COLUMNS)
    if errors:
        return {"total_rows": len(raw_rows), "rows": [], "preview": [], "errors": errors}

    customers = {
        customer.code.upper(): customer
        for customer in db.query(CustomerAccount)
        .filter(CustomerAccount.is_active.is_(True))
        .all()
    }
    candidates = []
    preview = []
    seen_identifiers: dict[str, int] = {}
    for row_number, row in enumerate(raw_rows, start=2):
        row_errors = []
        customer_code = row["customer_code"].upper()
        sku = row["sku"].strip()
        upc = row["upc"] or None
        ean13 = row["ean13"] or None
        name = row["name"].strip()
        description = row["description"] or None

        customer = customers.get(customer_code)
        if customer is None:
            row_errors.append(f"Unknown or inactive customer code {customer_code!r}.")
        if not sku or len(sku) > 50:
            row_errors.append("SKU is required and must be at most 50 characters.")
        if upc and len(upc) > 30:
            row_errors.append("UPC must be at most 30 characters.")
        if ean13:
            if len(ean13) > 30:
                row_errors.append("EAN-13 must be at most 30 characters.")
        if not name or len(name) > 200:
            row_errors.append("Product name is required and must be at most 200 characters.")
        if description and len(description) > 5_000:
            row_errors.append("Description must be at most 5000 characters.")
        row_identifiers = {
            value.casefold() for value in (sku, upc, ean13) if value
        }
        for identifier in row_identifiers:
            if identifier in seen_identifiers and seen_identifiers[identifier] != row_number:
                row_errors.append(f"SKU or barcode {identifier!r} is duplicated in this file.")
            seen_identifiers[identifier] = row_number

        row_error_start = len(errors)
        tracks_lot = _parse_bool(row["tracks_lot"], "tracks_lot", row_number, errors)
        tracks_expiry = _parse_bool(
            row["tracks_expiry"], "tracks_expiry", row_number, errors
        )
        if len(errors) > row_error_start:
            row_errors.extend(error["message"] for error in errors[row_error_start:])
            del errors[row_error_start:]
        if row_errors:
            errors.extend(
                {"row": row_number, "message": message} for message in row_errors
            )
            continue

        candidate = {
            "customer_id": customer.id,
            "customer_code": customer.code,
            "sku": sku,
            "upc": upc,
            "ean13": ean13,
            "name": name,
            "description": description,
            "tracks_lot": tracks_lot,
            "tracks_expiry": tracks_expiry,
            "_row_number": row_number,
        }
        candidates.append(candidate)
        preview.append(
            {
                "customer_code": customer.code,
                "sku": sku,
                "upc": upc,
                "ean13": ean13,
                "name": name,
                "tracks_lot": tracks_lot,
                "tracks_expiry": tracks_expiry,
            }
        )

    identifiers = {
        value.casefold()
        for row in candidates
        for value in (row["sku"], row["upc"], row["ean13"])
        if value
    }
    existing_identifiers = set()
    if identifiers:
        existing_rows = (
            db.query(Product.sku, Product.upc, Product.ean13)
            .filter(
                func.lower(Product.sku).in_(identifiers)
                | func.lower(Product.upc).in_(identifiers)
                | func.lower(Product.ean13).in_(identifiers)
            )
            .all()
        )
        existing_identifiers = {
            value.casefold()
            for row in existing_rows
            for value in row
            if value
        }
    for candidate in candidates:
        conflicts = {
            value.casefold()
            for value in (candidate["sku"], candidate["upc"], candidate["ean13"])
            if value
        } & existing_identifiers
        if conflicts:
            errors.append(
                {
                    "row": candidate["_row_number"],
                    "message": (
                        f"SKU or barcode {', '.join(sorted(conflicts))!r} already exists."
                    ),
                }
            )

    return {
        "total_rows": len(raw_rows),
        "rows": candidates,
        "preview": preview[:10],
        "errors": errors,
    }


def validate_inventory_csv(content: bytes, db: Session) -> dict[str, Any]:
    raw_rows, errors = _read_csv(content, INVENTORY_IMPORT_COLUMNS)
    if errors:
        return {"total_rows": len(raw_rows), "rows": [], "preview": [], "errors": errors}

    warehouses = {
        warehouse.code.upper(): warehouse
        for warehouse in db.query(Warehouse)
        .filter(Warehouse.is_active.is_(True))
        .all()
    }
    products = {
        product.sku.casefold(): product
        for product in db.query(Product)
        .filter(Product.is_active.is_(True))
        .all()
    }
    candidates = []
    preview = []
    seen_keys: set[tuple[Any, ...]] = set()
    for row_number, row in enumerate(raw_rows, start=2):
        row_errors = []
        warehouse_code = row["warehouse_code"].upper()
        sku = row["sku"]
        location_code = row["location_code"]
        lot_number = row["lot_number"]
        warehouse = warehouses.get(warehouse_code)
        product = products.get(sku.casefold())

        if warehouse is None:
            row_errors.append(f"Unknown or inactive warehouse code {warehouse_code!r}.")
        if product is None:
            row_errors.append(f"Unknown or inactive SKU {sku!r}.")
        location = None
        if warehouse is not None:
            location = (
                db.query(Location)
                .filter(
                    Location.warehouse_id == warehouse.id,
                    func.lower(Location.name) == location_code.casefold(),
                    Location.status == "ACTIVE",
                )
                .one_or_none()
            )
            if location is None:
                row_errors.append(
                    f"Location {location_code!r} does not exist in {warehouse_code}."
                )
        if not lot_number and product is not None and product.tracks_lot:
            row_errors.append(f"Lot number is required for lot-tracked SKU {sku!r}.")

        quantity_text = row["quantity_each"]
        try:
            quantity = int(quantity_text)
            if quantity <= 0 or quantity > 2_147_483_647:
                raise ValueError
        except ValueError:
            quantity = 0
            row_errors.append(
                "quantity_each must be a positive whole number no greater than 2147483647."
            )

        expiry_text = row["expiry_date"]
        expiry = None
        if expiry_text:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", expiry_text):
                row_errors.append("expiry_date must use YYYY-MM-DD or be blank.")
            else:
                try:
                    expiry = date.fromisoformat(expiry_text).isoformat()
                except ValueError:
                    row_errors.append("expiry_date must use YYYY-MM-DD or be blank.")
        if product is not None and product.tracks_expiry and expiry is None:
            row_errors.append(f"Expiry date is required for expiry-tracked SKU {sku!r}.")

        candidate = None
        if not row_errors and warehouse is not None and product is not None and location is not None:
            key = (warehouse.id, product.id, location.id, lot_number)
            if key in seen_keys:
                row_errors.append("Inventory key is duplicated in this file.")
            else:
                seen_keys.add(key)
                candidate = {
                    "warehouse_id": warehouse.id,
                    "warehouse_code": warehouse.code,
                    "product_id": product.id,
                    "sku": product.sku,
                    "product_name": product.name,
                    "location_id": location.id,
                    "location_code": location.name,
                    "lot_number": lot_number,
                    "expiry_date": expiry,
                    "quantity_each": quantity,
                    "_key": key,
                }
        if row_errors:
            errors.extend(
                {"row": row_number, "message": message} for message in row_errors
            )
            continue
        if candidate is not None:
            candidates.append(candidate)
            preview.append(
                {
                    "warehouse_code": warehouse.code,
                    "sku": product.sku,
                    "location_code": location.name,
                    "lot_number": lot_number,
                    "expiry_date": expiry,
                    "quantity_each": quantity,
                }
            )

    keys = [row["_key"] for row in candidates]
    existing_keys = set()
    if keys:
        existing_keys = {
            (warehouse_id, product_id, location_id, lot_number)
            for warehouse_id, product_id, location_id, lot_number in db.query(
                InventoryItem.warehouse_id,
                InventoryItem.product_id,
                InventoryItem.location_id,
                InventoryItem.lot_number,
            )
            .filter(
                tuple_(
                    InventoryItem.warehouse_id,
                    InventoryItem.product_id,
                    InventoryItem.location_id,
                    InventoryItem.lot_number,
                ).in_(keys)
            )
            .all()
        }
    for candidate in candidates:
        if candidate["_key"] in existing_keys:
            row_number = next(
                index
                for index, row in enumerate(raw_rows, start=2)
                if row["warehouse_code"].upper() == candidate["warehouse_code"].upper()
                and row["sku"].casefold() == candidate["sku"].casefold()
                and row["location_code"].casefold() == candidate["location_code"].casefold()
                and row["lot_number"] == candidate["lot_number"]
            )
            errors.append(
                {
                    "row": row_number,
                    "message": (
                        f"Inventory for {candidate['sku']} at "
                        f"{candidate['location_code']} / {candidate['lot_number']!r} "
                        "already exists; use a stock adjustment instead."
                    ),
                }
            )

    return {
        "total_rows": len(raw_rows),
        "rows": candidates,
        "preview": preview[:10],
        "errors": errors,
    }


def validate_asn_csv(
    content: bytes,
    db: Session,
    allowed_customer_ids: set[UUID] | None = None,
    allowed_warehouse_ids: set[UUID] | None = None,
) -> dict[str, Any]:
    raw_rows, errors = _read_csv(content, ASN_IMPORT_COLUMNS)
    if errors:
        return {"total_rows": len(raw_rows), "rows": [], "preview": [], "errors": errors}

    customers = {
        item.code.upper(): item
        for item in db.query(CustomerAccount)
        .filter(CustomerAccount.is_active.is_(True))
        .all()
    }
    warehouses = {
        item.code.upper(): item
        for item in db.query(Warehouse)
        .filter(Warehouse.is_active.is_(True))
        .all()
    }
    products = {
        (item.customer_id, item.sku.casefold()): item
        for item in db.query(Product)
        .filter(Product.is_active.is_(True))
        .all()
    }
    groups: dict[tuple[UUID, UUID, str], dict[str, Any]] = {}
    seen_lines: set[tuple[UUID, UUID, str, UUID, str]] = set()
    for row_number, row in enumerate(raw_rows, start=2):
        row_errors: list[str] = []
        customer = customers.get(row["customer_code"].upper())
        warehouse = warehouses.get(row["warehouse_code"].upper())
        if customer is None:
            row_errors.append("Unknown or inactive client code.")
        if warehouse is None:
            row_errors.append("Unknown or inactive warehouse code.")
        reference = row["asn_reference"].strip()
        sku = row["sku"].strip()
        unit = (row["unit_of_measure"] or "EA").strip().upper()
        try:
            quantity = int(row["quantity_ordered"])
            if quantity < 1 or quantity > 2_147_483_647:
                raise ValueError
        except ValueError:
            quantity = 0
            row_errors.append("quantity_ordered must be a positive whole number.")
        expiry = row["expiry_date"] or None
        if expiry:
            try:
                date.fromisoformat(expiry)
            except ValueError:
                row_errors.append("expiry_date must use YYYY-MM-DD format.")
        expected_arrival = row["expected_arrival"] or None
        if expected_arrival:
            try:
                datetime.fromisoformat(expected_arrival.replace("Z", "+00:00"))
            except ValueError:
                row_errors.append("expected_arrival must be an ISO-8601 date or datetime.")
        if not reference or len(reference) > 100:
            row_errors.append("asn_reference is required and must be at most 100 characters.")
        if not unit or len(unit) > 20:
            row_errors.append("unit_of_measure is required and must be at most 20 characters.")
        if len(row["sender_name"]) > 200 or len(row["transport_reference"]) > 100:
            row_errors.append("Sender or transport reference exceeds the supported length.")

        product = products.get((customer.id, sku.casefold())) if customer else None
        if customer and product is None:
            row_errors.append("SKU was not found for this client.")
        if customer and allowed_customer_ids is not None and customer.id not in allowed_customer_ids:
            row_errors.append("You are not assigned to this client.")
        if warehouse and allowed_warehouse_ids is not None and warehouse.id not in allowed_warehouse_ids:
            row_errors.append("You are not assigned to this warehouse.")
        location = None
        if warehouse and row["location_code"]:
            location = (
                db.query(Location)
                .filter(
                    Location.warehouse_id == warehouse.id,
                    func.lower(Location.name) == row["location_code"].casefold(),
                    Location.status == "ACTIVE",
                )
                .one_or_none()
            )
            if location is None:
                row_errors.append("Active location code was not found in this warehouse.")
        if product and product.tracks_lot and not row["lot_number"]:
            row_errors.append("Lot number is required for this product.")
        if product and product.tracks_expiry and not expiry:
            row_errors.append("Expiry date is required for this product.")
        if customer and warehouse:
            facility = db.query(CustomerFacility.customer_id).filter(
                CustomerFacility.customer_id == customer.id,
                CustomerFacility.warehouse_id == warehouse.id,
            ).first()
            if facility is None:
                row_errors.append("Client is not enabled for this warehouse.")
        if not reference:
            key = None
        else:
            key = (
                (customer.id, warehouse.id, reference)
                if customer and warehouse
                else None
            )
        if key and product:
            line_key = (
                customer.id,
                warehouse.id,
                reference,
                product.id,
                row["lot_number"],
            )
            if line_key in seen_lines:
                row_errors.append("Duplicate SKU and lot line for this ASN.")
        if row_errors:
            errors.extend(
                {"row": row_number, "message": message} for message in row_errors
            )
            continue

        assert customer is not None and warehouse is not None and product is not None
        group_key = (customer.id, warehouse.id, reference)
        if group_key not in groups:
            if db.query(InboundOrder.id).filter(
                InboundOrder.customer_id == customer.id,
                InboundOrder.asn_reference == reference,
            ).first():
                errors.append(
                    {"row": row_number, "message": "ASN reference already exists for this client."}
                )
                continue
            groups[group_key] = {
                "customer_id": customer.id,
                "customer_code": customer.code,
                "warehouse_id": warehouse.id,
                "warehouse_code": warehouse.code,
                "asn_reference": reference,
                "sender_name": row["sender_name"] or None,
                "expected_arrival": expected_arrival,
                "transport_reference": row["transport_reference"] or None,
                "lines": [],
            }
        group = groups[group_key]
        for field in ("sender_name", "transport_reference"):
            if group[field] != (row[field] or None):
                errors.append(
                    {"row": row_number, "message": f"{field} must match every line of the ASN."}
                )
        if group["expected_arrival"] != expected_arrival:
            errors.append(
                {"row": row_number, "message": "expected_arrival must match every line of the ASN."}
            )
        group["lines"].append(
            {
                "product_id": product.id,
                "sku": product.sku,
                "quantity_ordered": quantity,
                "unit_of_measure": unit,
                "location_id": location.id if location else None,
                "location_code": location.name if location else None,
                "lot_number": row["lot_number"],
                "expiry_date": expiry,
            }
        )
        seen_lines.add(line_key)

    candidates = list(groups.values())
    return {
        "total_rows": len(raw_rows),
        "rows": candidates if not errors else [],
        "preview": [
            {
                "customer_code": group["customer_code"],
                "warehouse_code": group["warehouse_code"],
                "asn_reference": group["asn_reference"],
                "line_count": len(group["lines"]),
                "expected_units": sum(line["quantity_ordered"] for line in group["lines"]),
                "expected_arrival": group["expected_arrival"],
            }
            for group in candidates[:100]
        ],
        "errors": errors,
    }


def create_imported_asns(
    db: Session,
    groups: list[dict[str, Any]],
    performed_by: UUID,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> int:
    created = []
    for group in groups:
        order = InboundOrder(
            customer_id=group["customer_id"],
            warehouse_id=group["warehouse_id"],
            created_by=performed_by,
            po_reference=None,
            asn_reference=group["asn_reference"],
            sender_name=group["sender_name"],
            expected_arrival=group["expected_arrival"],
            transport_reference=group["transport_reference"],
            storer=group["customer_code"],
            status="PENDING",
        )
        db.add(order)
        db.flush()
        db.add_all(
            [
                InboundLine(
                    order_id=order.id,
                    product_id=line["product_id"],
                    location_id=line["location_id"],
                    quantity_ordered=line["quantity_ordered"],
                    unit_of_measure=line["unit_of_measure"],
                    lot_number=line["lot_number"],
                    expiry_date=line["expiry_date"],
                    status="PENDING",
                )
                for line in group["lines"]
            ]
        )
        db.add(
            AuditLog(
                entity_type="inbound_order",
                entity_id=order.id,
                action="ASN_IMPORT",
                changes=json.dumps(
                    {
                        "asn_reference": order.asn_reference,
                        "line_count": len(group["lines"]),
                        "source": "csv",
                    },
                    sort_keys=True,
                ),
                performed_by=performed_by,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        created.append(order)
    db.flush()
    return len(created)


def create_imported_products(
    db: Session,
    rows: list[dict[str, Any]],
    performed_by: UUID,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> int:
    products = [
        Product(
            customer_id=row["customer_id"],
            sku=row["sku"],
            upc=row["upc"],
            ean13=row["ean13"],
            name=row["name"],
            description=row["description"],
            tracks_lot=row["tracks_lot"],
            tracks_expiry=row["tracks_expiry"],
            is_active=True,
        )
        for row in rows
    ]
    db.add_all(products)
    db.flush()
    db.add_all(
        [
            AuditLog(
                entity_type="product",
                entity_id=product.id,
                action="BULK_IMPORT",
                changes=json.dumps({"sku": product.sku, "source": "csv"}),
                performed_by=performed_by,
                ip_address=ip_address,
                user_agent=user_agent,
            )
            for product in products
        ]
    )
    return len(products)


def create_imported_inventory(
    db: Session,
    rows: list[dict[str, Any]],
    performed_by: UUID,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> int:
    items = [
        InventoryItem(
            warehouse_id=row["warehouse_id"],
            product_id=row["product_id"],
            location_id=row["location_id"],
            lot_number=row["lot_number"],
            expiry_date=row["expiry_date"],
            quantity_each=row["quantity_each"],
            allocated_quantity=0,
            status="AVAILABLE",
        )
        for row in rows
    ]
    db.add_all(items)
    db.flush()

    audits = []
    movements = []
    for item in items:
        audits.append(
            AuditLog(
                entity_type="inventory",
                entity_id=item.id,
                action="OPENING_BALANCE_IMPORT",
                changes=json.dumps(
                    {
                        "quantity_each": item.quantity_each,
                        "lot_number": item.lot_number,
                        "source": "csv",
                    },
                    sort_keys=True,
                ),
                performed_by=performed_by,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )
        movements.append(
            InventoryMovement(
                warehouse_id=item.warehouse_id,
                product_id=item.product_id,
                location_id=item.location_id,
                quantity_change=item.quantity_each,
                movement_type="OPENING_BALANCE",
                reference_type="csv_import",
                reference_id=item.id,
                performed_by=performed_by,
            )
        )
    db.add_all(audits + movements)
    return len(items)
