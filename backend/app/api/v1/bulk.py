import csv
import io
import json
from itertools import product as cartesian_product
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from reportlab.graphics.barcode.code128 import Code128
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from sqlalchemy import and_, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.api.deps import (
    AdminUser,
    StaffUser,
    accessible_customer_ids,
    accessible_warehouse_ids,
    require_customer_access,
    require_warehouse_access,
)
from app.db.session import get_db
from app.models import (
    CustomerFacility,
    InventoryItem,
    LogisticUnit,
    Location,
    Product,
    Warehouse,
    AuditLog,
)
from app.schemas.runtime import LocationBulkGenerate
from app.services.bulk_exports import create_pdf, create_xlsx
from app.services.bulk_imports import (
    ASN_IMPORT_COLUMNS,
    INVENTORY_IMPORT_COLUMNS,
    PRODUCT_IMPORT_COLUMNS,
    create_imported_inventory,
    create_imported_products,
    create_imported_asns,
    validate_asn_csv,
    validate_inventory_csv,
    validate_product_csv,
)


router = APIRouter(tags=["bulk-data"])
MAX_BULK_LOCATIONS = 5_000
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_XLSX_EXPORT_ROWS = 25_000
MAX_PDF_EXPORT_ROWS = 5_000
XLSX_MIME_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)


def _location_batch(
    payload: LocationBulkGenerate, db: Session
) -> tuple[Warehouse, list[str], set[str]]:
    warehouse = (
        db.query(Warehouse)
        .filter(
            func.upper(Warehouse.code) == payload.warehouse_code,
            Warehouse.is_active.is_(True),
        )
        .one_or_none()
    )
    if warehouse is None:
        raise HTTPException(status_code=404, detail="Active warehouse code not found.")
    if len(warehouse.code) + 15 > 100:
        raise HTTPException(
            status_code=422,
            detail="Warehouse code is too long to fit generated locations (maximum 85 characters).",
        )

    aisles_count = ord(payload.aisle_end) - ord(payload.aisle_start) + 1
    bays_count = payload.bay_end - payload.bay_start + 1
    levels_count = payload.level_end - payload.level_start + 1
    pallets_count = payload.pallet_end - payload.pallet_start + 1
    total = aisles_count * bays_count * levels_count * pallets_count
    if total > MAX_BULK_LOCATIONS:
        raise HTTPException(
            status_code=422,
            detail=f"Range creates {total} locations; the per-request limit is {MAX_BULK_LOCATIONS}.",
        )

    names = [
        f"{warehouse.code}-{chr(aisle)}-{bay:02d}-{level:02d}-{pallet:02d}"
        for aisle, bay, level, pallet in cartesian_product(
            range(ord(payload.aisle_start), ord(payload.aisle_end) + 1),
            range(payload.bay_start, payload.bay_end + 1),
            range(payload.level_start, payload.level_end + 1),
            range(payload.pallet_start, payload.pallet_end + 1),
        )
    ]
    existing = {
        name.upper()
        for (name,) in db.query(Location.name)
        .filter(
            Location.warehouse_id == warehouse.id,
            func.upper(Location.name).in_(names),
        )
        .all()
    }
    return warehouse, names, existing


def _file_response(
    content: bytes, filename: str, media_type: str
) -> Response:
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _csv_template(columns: tuple[str, ...], filename: str) -> Response:
    output = io.StringIO(newline="")
    csv.writer(output).writerow(columns)
    return _file_response(
        output.getvalue().encode("utf-8"),
        filename,
        "text/csv; charset=utf-8",
    )


async def _read_csv_upload(file: UploadFile) -> bytes:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=415, detail="Upload a .csv file.")
    content = await file.read(MAX_IMPORT_BYTES + 1)
    if len(content) > MAX_IMPORT_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"CSV file must be no larger than {MAX_IMPORT_BYTES // (1024 * 1024)} MB.",
        )
    return content


def _preview_result(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "valid": not result["errors"],
        "total_rows": result["total_rows"],
        "preview": result["preview"],
        "errors": result["errors"],
    }


def _raise_import_errors(result: dict[str, Any]) -> None:
    if result["errors"]:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Import has validation errors; no rows were imported.",
                "errors": result["errors"],
            },
        )


def _render_export(
    file_format: Literal["xlsx", "pdf"],
    title: str,
    sheet_name: str,
    headers: list[str],
    rows: list[list[Any]],
    basename: str,
) -> Response:
    if file_format == "xlsx":
        return _file_response(
            create_xlsx(sheet_name, headers, rows),
            f"{basename}.xlsx",
            XLSX_MIME_TYPE,
        )
    return _file_response(
        create_pdf(title, headers, rows),
        f"{basename}.pdf",
        "application/pdf",
    )


def _export_row_limit(file_format: Literal["xlsx", "pdf"]) -> int:
    limit = MAX_XLSX_EXPORT_ROWS if file_format == "xlsx" else MAX_PDF_EXPORT_ROWS
    return limit


def _reject_oversized_export(
    rows: list[Any], file_format: Literal["xlsx", "pdf"]
) -> None:
    limit = _export_row_limit(file_format)
    if len(rows) > limit:
        raise HTTPException(
            status_code=413,
            detail=f"Export exceeds the {limit:,}-row limit; apply filters and retry.",
        )


@router.get("/asns/import-template")
def asn_import_template(_: StaffUser) -> Response:
    return _csv_template(ASN_IMPORT_COLUMNS, "wms-asn-import-template.csv")


@router.post("/asns/import/preview")
async def preview_asn_import(
    user: StaffUser,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    content = await _read_csv_upload(file)
    return _preview_result(
        validate_asn_csv(
            content,
            db,
            accessible_customer_ids(db, user),
            accessible_warehouse_ids(db, user),
        )
    )


@router.post("/asns/import")
async def import_asns(
    request: Request,
    user: StaffUser,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    content = await _read_csv_upload(file)
    result = validate_asn_csv(
        content,
        db,
        accessible_customer_ids(db, user),
        accessible_warehouse_ids(db, user),
    )
    _raise_import_errors(result)
    try:
        created_count = create_imported_asns(
            db,
            result["rows"],
            user.id,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent", "")[:500],
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="ASN data changed during import; preview the file and retry.",
        ) from error
    return {
        "created_count": created_count,
        "total_rows": result["total_rows"],
    }


@router.get("/locations/labels")
def export_location_labels(
    user: StaffUser,
    warehouse_id: UUID,
    location_id: UUID | None = None,
    db: Session = Depends(get_db),
) -> Response:
    warehouse = db.get(Warehouse, warehouse_id)
    if warehouse is None or not warehouse.is_active:
        raise HTTPException(status_code=404, detail="Active warehouse not found.")
    require_warehouse_access(db, user, warehouse.id)
    query = db.query(Location).filter(
        Location.warehouse_id == warehouse.id,
        Location.status == "ACTIVE",
    )
    if location_id is not None:
        query = query.filter(Location.id == location_id)
    locations = query.order_by(Location.name).limit(501).all()
    if location_id is not None and not locations:
        raise HTTPException(status_code=404, detail="Active location not found.")
    if not locations:
        raise HTTPException(status_code=404, detail="Warehouse has no active locations.")
    if len(locations) > 500:
        raise HTTPException(
            status_code=413,
            detail="Print at most 500 location labels at a time.",
        )
    if any(
        len(location.name) > 50
        or any(ord(character) < 32 or ord(character) > 126 for character in location.name)
        for location in locations
    ):
        raise HTTPException(
            status_code=422,
            detail="Location labels require printable ASCII codes no longer than 50 characters.",
        )

    output = io.BytesIO()
    page_width, page_height = A4
    columns, rows_per_page = 2, 6
    margin, gap = 22, 8
    label_width = (page_width - 2 * margin - gap) / columns
    label_height = (page_height - 2 * margin - gap * (rows_per_page - 1)) / rows_per_page
    pdf = canvas.Canvas(output, pagesize=A4, pageCompression=1)
    pdf.setTitle(f"{warehouse.code} location labels")

    for index, location in enumerate(locations):
        position = index % (columns * rows_per_page)
        column = position % columns
        row = position // columns
        x = margin + column * (label_width + gap)
        y = page_height - margin - (row + 1) * label_height - row * gap
        pdf.setStrokeColorRGB(0.75, 0.78, 0.82)
        pdf.roundRect(x, y, label_width, label_height, 5, stroke=1, fill=0)
        pdf.setFillColorRGB(0.14, 0.19, 0.26)
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawCentredString(x + label_width / 2, y + label_height - 16, warehouse.code)
        pdf.setFont("Helvetica-Bold", 14)
        pdf.drawCentredString(x + label_width / 2, y + label_height - 34, location.name)

        barcode = Code128(
            location.name,
            barHeight=17 * mm,
            barWidth=0.2 * mm,
            humanReadable=False,
            quiet=True,
        )
        available_width = label_width - 20 * mm
        if barcode.width > available_width:
            barcode = Code128(
                location.name,
                barHeight=17 * mm,
                barWidth=available_width / (len(location.name) * 11 + 40),
                humanReadable=False,
                quiet=True,
            )
        barcode.drawOn(
            pdf,
            x + (label_width - barcode.width) / 2,
            y + 8,
        )
        if position == columns * rows_per_page - 1 or index == len(locations) - 1:
            if index < len(locations) - 1:
                pdf.showPage()

    pdf.save()
    return _file_response(
        output.getvalue(),
        f"{warehouse.code.lower()}-location-labels.pdf",
        "application/pdf",
    )


@router.get("/logistic-unit-labels")
def export_logistic_unit_labels(
    user: StaffUser,
    warehouse_id: UUID,
    customer_id: UUID | None = None,
    db: Session = Depends(get_db),
) -> Response:
    warehouse = db.get(Warehouse, warehouse_id)
    if warehouse is None or not warehouse.is_active:
        raise HTTPException(status_code=404, detail="Active warehouse not found.")
    require_warehouse_access(db, user, warehouse.id)
    query = db.query(LogisticUnit).filter(
        LogisticUnit.warehouse_id == warehouse.id,
        LogisticUnit.status.in_(("EXPECTED", "RECEIVED", "STORED")),
    )
    if customer_id is not None:
        require_customer_access(db, user, customer_id)
        query = query.filter(LogisticUnit.customer_id == customer_id)
    allowed_customers = accessible_customer_ids(db, user)
    if allowed_customers is not None:
        query = query.filter(LogisticUnit.customer_id.in_(allowed_customers))
    units = query.order_by(LogisticUnit.sscc).limit(501).all()
    if not units:
        raise HTTPException(status_code=404, detail="No active logistic units found.")
    if len(units) > 500:
        raise HTTPException(
            status_code=413,
            detail="Print at most 500 handling-unit labels at a time.",
        )

    output = io.BytesIO()
    page_width, page_height = A4
    columns, rows_per_page = 2, 6
    margin, gap = 22, 8
    label_width = (page_width - 2 * margin - gap) / columns
    label_height = (page_height - 2 * margin - gap * (rows_per_page - 1)) / rows_per_page
    pdf = canvas.Canvas(output, pagesize=A4, pageCompression=1)
    pdf.setTitle(f"{warehouse.code} logistic unit labels")
    for index, unit in enumerate(units):
        position = index % (columns * rows_per_page)
        column = position % columns
        row = position // columns
        x = margin + column * (label_width + gap)
        y = page_height - margin - (row + 1) * label_height - row * gap
        pdf.setStrokeColorRGB(0.75, 0.78, 0.82)
        pdf.roundRect(x, y, label_width, label_height, 5, stroke=1, fill=0)
        pdf.setFillColorRGB(0.14, 0.19, 0.26)
        pdf.setFont("Helvetica-Bold", 9)
        pdf.drawCentredString(x + label_width / 2, y + label_height - 16, warehouse.code)
        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawCentredString(x + label_width / 2, y + label_height - 32, unit.sscc)
        barcode = Code128(unit.sscc, barHeight=17 * mm, barWidth=0.25 * mm, humanReadable=False)
        barcode.drawOn(pdf, x + (label_width - barcode.width) / 2, y + 8)
        if position == columns * rows_per_page - 1 or index == len(units) - 1:
            if index < len(units) - 1:
                pdf.showPage()
    pdf.save()
    return _file_response(
        output.getvalue(),
        f"{warehouse.code.lower()}-logistic-unit-labels.pdf",
        "application/pdf",
    )


@router.post("/locations/bulk-generate/preview")
def preview_location_batch(
    payload: LocationBulkGenerate,
    _: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    warehouse, names, existing = _location_batch(payload, db)
    new_names = [name for name in names if name.upper() not in existing]
    return {
        "warehouse_code": warehouse.code,
        "total_count": len(names),
        "create_count": len(new_names),
        "existing_count": len(names) - len(new_names),
        "sample_codes": names[:10],
    }


@router.post("/locations/bulk-generate", status_code=status.HTTP_201_CREATED)
def create_location_batch(
    payload: LocationBulkGenerate,
    request: Request,
    admin: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    warehouse, names, existing = _location_batch(payload, db)
    new_names = [name for name in names if name.upper() not in existing]
    locations = [
        Location(
            warehouse_id=warehouse.id,
            name=name,
            type="PALLET",
            capacity=1,
            status="ACTIVE",
            description="Generated pallet location",
        )
        for name in new_names
    ]
    try:
        db.add_all(locations)
        db.flush()
        db.add_all(
            [
                AuditLog(
                    entity_type="location",
                    entity_id=location.id,
                    action="BULK_CREATE",
                    changes=json.dumps(
                        {
                            "warehouse_code": warehouse.code,
                            "location_code": location.name,
                        }
                    ),
                    performed_by=admin.id,
                    ip_address=request.client.host if request.client else None,
                    user_agent=request.headers.get("user-agent", "")[:500],
                )
                for location in locations
            ]
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Location codes changed during generation; preview and retry.",
        ) from error
    return {
        "warehouse_code": warehouse.code,
        "created_count": len(locations),
        "skipped_count": len(names) - len(locations),
        "sample_codes": new_names[:10],
    }


@router.get("/products/import-template")
def product_import_template(_: AdminUser) -> Response:
    return _csv_template(PRODUCT_IMPORT_COLUMNS, "wms-product-import-template.csv")


@router.post("/products/import/preview")
async def preview_product_import(
    _: AdminUser,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    content = await _read_csv_upload(file)
    return _preview_result(validate_product_csv(content, db))


@router.post("/products/import")
async def import_products(
    request: Request,
    admin: AdminUser,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    content = await _read_csv_upload(file)
    result = validate_product_csv(content, db)
    _raise_import_errors(result)
    try:
        created_count = create_imported_products(
            db,
            result["rows"],
            admin.id,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent", "")[:500],
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Product data changed during import; preview the file and retry.",
        ) from error
    return {"created_count": created_count, "total_rows": result["total_rows"]}


@router.get("/inventory/import-template")
def inventory_import_template(_: AdminUser) -> Response:
    return _csv_template(INVENTORY_IMPORT_COLUMNS, "wms-inventory-opening-template.csv")


@router.post("/inventory/import/preview")
async def preview_inventory_import(
    _: AdminUser,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    content = await _read_csv_upload(file)
    return _preview_result(validate_inventory_csv(content, db))


@router.post("/inventory/import")
async def import_inventory(
    request: Request,
    admin: AdminUser,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    content = await _read_csv_upload(file)
    result = validate_inventory_csv(content, db)
    _raise_import_errors(result)
    try:
        created_count = create_imported_inventory(
            db,
            result["rows"],
            admin.id,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent", "")[:500],
        )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Inventory data changed during import; preview the file and retry.",
        ) from error
    return {"created_count": created_count, "total_rows": result["total_rows"]}


@router.get("/products/export")
def export_products(
    user: StaffUser,
    file_format: Literal["xlsx", "pdf"] = "xlsx",
    customer_id: UUID | None = None,
    db: Session = Depends(get_db),
) -> Response:
    query = db.query(Product).options(joinedload(Product.customer))
    customer_ids = accessible_customer_ids(db, user)
    if customer_ids is not None:
        query = query.filter(Product.customer_id.in_(customer_ids))
    if customer_id is not None:
        require_customer_access(db, user, customer_id)
        query = query.filter(Product.customer_id == customer_id)
    products = query.filter(Product.is_active.is_(True)).order_by(Product.sku).limit(
        _export_row_limit(file_format) + 1
    ).all()
    _reject_oversized_export(products, file_format)
    headers = [
        "SKU",
        "UPC",
        "EAN-13",
        "Product",
        "Customer code",
        "Customer",
        "Description",
        "Tracks lot",
        "Tracks expiry",
        "Active",
    ]
    rows = [
        [
            item.sku,
            item.upc or "",
            item.ean13 or "",
            item.name,
            item.customer.code,
            item.customer.name,
            item.description or "",
            item.tracks_lot,
            item.tracks_expiry,
            item.is_active,
        ]
        for item in products
    ]
    return _render_export(
        file_format,
        "WMS Product Catalog",
        "Products",
        headers,
        rows,
        "wms-products",
    )


@router.get("/inventory/export")
def export_inventory(
    user: StaffUser,
    file_format: Literal["xlsx", "pdf"] = "xlsx",
    warehouse_id: UUID | None = None,
    customer_id: UUID | None = None,
    product_search: str | None = None,
    db: Session = Depends(get_db),
) -> Response:
    query = (
        db.query(InventoryItem)
        .join(InventoryItem.product)
        .options(
            joinedload(InventoryItem.warehouse),
            joinedload(InventoryItem.location),
            joinedload(InventoryItem.product).joinedload(Product.customer),
        )
    )
    customer_ids = accessible_customer_ids(db, user)
    warehouse_ids = accessible_warehouse_ids(db, user)
    if customer_ids is not None:
        query = query.filter(Product.customer_id.in_(customer_ids))
    if warehouse_ids is not None:
        query = query.filter(InventoryItem.warehouse_id.in_(warehouse_ids))
        query = query.join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == Product.customer_id,
                CustomerFacility.warehouse_id == InventoryItem.warehouse_id,
            ),
        )
    if warehouse_id is not None:
        require_warehouse_access(db, user, warehouse_id)
        query = query.filter(InventoryItem.warehouse_id == warehouse_id)
    if customer_id is not None:
        require_customer_access(db, user, customer_id)
        query = query.filter(Product.customer_id == customer_id)
    if product_search:
        term = f"%{product_search.strip()}%"
        query = query.filter(
            (Product.sku.ilike(term)) | (Product.name.ilike(term))
        )
    items = query.order_by(Product.sku, InventoryItem.warehouse_id).limit(
        _export_row_limit(file_format) + 1
    ).all()
    _reject_oversized_export(items, file_format)
    headers = [
        "Warehouse code",
        "Warehouse",
        "Location",
        "Customer code",
        "Customer",
        "SKU",
        "Product",
        "Lot",
        "Expiry date",
        "On hand",
        "Allocated",
        "Available",
        "Status",
    ]
    rows = [
        [
            item.warehouse.code,
            item.warehouse.name,
            item.location.name if item.location else "",
            item.product.customer.code,
            item.product.customer.name,
            item.product.sku,
            item.product.name,
            item.lot_number,
            item.expiry_date or "",
            item.quantity_each,
            item.allocated_quantity,
            item.quantity_each - item.allocated_quantity,
            item.status,
        ]
        for item in items
    ]
    return _render_export(
        file_format,
        "WMS Inventory",
        "Inventory",
        headers,
        rows,
        "wms-inventory",
    )
