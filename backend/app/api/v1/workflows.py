import json
import hashlib
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from openpyxl import Workbook
from sqlalchemy import and_, case, func, or_, update
from sqlalchemy.orm import Session, joinedload

from app.api.deps import (
    AdminUser,
    CurrentUser,
    CustomerUser,
    StaffUser,
    accessible_customer_ids,
    accessible_warehouse_ids,
    require_customer_access,
    require_customer_facility,
    require_warehouse_access,
)
from app.core.config import settings
from app.core.security import hash_password, hash_session_token, new_session_token, verify_password
from app.db.session import get_db
from app.models import (
    AuditLog,
    BillableEvent,
    BillingRate,
    BillingRun,
    BillingRunLine,
    CountrySetting,
    CustomerAccount,
    CustomerFacility,
    CustomerMembership,
    DeliveryEvent,
    InboundException,
    InboundReceiptEvent,
    LogisticUnit,
    InboundLine,
    InboundOrder,
    IntegrationCredential,
    InventoryItem,
    InventoryMovement,
    Location,
    OutboundAllocation,
    OutboundLine,
    OutboundOrder,
    OutboundPickScanEvent,
    Product,
    ProductClassification,
    ReturnLine,
    ReturnOrder,
    User,
    UserSession,
    Warehouse,
    WarehouseMember,
)
from app.schemas.runtime import (
    CustomerCreate,
    CustomerUpdate,
    ASNCreate,
    InboundExceptionResolve,
    LogisticUnitCreate,
    UnknownInboundExceptionCreate,
    InboundCreate,
    InventoryAdjustment,
    LocationCreate,
    LoginRequest,
    OutboundCreate,
    OutboundPickScan,
    PutawayInput,
    BillingRateCreate,
    BillingRunCreate,
    BillableEventReview,
    DeliveryEventCreate,
    IntegrationKeyCreate,
    ProductClassificationCreate,
    ProductClassificationReview,
    CountrySettingCreate,
    PortalUserCreate,
    ProductCreate,
    ReceiveRequest,
    ReturnCreate,
    ReturnDispositionInput,
    ReturnReceiveInput,
    ShipmentDispatchInput,
    StaffUserCreate,
    UserAccessUpdate,
    WarehouseCreate,
)


router = APIRouter(tags=["wms"])


def _http_error(code: int, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail=message)


def integration_credential(
    x_wms_api_key: str = Header(default="", alias="X-WMS-API-Key"),
    db: Session = Depends(get_db),
) -> IntegrationCredential:
    if not x_wms_api_key.startswith("wms_live_"):
        raise _http_error(401, "A valid integration API key is required")
    key_hash = hashlib.sha256(x_wms_api_key.encode("utf-8")).hexdigest()
    credential = (
        db.query(IntegrationCredential)
        .filter(
            IntegrationCredential.key_hash == key_hash,
            IntegrationCredential.is_active.is_(True),
        )
        .one_or_none()
    )
    if credential is None:
        raise _http_error(401, "A valid integration API key is required")
    expires_at = credential.expires_at
    if expires_at is not None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at <= datetime.now(timezone.utc):
            raise _http_error(401, "Integration API key has expired")
    now = datetime.now(timezone.utc)
    window_start = now.replace(second=0, microsecond=0)
    new_window = or_(
        IntegrationCredential.rate_window_start.is_(None),
        IntegrationCredential.rate_window_start != window_start,
    )
    rate_result = db.execute(
        update(IntegrationCredential)
        .where(IntegrationCredential.id == credential.id)
        .values(
            rate_window_start=case(
                (new_window, window_start),
                else_=IntegrationCredential.rate_window_start,
            ),
            rate_window_requests=case(
                (new_window, 1),
                else_=IntegrationCredential.rate_window_requests + 1,
            ),
            last_used_at=now,
        )
        .returning(
            IntegrationCredential.rate_window_requests,
            IntegrationCredential.rate_limit_per_minute,
        )
    ).one()
    db.commit()
    if rate_result.rate_window_requests > rate_result.rate_limit_per_minute:
        retry_after = max(1, 60 - now.second)
        raise HTTPException(
            status_code=429,
            detail="Integration API rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
    return credential


def require_integration_scope(
    credential: IntegrationCredential, required_scope: str
) -> None:
    if required_scope not in json.loads(credential.scopes):
        raise _http_error(403, f"Integration key lacks the {required_scope} scope")


def _audit(
    db: Session,
    request: Request,
    actor: User,
    entity_type: str,
    entity_id: UUID,
    action: str,
    changes: dict[str, Any] | None = None,
) -> None:
    audit_changes = dict(changes or {})
    integration_key_id = getattr(request.state, "integration_key_id", None)
    if integration_key_id is not None:
        audit_changes["integration_key_id"] = str(integration_key_id)
    db.add(
        AuditLog(
            entity_type=entity_type,
            entity_id=entity_id,
            action=action,
            changes=json.dumps(audit_changes, sort_keys=True) if audit_changes else None,
            performed_by=actor.id,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent", "")[:500],
        )
    )


def _user_data(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "customer_id": user.customer_id,
        "customer_name": user.customer.name if user.customer else None,
        "customer_ids": [membership.customer_id for membership in user.customer_memberships],
        "warehouse_ids": [membership.warehouse_id for membership in user.warehouse_members],
        "is_active": user.is_active,
    }


def _warehouse_data(warehouse: Warehouse) -> dict[str, Any]:
    return {
        "id": warehouse.id,
        "name": warehouse.name,
        "code": warehouse.code,
        "slug": warehouse.slug,
        "address": warehouse.address,
        "country_code": warehouse.country_code,
        "time_zone": warehouse.time_zone,
        "is_active": warehouse.is_active,
        "created_at": warehouse.created_at,
    }


def _customer_data(customer: CustomerAccount) -> dict[str, Any]:
    return {
        "id": customer.id,
        "name": customer.name,
        "code": customer.code,
        "contact_email": customer.contact_email,
        "time_zone": customer.time_zone,
        "warehouse_ids": [
            assignment.warehouse_id for assignment in customer.facility_assignments
        ],
        "is_active": customer.is_active,
        "created_at": customer.created_at,
    }


def _product_data(product: Product) -> dict[str, Any]:
    return {
        "id": product.id,
        "customer_id": product.customer_id,
        "customer_name": product.customer.name if product.customer else None,
        "sku": product.sku,
        "upc": product.upc,
        "ean13": product.ean13,
        "name": product.name,
        "description": product.description,
        "country_of_origin": product.country_of_origin,
        "tracks_lot": product.tracks_lot,
        "tracks_expiry": product.tracks_expiry,
        "is_active": product.is_active,
        "created_at": product.created_at,
    }


def _location_data(location: Location) -> dict[str, Any]:
    return {
        "id": location.id,
        "warehouse_id": location.warehouse_id,
        "warehouse_name": location.warehouse.name if location.warehouse else None,
        "name": location.name,
        "type": location.type,
        "capacity": location.capacity,
        "status": location.status,
        "description": location.description,
    }


def _inventory_data(item: InventoryItem) -> dict[str, Any]:
    product = item.product
    return {
        "id": item.id,
        "warehouse_id": item.warehouse_id,
        "warehouse_name": item.warehouse.name if item.warehouse else None,
        "customer_id": product.customer_id if product else None,
        "customer_name": product.customer.name if product and product.customer else None,
        "product_id": item.product_id,
        "sku": product.sku if product else None,
        "product_name": product.name if product else None,
        "location_id": item.location_id,
        "location_name": item.location.name if item.location else None,
        "quantity_each": item.quantity_each,
        "allocated_quantity": item.allocated_quantity,
        "available_quantity": item.quantity_each - item.allocated_quantity,
        "lot_number": item.lot_number,
        "expiry_date": item.expiry_date,
        "status": item.status,
        "last_updated": item.last_updated,
    }


def _inbound_data(order: InboundOrder) -> dict[str, Any]:
    return {
        "id": order.id,
        "warehouse_id": order.warehouse_id,
        "warehouse_name": order.warehouse.name if order.warehouse else None,
        "customer_id": order.customer_id,
        "customer_name": order.customer.name if order.customer else None,
        "po_reference": order.po_reference,
        "asn_reference": order.asn_reference,
        "status": order.status,
        "expected_date": order.expected_date,
        "expected_arrival": order.expected_arrival,
        "sender_name": order.sender_name,
        "transport_reference": order.transport_reference,
        "received_date": order.received_date,
        "created_at": order.created_at,
        "exceptions": [
            {
                "id": item.id,
                "inbound_line_id": item.inbound_line_id,
                "exception_type": item.exception_type,
                "expected_quantity": item.expected_quantity,
                "actual_quantity": item.actual_quantity,
                "disposition": item.disposition,
                "reason": item.reason,
                "created_at": item.created_at,
                "resolved_at": item.resolved_at,
            }
            for item in order.exceptions
        ],
        "lines": [
            {
                "id": line.id,
                "product_id": line.product_id,
                "sku": line.product.sku,
                "product_name": line.product.name,
                "quantity_ordered": line.quantity_ordered,
                "quantity_received": line.quantity_received,
                "unit_of_measure": line.unit_of_measure,
                "location_id": line.location_id,
                "location_name": line.location.name if line.location else None,
                "lot_number": line.lot_number,
                "expiry_date": line.expiry_date,
                "status": line.status,
            }
            for line in order.lines
        ],
    }


def _outbound_data(order: OutboundOrder) -> dict[str, Any]:
    return {
        "id": order.id,
        "order_number": order.order_number,
        "warehouse_id": order.warehouse_id,
        "warehouse_name": order.warehouse.name if order.warehouse else None,
        "customer_id": order.customer_id,
        "customer_name": order.customer.name if order.customer else None,
        "ship_to_name": order.ship_to_name,
        "ship_to_address": order.ship_to_address,
        "ship_to_country": order.ship_to_country,
        "customer_reference": order.client_reference,
        "carrier": order.carrier,
        "carrier_service": order.carrier_service,
        "tracking_reference": order.tracking_reference,
        "cod_amount": float(order.cod_amount) if order.cod_amount is not None else None,
        "cod_currency": order.cod_currency,
        "cod_status": order.cod_status,
        "status": order.status,
        "priority": order.priority,
        "total_quantity": order.total_quantity,
        "shipped_date": order.shipped_date,
        "created_at": order.created_at,
        "lines": [
            {
                "id": line.id,
                "product_id": line.product_id,
                "sku": line.product.sku,
                "product_name": line.product.name,
                "quantity": line.quantity,
                "quantity_picked": line.quantity_picked,
                "pick_status": line.pick_status,
                "allocations": [
                    {
                        "location_code": allocation.inventory_item.location.name
                        if allocation.inventory_item.location
                        else None,
                        "lot_number": allocation.inventory_item.lot_number,
                        "quantity_allocated": allocation.quantity_allocated,
                        "quantity_picked": allocation.quantity_picked,
                    }
                    for allocation in line.allocations
                ],
            }
            for line in order.lines
        ],
    }


def _load_inbound(db: Session, order_id: UUID) -> InboundOrder:
    order = (
        db.query(InboundOrder)
        .options(
            joinedload(InboundOrder.warehouse),
            joinedload(InboundOrder.customer),
            joinedload(InboundOrder.lines).joinedload(InboundLine.product),
            joinedload(InboundOrder.lines).joinedload(InboundLine.location),
            joinedload(InboundOrder.exceptions),
        )
        .filter(InboundOrder.id == order_id)
        .one_or_none()
    )
    if order is None:
        raise _http_error(404, "Inbound order not found")
    return order


def _load_outbound(db: Session, order_id: UUID) -> OutboundOrder:
    order = (
        db.query(OutboundOrder)
        .options(
            joinedload(OutboundOrder.warehouse),
            joinedload(OutboundOrder.customer),
            joinedload(OutboundOrder.lines).joinedload(OutboundLine.product),
            joinedload(OutboundOrder.lines)
            .joinedload(OutboundLine.allocations)
            .joinedload(OutboundAllocation.inventory_item)
            .joinedload(InventoryItem.location),
        )
        .filter(OutboundOrder.id == order_id)
        .one_or_none()
    )
    if order is None:
        raise _http_error(404, "Outbound order not found")
    return order


def _inbound_reference_retry(
    db: Session, customer_id: UUID, payload: InboundCreate
) -> dict[str, Any] | None:
    if not payload.asn_reference:
        return None
    existing_id = (
        db.query(InboundOrder.id)
        .filter(
            InboundOrder.customer_id == customer_id,
            InboundOrder.asn_reference == payload.asn_reference,
        )
        .scalar()
    )
    if existing_id is None:
        return None
    existing = _load_inbound(db, existing_id)
    existing_lines = sorted(
        [
            (
                line.product_id,
                line.quantity_ordered,
                line.unit_of_measure,
                line.location_id,
                line.lot_number,
                line.expiry_date,
            )
            for line in existing.lines
        ],
        key=repr,
    )
    requested_lines = sorted(
        [
            (
                line.product_id,
                line.quantity_ordered,
                line.unit_of_measure,
                line.location_id,
                line.lot_number,
                line.expiry_date.isoformat() if line.expiry_date else None,
            )
            for line in payload.lines
        ],
        key=repr,
    )
    if (
        existing.warehouse_id != payload.warehouse_id
        or existing.po_reference != payload.po_reference
        or existing.sender_name != payload.sender_name
        or existing.expected_arrival != payload.expected_arrival
        or existing.transport_reference != payload.transport_reference
        or existing.expected_date
        != (payload.expected_date.isoformat() if payload.expected_date else None)
        or existing_lines != requested_lines
    ):
        raise _http_error(
            409, "ASN reference already exists with different shipment details"
        )
    return _inbound_data(existing)


def _outbound_reference_retry(
    db: Session, customer_id: UUID, payload: OutboundCreate
) -> dict[str, Any] | None:
    if not payload.customer_reference:
        return None
    existing_id = (
        db.query(OutboundOrder.id)
        .filter(
            OutboundOrder.customer_id == customer_id,
            OutboundOrder.client_reference == payload.customer_reference,
        )
        .scalar()
    )
    if existing_id is None:
        return None
    existing = _load_outbound(db, existing_id)
    existing_lines = sorted(
        (line.product_id, line.quantity) for line in existing.lines
    )
    requested_lines = sorted(
        (line.product_id, line.quantity) for line in payload.lines
    )
    if (
        existing.warehouse_id != payload.warehouse_id
        or existing.priority != payload.priority
        or existing.picking_strategy != payload.picking_strategy
        or existing.cod_amount != payload.cod_amount
        or existing.cod_currency != payload.cod_currency
        or existing.ship_to_name != payload.ship_to_name
        or existing.ship_to_address != payload.ship_to_address
        or existing.ship_to_country != payload.ship_to_country
        or existing_lines != requested_lines
    ):
        raise _http_error(
            409, "Client reference already exists with different order details"
        )
    return _outbound_data(existing)


def _return_data(return_order: ReturnOrder) -> dict[str, Any]:
    return {
        "id": return_order.id,
        "rma_reference": return_order.rma_reference,
        "customer_id": return_order.customer_id,
        "customer_name": return_order.customer.name if return_order.customer else None,
        "warehouse_id": return_order.warehouse_id,
        "warehouse_name": return_order.warehouse.name if return_order.warehouse else None,
        "outbound_order_id": return_order.outbound_order_id,
        "reason": return_order.reason,
        "status": return_order.status,
        "created_at": return_order.created_at,
        "lines": [
            {
                "id": line.id,
                "product_id": line.product_id,
                "sku": line.product.sku,
                "product_name": line.product.name,
                "outbound_line_id": line.outbound_line_id,
                "quantity": line.quantity,
                "received_quantity": line.received_quantity,
                "lot_number": line.lot_number,
                "disposition": line.disposition,
                "location_id": line.location_id,
                "inspection_note": line.inspection_note,
            }
            for line in return_order.lines
        ],
    }


def _record_billable_event(
    db: Session,
    *,
    customer_id: UUID,
    warehouse_id: UUID,
    event_type: str,
    source_type: str,
    source_id: UUID,
    quantity: int,
    unit: str,
) -> BillableEvent:
    event_date = datetime.now(timezone.utc).date()
    rate = (
        db.query(BillingRate)
        .filter(
            BillingRate.customer_id == customer_id,
            BillingRate.event_type == event_type,
            BillingRate.unit == unit,
            BillingRate.effective_from <= event_date,
            or_(BillingRate.effective_to.is_(None), BillingRate.effective_to >= event_date),
        )
        .order_by(BillingRate.effective_from.desc(), BillingRate.version.desc())
        .first()
    )
    event = (
        db.query(BillableEvent)
        .filter(
            BillableEvent.customer_id == customer_id,
            BillableEvent.source_type == source_type,
            BillableEvent.source_id == source_id,
            BillableEvent.event_type == event_type,
        )
        .with_for_update()
        .one_or_none()
    )
    if event is not None and event.status in {"APPROVED", "DISPUTED", "FINALIZED"}:
        return event
    if event is None:
        event = BillableEvent(
            customer_id=customer_id,
            warehouse_id=warehouse_id,
            event_type=event_type,
            source_type=source_type,
            source_id=source_id,
            quantity=quantity,
            unit=unit,
        )
        db.add(event)
    else:
        event.quantity = quantity
    event.rate_id = rate.id if rate else None
    event.unit_rate = rate.unit_rate if rate else None
    event.currency = rate.currency if rate else None
    event.status = "PENDING" if rate else "NEEDS_RATE"
    return event


def _billable_event_data(event: BillableEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "customer_id": event.customer_id,
        "warehouse_id": event.warehouse_id,
        "event_type": event.event_type,
        "source_type": event.source_type,
        "source_id": event.source_id,
        "quantity": event.quantity,
        "unit": event.unit,
        "occurred_at": event.occurred_at,
        "rate_id": event.rate_id,
        "unit_rate": event.unit_rate,
        "currency": event.currency,
        "amount": event.quantity * event.unit_rate if event.unit_rate is not None else None,
        "status": event.status,
        "review_reason": event.review_reason,
    }


def _billing_run_data(db: Session, billing_run: BillingRun) -> dict[str, Any]:
    lines = (
        db.query(BillingRunLine)
        .filter(BillingRunLine.billing_run_id == billing_run.id)
        .order_by(BillingRunLine.currency, BillingRunLine.id)
        .all()
    )
    totals: dict[str, float] = {}
    for line in lines:
        totals[line.currency] = totals.get(line.currency, 0) + float(line.amount)
    start_at = datetime.combine(
        billing_run.period_start, datetime.min.time(), timezone.utc
    )
    end_at = datetime.combine(
        billing_run.period_end + timedelta(days=1), datetime.min.time(), timezone.utc
    )
    events = (
        db.query(BillableEvent)
        .filter(
            BillableEvent.customer_id == billing_run.customer_id,
            BillableEvent.occurred_at >= start_at,
            BillableEvent.occurred_at < end_at,
        )
        .all()
    )
    return {
        "id": billing_run.id,
        "customer_id": billing_run.customer_id,
        "period_start": billing_run.period_start,
        "period_end": billing_run.period_end,
        "status": billing_run.status,
        "created_at": billing_run.created_at,
        "finalized_at": billing_run.finalized_at,
        "event_counts": {
            "total": len(events),
            "needs_rate": sum(event.status == "NEEDS_RATE" for event in events),
            "pending_review": sum(event.status == "PENDING" for event in events),
            "disputed": sum(event.status == "DISPUTED" for event in events),
            "approved": sum(event.status == "APPROVED" for event in events),
            "finalized": sum(event.status == "FINALIZED" for event in events),
        },
        "totals_by_currency": totals,
        "lines": [
            {
                "event_id": line.billable_event_id,
                "rate_id": line.rate_id,
                "rate_version": line.rate_version,
                "quantity": line.quantity,
                "unit": line.unit,
                "unit_rate": line.unit_rate,
                "currency": line.currency,
                "amount": line.amount,
            }
            for line in lines
        ],
    }


def _classification_data(
    classification: ProductClassification,
) -> dict[str, Any]:
    return {
        "id": classification.id,
        "product_id": classification.product_id,
        "jurisdiction": classification.jurisdiction,
        "code_system_version": classification.code_system_version,
        "code": classification.code,
        "description": classification.description,
        "effective_from": classification.effective_from,
        "effective_to": classification.effective_to,
        "source": classification.source,
        "status": classification.status,
        "review_note": classification.review_note,
        "reviewed_at": classification.reviewed_at,
    }


def _load_return(db: Session, return_id: UUID) -> ReturnOrder:
    return_order = (
        db.query(ReturnOrder)
        .options(
            joinedload(ReturnOrder.customer),
            joinedload(ReturnOrder.warehouse),
            joinedload(ReturnOrder.lines).joinedload(ReturnLine.product),
        )
        .filter(ReturnOrder.id == return_id)
        .one_or_none()
    )
    if return_order is None:
        raise _http_error(404, "Return request not found")
    return return_order


@router.post("/auth/login")
def login(
    payload: LoginRequest,
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    user = (
        db.query(User)
        .options(joinedload(User.customer))
        .filter(func.lower(User.email) == payload.email)
        .one_or_none()
    )
    if (
        user is None
        or not user.is_active
        or (
            user.role == "customer"
            and (user.customer is None or not user.customer.is_active)
        )
        or not user.password_hash
        or not verify_password(payload.password, user.password_hash)
    ):
        raise _http_error(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")

    token = new_session_token()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.session_ttl_hours)
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_session_token(token),
            expires_at=expires_at,
        )
    )
    _audit(db, request, user, "user", user.id, "LOGIN")
    db.commit()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        max_age=settings.session_ttl_hours * 3600,
        expires=expires_at,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,
        path="/",
    )
    return {"user": _user_data(user)}


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    response: Response,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> Response:
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        session = (
            db.query(UserSession)
            .filter(
                UserSession.user_id == user.id,
                UserSession.token_hash == hash_session_token(token),
                UserSession.revoked_at.is_(None),
            )
            .one_or_none()
        )
        if session:
            session.revoked_at = datetime.now(timezone.utc)
            db.commit()
    response.delete_cookie(
        key=settings.session_cookie_name,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite=settings.session_cookie_samesite,
        path="/",
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.get("/auth/me")
def who_am_i(user: CurrentUser) -> dict[str, Any]:
    return {"user": _user_data(user)}


@router.get("/warehouses")
def list_warehouses(
    user: StaffUser,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(Warehouse).filter(Warehouse.is_active.is_(True))
    warehouse_ids = accessible_warehouse_ids(db, user)
    if warehouse_ids is not None:
        query = query.filter(Warehouse.id.in_(warehouse_ids))
    warehouses = query.order_by(Warehouse.name).all()
    return [_warehouse_data(item) for item in warehouses]


@router.post("/warehouses", status_code=status.HTTP_201_CREATED)
def create_warehouse(
    payload: WarehouseCreate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if db.query(Warehouse.id).filter(Warehouse.slug == payload.slug).first():
        raise _http_error(409, "Warehouse slug already exists")
    if (
        db.query(Warehouse.id)
        .filter(func.upper(Warehouse.code) == payload.code.upper())
        .first()
    ):
        raise _http_error(409, "Warehouse code already exists")
    warehouse = Warehouse(**payload.model_dump())
    db.add(warehouse)
    db.flush()
    _audit(db, request, user, "warehouse", warehouse.id, "CREATE")
    db.commit()
    db.refresh(warehouse)
    return _warehouse_data(warehouse)


@router.get("/locations")
def list_locations(
    user: StaffUser,
    warehouse_id: UUID | None = None,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(Location).options(joinedload(Location.warehouse))
    warehouse_ids = accessible_warehouse_ids(db, user)
    if warehouse_ids is not None:
        query = query.filter(Location.warehouse_id.in_(warehouse_ids))
    if warehouse_id:
        require_warehouse_access(db, user, warehouse_id)
        query = query.filter(Location.warehouse_id == warehouse_id)
    return [_location_data(item) for item in query.order_by(Location.name).all()]


@router.post("/locations", status_code=status.HTTP_201_CREATED)
def create_location(
    payload: LocationCreate,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    warehouse = db.get(Warehouse, payload.warehouse_id)
    if warehouse is None or not warehouse.is_active:
        raise _http_error(404, "Active warehouse not found")
    require_warehouse_access(db, user, warehouse.id)
    if (
        db.query(Location.id)
        .filter(
            Location.warehouse_id == payload.warehouse_id,
            Location.name == payload.name,
        )
        .first()
    ):
        raise _http_error(409, "Location name already exists in this warehouse")
    location = Location(**payload.model_dump())
    db.add(location)
    db.flush()
    _audit(db, request, user, "location", location.id, "CREATE")
    db.commit()
    db.refresh(location)
    return _location_data(location)


@router.get("/customers")
def list_customers(
    user: StaffUser,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(CustomerAccount).options(
        joinedload(CustomerAccount.facility_assignments)
    )
    customer_ids = accessible_customer_ids(db, user)
    if customer_ids is not None:
        query = query.filter(
            CustomerAccount.id.in_(customer_ids),
            CustomerAccount.is_active.is_(True),
        )
    return [_customer_data(item) for item in query.order_by(CustomerAccount.name).all()]


def _validate_assignment_ids(
    db: Session, customer_ids: list[UUID], warehouse_ids: list[UUID]
) -> None:
    if customer_ids and (
        db.query(CustomerAccount.id)
        .filter(
            CustomerAccount.id.in_(customer_ids),
            CustomerAccount.is_active.is_(True),
        )
        .count()
        != len(customer_ids)
    ):
        raise _http_error(404, "One or more active clients were not found")
    if warehouse_ids and (
        db.query(Warehouse.id)
        .filter(Warehouse.id.in_(warehouse_ids), Warehouse.is_active.is_(True))
        .count()
        != len(warehouse_ids)
    ):
        raise _http_error(404, "One or more active warehouses were not found")


def _replace_staff_access(
    db: Session,
    target: User,
    customer_ids: list[UUID],
    warehouse_ids: list[UUID],
    assigned_by: UUID,
) -> None:
    _validate_assignment_ids(db, customer_ids, warehouse_ids)
    target.customer_memberships.clear()
    target.warehouse_members.clear()
    db.flush()
    target.customer_memberships.extend(
        CustomerMembership(
            customer_id=customer_id,
            assigned_by=assigned_by,
        )
        for customer_id in customer_ids
    )
    target.warehouse_members.extend(
        WarehouseMember(
            warehouse_id=warehouse_id,
            role="operator",
            assigned_by=assigned_by,
        )
        for warehouse_id in warehouse_ids
    )


def _replace_customer_facilities(
    db: Session,
    customer: CustomerAccount,
    warehouse_ids: list[UUID],
    assigned_by: UUID,
) -> None:
    _validate_assignment_ids(db, [], warehouse_ids)
    current_ids = {
        assignment.warehouse_id for assignment in customer.facility_assignments
    }
    removed_ids = current_ids - set(warehouse_ids)
    if removed_ids:
        has_stock = (
            db.query(InventoryItem.id)
            .join(Product, Product.id == InventoryItem.product_id)
            .filter(
                Product.customer_id == customer.id,
                InventoryItem.warehouse_id.in_(removed_ids),
                (InventoryItem.quantity_each > 0)
                | (InventoryItem.allocated_quantity > 0),
            )
            .first()
        )
        has_open_inbound = (
            db.query(InboundOrder.id)
            .filter(
                InboundOrder.customer_id == customer.id,
                InboundOrder.warehouse_id.in_(removed_ids),
                InboundOrder.status.in_(("PENDING", "PARTIAL")),
            )
            .first()
        )
        has_open_outbound = (
            db.query(OutboundOrder.id)
            .filter(
                OutboundOrder.customer_id == customer.id,
                OutboundOrder.warehouse_id.in_(removed_ids),
                OutboundOrder.status.in_(("PENDING", "PICKING", "READY")),
            )
            .first()
        )
        if has_stock or has_open_inbound or has_open_outbound:
            raise _http_error(
                409,
                "Resolve stock and open orders before removing a client facility",
            )
    customer.facility_assignments.clear()
    db.flush()
    customer.facility_assignments.extend(
        CustomerFacility(warehouse_id=warehouse_id, assigned_by=assigned_by)
        for warehouse_id in warehouse_ids
    )


@router.post("/customers", status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerCreate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if (
        db.query(CustomerAccount.id)
        .filter(
            (CustomerAccount.code == payload.code)
            | (func.lower(CustomerAccount.name) == payload.name.lower())
        )
        .first()
    ):
        raise _http_error(409, "Customer name or code already exists")
    customer = CustomerAccount(
        **payload.model_dump(exclude={"warehouse_ids"})
    )
    db.add(customer)
    db.flush()
    _replace_customer_facilities(
        db, customer, payload.warehouse_ids, user.id
    )
    _audit(
        db,
        request,
        user,
        "customer",
        customer.id,
        "CREATE",
        {
            "code": customer.code,
            "time_zone": customer.time_zone,
            "warehouse_ids": [str(item) for item in payload.warehouse_ids],
        },
    )
    db.commit()
    db.refresh(customer)
    return _customer_data(customer)


@router.put("/customers/{customer_id}")
def update_customer(
    customer_id: UUID,
    payload: CustomerUpdate,
    request: Request,
    admin: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    customer = db.get(CustomerAccount, customer_id)
    if customer is None:
        raise _http_error(404, "Customer not found")
    if (
        db.query(CustomerAccount.id)
        .filter(
            func.lower(CustomerAccount.name) == payload.name.lower(),
            CustomerAccount.id != customer.id,
        )
        .first()
    ):
        raise _http_error(409, "Customer name already exists")
    customer.name = payload.name.strip()
    customer.contact_email = payload.contact_email
    customer.time_zone = payload.time_zone
    customer.is_active = payload.is_active
    _replace_customer_facilities(
        db, customer, payload.warehouse_ids, admin.id
    )
    _audit(
        db,
        request,
        admin,
        "customer",
        customer.id,
        "UPDATE",
        {
            "name": customer.name,
            "is_active": customer.is_active,
            "time_zone": customer.time_zone,
            "warehouse_ids": [str(item) for item in payload.warehouse_ids],
        },
    )
    db.commit()
    db.refresh(customer)
    return _customer_data(customer)


@router.post("/customers/{customer_id}/portal-user", status_code=status.HTTP_201_CREATED)
def create_portal_user(
    customer_id: UUID,
    payload: PortalUserCreate,
    request: Request,
    admin: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    customer = db.get(CustomerAccount, customer_id)
    if customer is None or not customer.is_active:
        raise _http_error(404, "Active customer not found")
    if db.query(User.id).filter(func.lower(User.email) == payload.email).first():
        raise _http_error(409, "Email address is already in use")
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role="customer",
        customer_id=customer.id,
        is_active=True,
    )
    db.add(user)
    db.flush()
    _audit(db, request, admin, "user", user.id, "CREATE", {"role": "customer"})
    db.commit()
    db.refresh(user)
    return _user_data(user)


@router.get("/users")
def list_users(
    _: AdminUser,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    users = db.query(User).options(joinedload(User.customer)).order_by(User.email).all()
    return [_user_data(user) for user in users]


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_staff_user(
    payload: StaffUserCreate,
    request: Request,
    admin: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if db.query(User.id).filter(func.lower(User.email) == payload.email).first():
        raise _http_error(409, "Email address is already in use")
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    _replace_staff_access(
        db,
        user,
        payload.customer_ids,
        payload.warehouse_ids,
        admin.id,
    )
    _audit(
        db,
        request,
        admin,
        "user",
        user.id,
        "CREATE",
        {
            "role": user.role,
            "customer_ids": [str(item) for item in payload.customer_ids],
            "warehouse_ids": [str(item) for item in payload.warehouse_ids],
        },
    )
    db.commit()
    db.refresh(user)
    return _user_data(user)


@router.put("/users/{user_id}/access")
def update_user_access(
    user_id: UUID,
    payload: UserAccessUpdate,
    request: Request,
    admin: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    target = db.query(User).filter(User.id == user_id).with_for_update().one_or_none()
    if target is None or target.role not in ("admin", "operator"):
        raise _http_error(404, "Staff user not found")
    if target.id == admin.id and not payload.is_active:
        raise _http_error(409, "You cannot deactivate your own account")
    if target.role == "admin" and not payload.is_active:
        active_admins = db.query(User.id).filter(
            User.role == "admin", User.is_active.is_(True)
        ).count()
        if active_admins <= 1:
            raise _http_error(409, "At least one active administrator is required")
    _replace_staff_access(
        db,
        target,
        payload.customer_ids,
        payload.warehouse_ids,
        admin.id,
    )
    target.is_active = payload.is_active
    _audit(
        db,
        request,
        admin,
        "user",
        target.id,
        "UPDATE_ACCESS",
        {
            "customer_ids": [str(item) for item in payload.customer_ids],
            "warehouse_ids": [str(item) for item in payload.warehouse_ids],
            "is_active": payload.is_active,
        },
    )
    db.commit()
    db.refresh(target)
    return _user_data(target)


@router.get("/products")
def list_products(
    user: StaffUser,
    customer_id: UUID | None = None,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(Product).options(joinedload(Product.customer))
    customer_ids = accessible_customer_ids(db, user)
    if customer_ids is not None:
        query = query.filter(Product.customer_id.in_(customer_ids))
    if customer_id:
        require_customer_access(db, user, customer_id)
        query = query.filter(Product.customer_id == customer_id)
    return [
        _product_data(product)
        for product in query.filter(Product.is_active.is_(True))
        .order_by(Product.sku)
        .all()
    ]


@router.post("/products", status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    customer = db.get(CustomerAccount, payload.customer_id)
    if customer is None or not customer.is_active:
        raise _http_error(404, "Active customer not found")
    require_customer_access(db, user, customer.id)
    identifiers = {
        value.casefold()
        for value in (payload.sku, payload.upc, payload.ean13)
        if value
    }
    if (
        db.query(Product.id)
        .filter(
            or_(
                func.lower(Product.sku).in_(identifiers),
                func.lower(Product.upc).in_(identifiers),
                func.lower(Product.ean13).in_(identifiers),
            )
        )
        .first()
    ):
        raise _http_error(409, "SKU, UPC, or EAN identifier already exists")
    product = Product(**payload.model_dump())
    db.add(product)
    db.flush()
    _audit(db, request, user, "product", product.id, "CREATE")
    db.commit()
    product = (
        db.query(Product)
        .options(joinedload(Product.customer))
        .filter(Product.id == product.id)
        .one()
    )
    return _product_data(product)


@router.get("/inventory")
def list_inventory(
    user: StaffUser,
    warehouse_id: UUID | None = None,
    customer_id: UUID | None = None,
    product_search: str | None = None,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(InventoryItem).join(InventoryItem.product).options(
        joinedload(InventoryItem.warehouse),
        joinedload(InventoryItem.location),
        joinedload(InventoryItem.product).joinedload(Product.customer),
    )
    if warehouse_id:
        require_warehouse_access(db, user, warehouse_id)
        query = query.filter(InventoryItem.warehouse_id == warehouse_id)
    if customer_id:
        require_customer_access(db, user, customer_id)
        query = query.filter(Product.customer_id == customer_id)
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
    if product_search:
        term = f"%{product_search.strip()}%"
        query = query.filter(
            (Product.sku.ilike(term)) | (Product.name.ilike(term))
        )
    return [_inventory_data(item) for item in query.order_by(InventoryItem.last_updated.desc()).all()]


@router.post("/inventory/{inventory_id}/putaway")
def putaway_inventory(
    inventory_id: UUID,
    payload: PutawayInput,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    source = (
        db.query(InventoryItem)
        .options(joinedload(InventoryItem.product))
        .filter(InventoryItem.id == inventory_id)
        .with_for_update()
        .one_or_none()
    )
    if source is None or source.product is None:
        raise _http_error(404, "Inventory item not found")
    require_customer_facility(db, user, source.product.customer_id, source.warehouse_id)
    destination = (
        db.query(Location)
        .filter(Location.id == payload.destination_location_id)
        .with_for_update()
        .one_or_none()
    )
    if destination is None or destination.warehouse_id != source.warehouse_id:
        raise _http_error(422, "Destination must belong to the stock warehouse")
    if destination.status != "ACTIVE":
        raise _http_error(409, "Destination location is not active")
    if destination.id == source.location_id:
        raise _http_error(409, "Stock is already in the destination location")
    if source.status == "QUARANTINE" and destination.type.casefold() != "quarantine":
        raise _http_error(409, "Quarantined stock must remain in a quarantine location")
    destination_status = (
        "QUARANTINE" if destination.type.casefold() == "quarantine" else source.status
    )
    available_to_move = source.quantity_each - source.allocated_quantity
    if payload.quantity > available_to_move:
        raise _http_error(409, "Putaway quantity exceeds unallocated stock")

    target = (
        db.query(InventoryItem)
        .filter(
            InventoryItem.warehouse_id == source.warehouse_id,
            InventoryItem.product_id == source.product_id,
            InventoryItem.location_id == destination.id,
            InventoryItem.lot_number == source.lot_number,
            InventoryItem.status == destination_status,
        )
        .with_for_update()
        .one_or_none()
    )
    if target is not None and (
        target.expiry_date != source.expiry_date
        or target.serial_number != source.serial_number
    ):
        raise _http_error(409, "Destination stock has conflicting traceability details")

    source.quantity_each -= payload.quantity
    if target is None:
        target = InventoryItem(
            warehouse_id=source.warehouse_id,
            product_id=source.product_id,
            location_id=destination.id,
            quantity_each=payload.quantity,
            lot_number=source.lot_number,
            batch_number=source.batch_number,
            serial_number=source.serial_number,
            expiry_date=source.expiry_date,
            status=destination_status,
        )
        db.add(target)
    else:
        target.quantity_each += payload.quantity
    transfer_id = uuid4()
    db.add_all(
        [
            InventoryMovement(
                warehouse_id=source.warehouse_id,
                product_id=source.product_id,
                location_id=source.location_id,
                quantity_change=-payload.quantity,
                movement_type="PUTAWAY_OUT",
                reference_type="putaway",
                reference_id=transfer_id,
                performed_by=user.id,
            ),
            InventoryMovement(
                warehouse_id=source.warehouse_id,
                product_id=source.product_id,
                location_id=destination.id,
                quantity_change=payload.quantity,
                movement_type="PUTAWAY_IN",
                reference_type="putaway",
                reference_id=transfer_id,
                performed_by=user.id,
            ),
        ]
    )
    _audit(
        db,
        request,
        user,
        "inventory_item",
        source.id,
        "PUTAWAY",
        {"destination_location_id": str(destination.id), "quantity": payload.quantity},
    )
    db.flush()
    target_id = target.id
    db.commit()
    return _inventory_data(
        db.query(InventoryItem)
        .options(
            joinedload(InventoryItem.product),
            joinedload(InventoryItem.location),
            joinedload(InventoryItem.warehouse),
        )
        .filter(InventoryItem.id == target_id)
        .one()
    )


@router.post("/inventory/adjustments", status_code=status.HTTP_201_CREATED)
def adjust_inventory(
    payload: InventoryAdjustment,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    warehouse = db.get(Warehouse, payload.warehouse_id)
    product = db.get(Product, payload.product_id)
    location = db.get(Location, payload.location_id)
    if warehouse is None or product is None or location is None:
        raise _http_error(404, "Warehouse, product, or location not found")
    require_customer_facility(db, user, product.customer_id, warehouse.id)
    if location.warehouse_id != warehouse.id:
        raise _http_error(422, "Location does not belong to the selected warehouse")
    item = (
        db.query(InventoryItem)
        .filter(
            InventoryItem.warehouse_id == warehouse.id,
            InventoryItem.product_id == product.id,
            InventoryItem.location_id == location.id,
            InventoryItem.lot_number == payload.lot_number,
            InventoryItem.status == "AVAILABLE",
        )
        .with_for_update()
        .one_or_none()
    )
    if item is None:
        if payload.quantity_change < 0:
            raise _http_error(409, "Cannot remove stock that is not in inventory")
        item = InventoryItem(
            warehouse_id=warehouse.id,
            product_id=product.id,
            location_id=location.id,
            lot_number=payload.lot_number,
            quantity_each=payload.quantity_change,
            status="AVAILABLE",
        )
        db.add(item)
        db.flush()
    else:
        new_quantity = item.quantity_each + payload.quantity_change
        if new_quantity < item.allocated_quantity:
            raise _http_error(409, "Adjustment would reduce stock below allocated quantity")
        item.quantity_each = new_quantity
        item.status = "AVAILABLE" if new_quantity else "QUARANTINE"

    movement = InventoryMovement(
        warehouse_id=warehouse.id,
        product_id=product.id,
        location_id=location.id,
        quantity_change=payload.quantity_change,
        movement_type="ADJUSTMENT",
        reference_type="manual",
        reference_id=item.id,
        performed_by=user.id,
    )
    db.add(movement)
    _audit(
        db,
        request,
        user,
        "inventory",
        item.id,
        "ADJUST",
        {
            "quantity_change": payload.quantity_change,
            "reason": payload.reason,
            "notes": payload.notes,
        },
    )
    db.commit()
    db.refresh(item)
    return {"inventory": _inventory_data(item), "movement_id": movement.id}


@router.post("/inbound", status_code=status.HTTP_201_CREATED)
def create_inbound(
    payload: InboundCreate,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    warehouse = db.get(Warehouse, payload.warehouse_id)
    customer = db.get(CustomerAccount, payload.customer_id)
    if warehouse is None or not warehouse.is_active:
        raise _http_error(404, "Active warehouse not found")
    if customer is None or not customer.is_active:
        raise _http_error(404, "Active customer not found")
    require_customer_facility(db, user, customer.id, warehouse.id)
    retry = _inbound_reference_retry(db, customer.id, payload)
    if retry is not None:
        return retry
    if payload.asn_reference and db.query(InboundOrder.id).filter(
        InboundOrder.customer_id == customer.id,
        InboundOrder.asn_reference == payload.asn_reference.strip(),
    ).first():
        raise _http_error(409, "ASN reference already exists for this client")
    products = {
        item.id: item
        for item in db.query(Product)
        .filter(Product.id.in_([line.product_id for line in payload.lines]))
        .all()
    }
    if len(products) != len({line.product_id for line in payload.lines}):
        raise _http_error(404, "One or more products were not found")
    if any(not products[line.product_id].is_active for line in payload.lines):
        raise _http_error(422, "Inbound products must be active")
    for line in payload.lines:
        product = products[line.product_id]
        if product.customer_id != customer.id:
            raise _http_error(422, "Inbound line product belongs to another customer")
        if product.tracks_expiry and not line.expiry_date:
            raise _http_error(422, f"Expiry date is required for SKU {product.sku}")
        if line.location_id:
            location = db.get(Location, line.location_id)
            if location is None or location.warehouse_id != warehouse.id:
                raise _http_error(422, "Inbound location must belong to its warehouse")

    order = InboundOrder(
        warehouse_id=warehouse.id,
        customer_id=customer.id,
        created_by=user.id,
        po_reference=payload.po_reference,
        asn_reference=payload.asn_reference,
        storer=customer.name,
        status="PENDING",
        expected_date=payload.expected_date.isoformat() if payload.expected_date else None,
        expected_arrival=payload.expected_arrival,
        sender_name=payload.sender_name,
        transport_reference=payload.transport_reference,
        notes=payload.notes,
    )
    db.add(order)
    db.flush()
    for line in payload.lines:
        db.add(
            InboundLine(
                order_id=order.id,
                product_id=line.product_id,
                quantity_ordered=line.quantity_ordered,
                location_id=line.location_id,
                lot_number=line.lot_number,
                expiry_date=line.expiry_date.isoformat() if line.expiry_date else None,
                unit_of_measure=line.unit_of_measure,
                status="PENDING",
            )
        )
    _audit(db, request, user, "inbound_order", order.id, "CREATE")
    db.commit()
    return _inbound_data(_load_inbound(db, order.id))


@router.post("/asns", status_code=status.HTTP_201_CREATED)
def create_asn(
    payload: ASNCreate,
    request: Request,
    user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if user.role == "customer":
        if user.customer_id != payload.customer_id:
            raise _http_error(404, "Client not found")
    elif user.role not in ("admin", "operator"):
        raise _http_error(403, "Staff access required")
    return create_inbound(
        InboundCreate(**payload.model_dump()),
        request,
        user,
        db,
    )


@router.get("/inbound")
def list_inbound(
    user: StaffUser,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(InboundOrder)
    customer_ids = accessible_customer_ids(db, user)
    warehouse_ids = accessible_warehouse_ids(db, user)
    if customer_ids is not None:
        query = query.filter(InboundOrder.customer_id.in_(customer_ids))
    if warehouse_ids is not None:
        query = query.filter(InboundOrder.warehouse_id.in_(warehouse_ids))
        query = query.join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == InboundOrder.customer_id,
                CustomerFacility.warehouse_id == InboundOrder.warehouse_id,
            ),
        )
    orders = (
        query
        .options(
            joinedload(InboundOrder.warehouse),
            joinedload(InboundOrder.customer),
            joinedload(InboundOrder.lines).joinedload(InboundLine.product),
            joinedload(InboundOrder.lines).joinedload(InboundLine.location),
            joinedload(InboundOrder.exceptions),
        )
        .order_by(InboundOrder.created_at.desc())
        .all()
    )
    return [_inbound_data(order) for order in orders]


@router.post("/inbound/{order_id}/receive")
def receive_inbound(
    order_id: UUID,
    payload: ReceiveRequest,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    order = (
        db.query(InboundOrder)
        .options(joinedload(InboundOrder.lines).joinedload(InboundLine.product))
        .filter(InboundOrder.id == order_id)
        .with_for_update(of=InboundOrder)
        .one_or_none()
    )
    if order is None:
        raise _http_error(404, "Inbound order not found")
    require_customer_facility(db, user, order.customer_id, order.warehouse_id)
    request_hash = hashlib.sha256(
        json.dumps(
            payload.model_dump(mode="json", exclude={"request_id"}),
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    prior_receipt = (
        db.query(InboundReceiptEvent)
        .filter(
            InboundReceiptEvent.inbound_order_id == order.id,
            InboundReceiptEvent.request_id == payload.request_id,
        )
        .one_or_none()
    )
    if prior_receipt is not None:
        if prior_receipt.request_hash != request_hash:
            raise _http_error(409, "Receipt request id was reused with different details")
        return _inbound_data(_load_inbound(db, order.id))
    if order.status == "RECEIVED":
        raise _http_error(409, "Inbound order has already been received")
    requested_ids = [line.line_id for line in payload.lines]
    if len(requested_ids) != len(set(requested_ids)):
        raise _http_error(422, "Each inbound line can only appear once per receipt")

    order_lines = {line.id: line for line in order.lines}
    has_exception = False
    for receipt in payload.lines:
        line = order_lines.get(receipt.line_id)
        if line is None:
            raise _http_error(404, "Receipt line does not belong to this order")
        if line.status == "SHORT":
            raise _http_error(409, "This line was finalized short and cannot receive more units")
        if line.quantity_received + receipt.quantity > line.quantity_ordered:
            raise _http_error(409, "Received quantity cannot exceed the ordered quantity")
        location_id = receipt.location_id or line.location_id
        if location_id is None:
            raise _http_error(422, f"Select a storage location for SKU {line.product.sku}")
        location = db.get(Location, location_id)
        if location is None or location.warehouse_id != order.warehouse_id:
            raise _http_error(422, "Receipt location must belong to the order warehouse")

        inventory = (
            db.query(InventoryItem)
            .filter(
                InventoryItem.warehouse_id == order.warehouse_id,
                InventoryItem.product_id == line.product_id,
                InventoryItem.location_id == location.id,
                InventoryItem.lot_number == line.lot_number,
                InventoryItem.status == "AVAILABLE",
            )
            .with_for_update()
            .one_or_none()
        )
        if inventory is None:
            inventory = InventoryItem(
                warehouse_id=order.warehouse_id,
                product_id=line.product_id,
                location_id=location.id,
                lot_number=line.lot_number,
                expiry_date=line.expiry_date,
                quantity_each=0,
                status="AVAILABLE",
            )
            db.add(inventory)
            db.flush()
        elif inventory.expiry_date and line.expiry_date and inventory.expiry_date != line.expiry_date:
            raise _http_error(409, "The same product lot cannot have conflicting expiry dates")

        inventory.quantity_each += receipt.quantity
        inventory.status = "AVAILABLE"
        line.location_id = location.id
        line.quantity_received += receipt.quantity
        remaining_after_receipt = line.quantity_ordered - line.quantity_received
        line.status = "RECEIVED" if remaining_after_receipt == 0 else "PARTIAL"
        db.add(
            InventoryMovement(
                warehouse_id=order.warehouse_id,
                product_id=line.product_id,
                location_id=location.id,
                quantity_change=receipt.quantity,
                movement_type="RECEIPT",
                reference_type="inbound",
                reference_id=order.id,
                performed_by=user.id,
            )
        )
        if receipt.damaged_quantity:
            has_exception = True
            db.add(
                InboundException(
                    inbound_order_id=order.id,
                    inbound_line_id=line.id,
                    exception_type="DAMAGED",
                    expected_quantity=0,
                    actual_quantity=receipt.damaged_quantity,
                    disposition="PENDING",
                    created_by=user.id,
                )
            )
        if receipt.overage_quantity:
            has_exception = True
            db.add(
                InboundException(
                    inbound_order_id=order.id,
                    inbound_line_id=line.id,
                    exception_type="OVER",
                    expected_quantity=line.quantity_ordered,
                    actual_quantity=receipt.overage_quantity,
                    disposition="PENDING",
                    reason="Over-received quantity held from stock pending review",
                    created_by=user.id,
                )
            )
        if receipt.finalize_remaining and remaining_after_receipt:
            has_exception = True
            line.status = "SHORT"
            db.add(
                InboundException(
                    inbound_order_id=order.id,
                    inbound_line_id=line.id,
                    exception_type="SHORT",
                    expected_quantity=line.quantity_ordered,
                    actual_quantity=line.quantity_received,
                    disposition="PENDING",
                    reason=f"{remaining_after_receipt} expected units not received",
                    created_by=user.id,
                )
            )
    order.status = (
        "EXCEPTION"
        if has_exception or any(line.status == "SHORT" for line in order.lines)
        else (
            "RECEIVED"
            if all(
                line.quantity_received == line.quantity_ordered
                for line in order.lines
            )
            else "PARTIAL"
        )
    )
    if order.status == "RECEIVED":
        order.received_date = datetime.now(timezone.utc).date().isoformat()
        received_quantity = sum(line.quantity_received for line in order.lines)
        if received_quantity:
            _record_billable_event(
                db,
                customer_id=order.customer_id,
                warehouse_id=order.warehouse_id,
                event_type="RECEIVING",
                source_type="inbound",
                source_id=order.id,
                quantity=received_quantity,
                unit="EACH",
            )
    db.add(
        InboundReceiptEvent(
            inbound_order_id=order.id,
            request_id=payload.request_id,
            request_hash=request_hash,
            created_by=user.id,
        )
    )
    _audit(
        db,
        request,
        user,
        "inbound_order",
        order.id,
        "RECEIVE",
        {"received_lines": [str(line_id) for line_id in requested_ids]},
    )
    db.commit()
    return _inbound_data(_load_inbound(db, order.id))


@router.get("/inbound/{order_id}/exceptions")
def list_inbound_exceptions(
    order_id: UUID,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    order = db.get(InboundOrder, order_id)
    if order is None:
        raise _http_error(404, "Inbound order not found")
    require_customer_facility(db, user, order.customer_id, order.warehouse_id)
    return [
        {
            "id": item.id,
            "inbound_line_id": item.inbound_line_id,
            "exception_type": item.exception_type,
            "expected_quantity": item.expected_quantity,
            "actual_quantity": item.actual_quantity,
            "disposition": item.disposition,
            "reason": item.reason,
            "created_at": item.created_at,
            "resolved_at": item.resolved_at,
        }
        for item in db.query(InboundException)
        .filter(InboundException.inbound_order_id == order.id)
        .order_by(InboundException.created_at, InboundException.id)
        .all()
    ]


@router.post("/inbound/{order_id}/exceptions/{exception_id}/resolve")
def resolve_inbound_exception(
    order_id: UUID,
    exception_id: UUID,
    payload: InboundExceptionResolve,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    order = db.query(InboundOrder).filter(
        InboundOrder.id == order_id
    ).with_for_update().one_or_none()
    if order is None:
        raise _http_error(404, "Inbound order not found")
    require_customer_facility(db, user, order.customer_id, order.warehouse_id)
    exception = (
        db.query(InboundException)
        .filter(
            InboundException.id == exception_id,
            InboundException.inbound_order_id == order.id,
        )
        .with_for_update()
        .one_or_none()
    )
    if exception is None:
        raise _http_error(404, "Inbound exception not found")
    if exception.disposition != "PENDING":
        raise _http_error(409, "Inbound exception has already been resolved")
    if payload.disposition == "ACCEPT" and exception.exception_type == "OVER":
        raise _http_error(
            422,
            "Over-received stock cannot be added until a separate reviewed receipt is implemented",
        )
    exception.disposition = payload.disposition
    exception.reason = payload.reason
    exception.resolved_by = user.id
    exception.resolved_at = datetime.now(timezone.utc)
    db.flush()
    pending = db.query(InboundException.id).filter(
        InboundException.inbound_order_id == order.id,
        InboundException.disposition == "PENDING",
        InboundException.id != exception.id,
    ).first()
    if pending is None and order.status == "EXCEPTION":
        order.status = (
            "RECEIVED"
            if all(line.status in ("RECEIVED", "SHORT") for line in order.lines)
            else "PARTIAL"
        )
        if order.status == "RECEIVED":
            order.received_date = datetime.now(timezone.utc).date().isoformat()
    _audit(
        db,
        request,
        user,
        "inbound_exception",
        exception.id,
        "RESOLVE",
        {"disposition": payload.disposition, "reason": payload.reason},
    )
    db.commit()
    return {
        "id": exception.id,
        "disposition": exception.disposition,
        "resolved_at": exception.resolved_at,
        "order_status": order.status,
    }


@router.post("/inbound/{order_id}/exceptions/unknown")
def record_unknown_inbound_goods(
    order_id: UUID,
    payload: UnknownInboundExceptionCreate,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    order = db.get(InboundOrder, order_id)
    if order is None:
        raise _http_error(404, "Inbound order not found")
    require_customer_facility(db, user, order.customer_id, order.warehouse_id)
    exception = InboundException(
        inbound_order_id=order.id,
        exception_type="UNKNOWN",
        expected_quantity=0,
        actual_quantity=payload.actual_quantity,
        disposition="PENDING",
        reason=payload.reason,
        created_by=user.id,
    )
    db.add(exception)
    order.status = "EXCEPTION"
    db.flush()
    _audit(
        db,
        request,
        user,
        "inbound_exception",
        exception.id,
        "CREATE_UNKNOWN",
        {"actual_quantity": payload.actual_quantity},
    )
    db.commit()
    db.refresh(exception)
    return {
        "id": exception.id,
        "exception_type": exception.exception_type,
        "actual_quantity": exception.actual_quantity,
        "disposition": exception.disposition,
    }


def _logistic_unit_data(unit: LogisticUnit) -> dict[str, Any]:
    return {
        "id": unit.id,
        "customer_id": unit.customer_id,
        "warehouse_id": unit.warehouse_id,
        "inbound_order_id": unit.inbound_order_id,
        "parent_id": unit.parent_id,
        "sscc": unit.sscc,
        "contents": json.loads(unit.contents) if unit.contents else [],
        "status": unit.status,
        "created_at": unit.created_at,
    }


@router.post("/logistic-units", status_code=status.HTTP_201_CREATED)
def create_logistic_unit(
    payload: LogisticUnitCreate,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_customer_facility(db, user, payload.customer_id, payload.warehouse_id)
    order = None
    if payload.inbound_order_id:
        order = db.get(InboundOrder, payload.inbound_order_id)
        if (
            order is None
            or order.customer_id != payload.customer_id
            or order.warehouse_id != payload.warehouse_id
        ):
            raise _http_error(404, "ASN not found")
    parent = None
    if payload.parent_sscc:
        parent = db.query(LogisticUnit).filter(
            LogisticUnit.sscc == payload.parent_sscc
        ).one_or_none()
        if (
            parent is None
            or parent.customer_id != payload.customer_id
            or parent.warehouse_id != payload.warehouse_id
        ):
            raise _http_error(404, "Parent logistic unit not found")
    if db.query(LogisticUnit.id).filter(LogisticUnit.sscc == payload.sscc).first():
        raise _http_error(409, "SSCC already exists")
    unit = LogisticUnit(
        customer_id=payload.customer_id,
        warehouse_id=payload.warehouse_id,
        inbound_order_id=payload.inbound_order_id,
        parent_id=parent.id if parent else None,
        sscc=payload.sscc,
        status="EXPECTED" if order else "RECEIVED",
    )
    db.add(unit)
    db.flush()
    _audit(db, request, user, "logistic_unit", unit.id, "CREATE", {"sscc": unit.sscc})
    db.commit()
    db.refresh(unit)
    return _logistic_unit_data(unit)


@router.get("/logistic-units/{sscc}")
def get_logistic_unit(
    sscc: str,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    unit = db.query(LogisticUnit).filter(LogisticUnit.sscc == sscc).one_or_none()
    if unit is None:
        raise _http_error(404, "Logistic unit not found")
    require_customer_facility(db, user, unit.customer_id, unit.warehouse_id)
    return _logistic_unit_data(unit)


@router.get("/outbound")
def list_outbound(
    user: StaffUser,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(OutboundOrder)
    customer_ids = accessible_customer_ids(db, user)
    warehouse_ids = accessible_warehouse_ids(db, user)
    if customer_ids is not None:
        query = query.filter(OutboundOrder.customer_id.in_(customer_ids))
    if warehouse_ids is not None:
        query = query.filter(OutboundOrder.warehouse_id.in_(warehouse_ids))
        query = query.join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == OutboundOrder.customer_id,
                CustomerFacility.warehouse_id == OutboundOrder.warehouse_id,
            ),
        )
    orders = (
        query
        .options(
            joinedload(OutboundOrder.warehouse),
            joinedload(OutboundOrder.customer),
            joinedload(OutboundOrder.lines).joinedload(OutboundLine.product),
            joinedload(OutboundOrder.lines)
            .joinedload(OutboundLine.allocations)
            .joinedload(OutboundAllocation.inventory_item)
            .joinedload(InventoryItem.location),
        )
        .order_by(OutboundOrder.created_at.desc())
        .all()
    )
    return [_outbound_data(order) for order in orders]


@router.post("/outbound", status_code=status.HTTP_201_CREATED)
def create_outbound(
    payload: OutboundCreate,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    warehouse = db.get(Warehouse, payload.warehouse_id)
    customer = db.get(CustomerAccount, payload.customer_id)
    if warehouse is None or not warehouse.is_active:
        raise _http_error(404, "Active warehouse not found")
    if customer is None or not customer.is_active:
        raise _http_error(404, "Active customer not found")
    require_customer_facility(db, user, customer.id, warehouse.id)
    retry = _outbound_reference_retry(db, customer.id, payload)
    if retry is not None:
        return retry
    product_ids = [line.product_id for line in payload.lines]
    products = {
        item.id: item
        for item in db.query(Product).filter(Product.id.in_(product_ids)).all()
    }
    if len(products) != len(set(product_ids)):
        raise _http_error(404, "One or more products were not found")
    for product in products.values():
        if product.customer_id != customer.id or not product.is_active:
            raise _http_error(422, "Outbound products must be active and owned by the selected customer")

    order = OutboundOrder(
        warehouse_id=warehouse.id,
        customer_id=customer.id,
        created_by=user.id,
        order_number=f"OUT-{datetime.now(timezone.utc):%y%m%d}-{secrets.token_hex(3).upper()}",
        client_reference=payload.customer_reference,
        cod_amount=payload.cod_amount,
        cod_currency=payload.cod_currency,
        cod_status="UNCOLLECTED" if payload.cod_amount is not None else "NOT_APPLICABLE",
        customer_name=customer.name,
        ship_to_name=payload.ship_to_name,
        ship_to_address=payload.ship_to_address,
        ship_to_country=payload.ship_to_country,
        storer=customer.name,
        status="PENDING",
        priority=payload.priority,
        picking_strategy=payload.picking_strategy,
        total_quantity=sum(line.quantity for line in payload.lines),
        notes=payload.notes,
    )
    db.add(order)
    db.flush()
    for line in payload.lines:
        db.add(
            OutboundLine(
                order_id=order.id,
                product_id=line.product_id,
                quantity=line.quantity,
                pick_status="NOT_PICKED",
            )
        )
    _audit(db, request, user, "outbound_order", order.id, "CREATE")
    db.commit()
    return _outbound_data(_load_outbound(db, order.id))


@router.post("/outbound/{order_id}/allocate")
def allocate_outbound(
    order_id: UUID,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    order = (
        db.query(OutboundOrder)
        .options(joinedload(OutboundOrder.lines))
        .filter(OutboundOrder.id == order_id)
        .with_for_update(of=OutboundOrder)
        .one_or_none()
    )
    if order is None:
        raise _http_error(404, "Outbound order not found")
    require_customer_facility(db, user, order.customer_id, order.warehouse_id)
    if order.status != "PENDING":
        raise _http_error(409, "Only pending orders can be allocated")

    for line in order.lines:
        candidate_query = db.query(InventoryItem).filter(
            InventoryItem.warehouse_id == order.warehouse_id,
            InventoryItem.product_id == line.product_id,
            InventoryItem.status == "AVAILABLE",
            InventoryItem.quantity_each > InventoryItem.allocated_quantity,
        )
        if order.picking_strategy == "FIFO":
            candidate_query = candidate_query.order_by(
                InventoryItem.last_updated, InventoryItem.id
            )
        else:
            candidate_query = candidate_query.order_by(
                InventoryItem.expiry_date.is_(None),
                InventoryItem.expiry_date,
                InventoryItem.last_updated,
                InventoryItem.id,
            )
        candidates = (
            candidate_query
            .with_for_update()
            .all()
        )
        remaining = line.quantity
        for stock in candidates:
            free_quantity = stock.quantity_each - stock.allocated_quantity
            allocated = min(free_quantity, remaining)
            if allocated <= 0:
                continue
            db.add(
                OutboundAllocation(
                    outbound_line_id=line.id,
                    inventory_item_id=stock.id,
                    quantity_allocated=allocated,
                )
            )
            stock.allocated_quantity += allocated
            remaining -= allocated
            if remaining == 0:
                break
        if remaining:
            raise _http_error(
                409,
                f"Insufficient available stock for SKU {line.product.sku}",
            )
    order.status = "PICKING"
    _audit(db, request, user, "outbound_order", order.id, "ALLOCATE")
    db.commit()
    return _outbound_data(_load_outbound(db, order.id))


@router.post("/outbound/{order_id}/pick-scan")
def scan_outbound_pick(
    order_id: UUID,
    payload: OutboundPickScan,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    order = (
        db.query(OutboundOrder)
        .options(
            joinedload(OutboundOrder.lines)
            .joinedload(OutboundLine.product),
            joinedload(OutboundOrder.lines)
            .joinedload(OutboundLine.allocations)
            .joinedload(OutboundAllocation.inventory_item)
            .joinedload(InventoryItem.location),
        )
        .filter(OutboundOrder.id == order_id)
        .with_for_update(of=OutboundOrder)
        .one_or_none()
    )
    if order is None:
        raise _http_error(404, "Outbound order not found")
    require_customer_facility(db, user, order.customer_id, order.warehouse_id)
    prior_scan = (
        db.query(OutboundPickScanEvent)
        .filter(
            OutboundPickScanEvent.outbound_order_id == order.id,
            OutboundPickScanEvent.request_id == payload.request_id,
        )
        .one_or_none()
    )
    if prior_scan is not None:
        if (
            prior_scan.location_code.casefold() != payload.location_code.strip().casefold()
            or prior_scan.product_code.casefold() != payload.product_code.strip().casefold()
            or (prior_scan.lot_number or "").casefold()
            != (payload.lot_number or "").strip().casefold()
            or prior_scan.quantity != payload.quantity
        ):
            raise _http_error(409, "Pick scan request id was reused with different details")
        return _outbound_data(_load_outbound(db, order.id))
    if order.status != "PICKING":
        raise _http_error(409, "Order must be allocated before scan-confirmed picking")

    product_code = payload.product_code.strip().casefold()
    line = next(
        (
            candidate
            for candidate in order.lines
            if product_code
            in {
                candidate.product.sku.casefold(),
                (candidate.product.upc or "").casefold(),
                (candidate.product.ean13 or "").casefold(),
            }
        ),
        None,
    )
    if line is None:
        raise _http_error(422, "Scanned product does not belong to this order")
    if line.product.tracks_lot and payload.lot_number is None:
        raise _http_error(422, "Scan the lot number for this product")
    remaining = payload.quantity
    for allocation in line.allocations:
        item = allocation.inventory_item
        location = item.location
        if (
            location is None
            or location.name.casefold() != payload.location_code.strip().casefold()
            or (
                payload.lot_number is not None
                and item.lot_number.casefold() != payload.lot_number.strip().casefold()
            )
            or allocation.quantity_picked >= allocation.quantity_allocated
        ):
            continue
        item = (
            db.query(InventoryItem)
            .filter(InventoryItem.id == item.id)
            .with_for_update()
            .one()
        )
        quantity_to_pick = min(
            remaining,
            allocation.quantity_allocated - allocation.quantity_picked,
        )
        allocation.quantity_picked += quantity_to_pick
        remaining -= quantity_to_pick
        if remaining == 0:
            break
    if remaining:
        raise _http_error(
            409,
            "Scanned location/product has insufficient outstanding allocated quantity",
        )

    line.quantity_picked = sum(
        allocation.quantity_picked for allocation in line.allocations
    )
    line.pick_status = "PICKED" if line.quantity_picked == line.quantity else "PARTIAL"
    if all(
        candidate.quantity_picked == candidate.quantity for candidate in order.lines
    ):
        order.status = "READY"
    db.add(
        OutboundPickScanEvent(
            outbound_order_id=order.id,
            request_id=payload.request_id,
            location_code=payload.location_code.strip(),
            product_code=payload.product_code.strip(),
            lot_number=payload.lot_number.strip() if payload.lot_number else None,
            quantity=payload.quantity,
            created_by=user.id,
        )
    )
    _audit(
        db,
        request,
        user,
        "outbound_order",
        order.id,
        "PICK_SCAN",
        {"sku": line.product.sku, "location": payload.location_code, "quantity": payload.quantity},
    )
    db.commit()
    return _outbound_data(_load_outbound(db, order.id))


@router.post("/outbound/{order_id}/dispatch")
def dispatch_outbound(
    order_id: UUID,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
    payload: ShipmentDispatchInput | None = None,
) -> dict[str, Any]:
    order = (
        db.query(OutboundOrder)
        .options(
            joinedload(OutboundOrder.lines)
            .joinedload(OutboundLine.allocations)
            .joinedload(OutboundAllocation.inventory_item)
        )
        .filter(OutboundOrder.id == order_id)
        .with_for_update(of=OutboundOrder)
        .one_or_none()
    )
    if order is None:
        raise _http_error(404, "Outbound order not found")
    require_customer_facility(db, user, order.customer_id, order.warehouse_id)
    if order.status != "READY":
        raise _http_error(409, "Only fully picked orders can be dispatched")
    for line in order.lines:
        if line.quantity_picked != line.quantity:
            raise _http_error(409, "Every order line must be fully picked before dispatch")
        for allocation in line.allocations:
            stock = (
                db.query(InventoryItem)
                .filter(InventoryItem.id == allocation.inventory_item_id)
                .with_for_update()
                .one()
            )
            if (
                allocation.quantity_picked != allocation.quantity_allocated
                or stock.allocated_quantity < allocation.quantity_allocated
                or stock.quantity_each < allocation.quantity_allocated
            ):
                raise _http_error(409, "Allocated stock changed; re-check the pick")
            stock.quantity_each -= allocation.quantity_allocated
            stock.allocated_quantity -= allocation.quantity_allocated
            if stock.quantity_each == 0:
                stock.status = "QUARANTINE"
            db.add(
                InventoryMovement(
                    warehouse_id=order.warehouse_id,
                    product_id=line.product_id,
                    location_id=stock.location_id,
                    quantity_change=-allocation.quantity_allocated,
                    movement_type="DISPATCH",
                    reference_type="outbound",
                    reference_id=order.id,
                    performed_by=user.id,
                )
            )
    if payload is not None:
        order.carrier = payload.carrier
        order.carrier_service = payload.carrier_service
        order.tracking_reference = payload.tracking_reference
    order.status = "SHIPPED"
    order.shipped_date = datetime.now(timezone.utc).date().isoformat()
    _record_billable_event(
        db,
        customer_id=order.customer_id,
        warehouse_id=order.warehouse_id,
        event_type="PICK",
        source_type="outbound",
        source_id=order.id,
        quantity=order.total_quantity,
        unit="EACH",
    )
    _audit(db, request, user, "outbound_order", order.id, "DISPATCH")
    db.commit()
    return _outbound_data(_load_outbound(db, order.id))


@router.get("/outbound/{order_id}/delivery-events")
def list_delivery_events(
    order_id: UUID,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    order = db.get(OutboundOrder, order_id)
    if order is None:
        raise _http_error(404, "Outbound order not found")
    require_customer_facility(db, user, order.customer_id, order.warehouse_id)
    events = (
        db.query(DeliveryEvent)
        .filter(DeliveryEvent.outbound_order_id == order.id)
        .order_by(DeliveryEvent.occurred_at, DeliveryEvent.id)
        .all()
    )
    return [
        {
            "id": event.id,
            "event_type": event.event_type,
            "source_reference": event.source_reference,
            "failure_reason": event.failure_reason,
            "collection_reference": event.collection_reference,
            "occurred_at": event.occurred_at,
        }
        for event in events
    ]


@router.post("/outbound/{order_id}/delivery-events", status_code=status.HTTP_201_CREATED)
def create_delivery_event(
    order_id: UUID,
    payload: DeliveryEventCreate,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    order = (
        db.query(OutboundOrder)
        .filter(OutboundOrder.id == order_id)
        .with_for_update()
        .one_or_none()
    )
    if order is None:
        raise _http_error(404, "Outbound order not found")
    require_customer_facility(db, user, order.customer_id, order.warehouse_id)
    prior = (
        db.query(DeliveryEvent)
        .filter(
            DeliveryEvent.outbound_order_id == order.id,
            DeliveryEvent.source_reference == payload.source_reference,
        )
        .one_or_none()
    )
    if prior is not None:
        if (
            prior.event_type != payload.event_type
            or prior.failure_reason != payload.failure_reason
            or prior.collection_reference != payload.collection_reference
        ):
            raise _http_error(409, "Event reference was already used with different details")
        return {
            "id": prior.id,
            "event_type": prior.event_type,
            "source_reference": prior.source_reference,
            "failure_reason": prior.failure_reason,
            "collection_reference": prior.collection_reference,
            "occurred_at": prior.occurred_at,
            "order_status": order.status,
            "cod_status": order.cod_status,
        }
    if order.status not in {"SHIPPED", "DELIVERED"}:
        raise _http_error(409, "Delivery events require a dispatched shipment")
    if payload.event_type in {"COD_COLLECTED", "COD_SETTLED"} and order.cod_amount is None:
        raise _http_error(409, "This shipment does not have a COD amount")
    if payload.event_type == "COD_COLLECTED" and order.cod_status != "UNCOLLECTED":
        raise _http_error(409, "COD collection is already recorded or settled")
    if payload.event_type == "COD_SETTLED" and order.cod_status != "COLLECTED":
        raise _http_error(409, "COD must be collected before settlement")

    event = DeliveryEvent(
        outbound_order_id=order.id,
        event_type=payload.event_type,
        source_reference=payload.source_reference,
        failure_reason=payload.failure_reason,
        collection_reference=payload.collection_reference,
        created_by=user.id,
    )
    db.add(event)
    if payload.event_type == "DELIVERED":
        order.status = "DELIVERED"
        order.delivered_date = datetime.now(timezone.utc).date().isoformat()
    elif payload.event_type == "COD_COLLECTED":
        order.cod_status = "COLLECTED"
    elif payload.event_type == "COD_SETTLED":
        order.cod_status = "SETTLED"
    _audit(
        db,
        request,
        user,
        "outbound_order",
        order.id,
        f"DELIVERY_{payload.event_type}",
        {"source_reference": payload.source_reference},
    )
    db.flush()
    event_data = {
        "id": event.id,
        "event_type": event.event_type,
        "source_reference": event.source_reference,
        "failure_reason": event.failure_reason,
        "collection_reference": event.collection_reference,
        "occurred_at": event.occurred_at,
        "order_status": order.status,
        "cod_status": order.cod_status,
    }
    db.commit()
    return event_data


@router.get("/returns")
def list_returns(
    user: StaffUser,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(ReturnOrder)
    customer_ids = accessible_customer_ids(db, user)
    warehouse_ids = accessible_warehouse_ids(db, user)
    if customer_ids is not None:
        query = query.filter(ReturnOrder.customer_id.in_(customer_ids))
    if warehouse_ids is not None:
        query = query.filter(ReturnOrder.warehouse_id.in_(warehouse_ids))
        query = query.join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == ReturnOrder.customer_id,
                CustomerFacility.warehouse_id == ReturnOrder.warehouse_id,
            ),
        )
    returns = (
        query.options(
            joinedload(ReturnOrder.customer),
            joinedload(ReturnOrder.warehouse),
            joinedload(ReturnOrder.lines).joinedload(ReturnLine.product),
        )
        .order_by(ReturnOrder.created_at.desc())
        .all()
    )
    return [_return_data(return_order) for return_order in returns]


@router.post("/returns", status_code=status.HTTP_201_CREATED)
def create_return(
    payload: ReturnCreate,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    warehouse = db.get(Warehouse, payload.warehouse_id)
    customer = db.get(CustomerAccount, payload.customer_id)
    if warehouse is None or customer is None:
        raise _http_error(404, "Warehouse or customer not found")
    require_customer_facility(db, user, customer.id, warehouse.id)
    if (
        db.query(ReturnOrder.id)
        .filter(
            ReturnOrder.customer_id == customer.id,
            ReturnOrder.rma_reference == payload.rma_reference,
        )
        .first()
    ):
        raise _http_error(409, "RMA reference already exists for this customer")

    outbound = None
    if payload.outbound_order_id is not None:
        outbound = db.get(OutboundOrder, payload.outbound_order_id)
        if (
            outbound is None
            or outbound.customer_id != customer.id
            or outbound.warehouse_id != warehouse.id
            or outbound.status not in {"SHIPPED", "DELIVERED"}
        ):
            raise _http_error(422, "Return must reference a shipped order for this client and facility")

    product_ids = {line.product_id for line in payload.lines}
    products = {
        product.id: product
        for product in db.query(Product).filter(Product.id.in_(product_ids)).all()
    }
    if len(products) != len(product_ids) or any(
        product.customer_id != customer.id or not product.is_active
        for product in products.values()
    ):
        raise _http_error(422, "Return lines must reference active products owned by this client")

    requested_by_outbound_line: dict[UUID, int] = {}
    for line in payload.lines:
        if outbound is None:
            if line.outbound_line_id is not None:
                raise _http_error(422, "Unlinked returns cannot reference outbound order lines")
            continue
        if line.outbound_line_id is None:
            raise _http_error(422, "Linked returns must identify the shipped order line")
        shipped_line = (
            db.query(OutboundLine)
            .filter(
                OutboundLine.id == line.outbound_line_id,
                OutboundLine.order_id == outbound.id,
                OutboundLine.product_id == line.product_id,
            )
            .one_or_none()
        )
        if shipped_line is None:
            raise _http_error(422, "Return product does not match the shipped order line")
        requested_by_outbound_line[line.outbound_line_id] = (
            requested_by_outbound_line.get(line.outbound_line_id, 0) + line.quantity
        )
    for outbound_line_id, requested_quantity in requested_by_outbound_line.items():
        already_requested = (
            db.query(func.coalesce(func.sum(ReturnLine.quantity), 0))
            .join(ReturnOrder, ReturnOrder.id == ReturnLine.return_order_id)
            .filter(
                ReturnLine.outbound_line_id == outbound_line_id,
                ReturnOrder.status != "CANCELLED",
            )
            .scalar()
        )
        shipped_quantity = db.get(OutboundLine, outbound_line_id).quantity
        if already_requested + requested_quantity > shipped_quantity:
            raise _http_error(409, "Return quantity exceeds the shipped quantity")

    return_order = ReturnOrder(
        customer_id=customer.id,
        warehouse_id=warehouse.id,
        outbound_order_id=outbound.id if outbound else None,
        rma_reference=payload.rma_reference,
        reason=payload.reason,
        created_by=user.id,
    )
    db.add(return_order)
    db.flush()
    for line in payload.lines:
        db.add(
            ReturnLine(
                return_order_id=return_order.id,
                product_id=line.product_id,
                outbound_line_id=line.outbound_line_id,
                quantity=line.quantity,
                lot_number=line.lot_number,
            )
        )
    _audit(db, request, user, "return_order", return_order.id, "CREATE")
    db.commit()
    return _return_data(_load_return(db, return_order.id))


@router.post("/returns/{return_id}/receive")
def receive_return(
    return_id: UUID,
    payload: ReturnReceiveInput,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return_order = (
        db.query(ReturnOrder)
        .options(joinedload(ReturnOrder.lines))
        .filter(ReturnOrder.id == return_id)
        .with_for_update()
        .one_or_none()
    )
    if return_order is None:
        raise _http_error(404, "Return request not found")
    require_customer_facility(
        db, user, return_order.customer_id, return_order.warehouse_id
    )
    if return_order.status not in {"OPEN", "INSPECTING"}:
        raise _http_error(409, "Return is not accepting goods")
    line = next(
        (candidate for candidate in return_order.lines if candidate.id == payload.line_id),
        None,
    )
    if line is None:
        raise _http_error(404, "Return line not found")
    if line.received_quantity + payload.quantity > line.quantity:
        raise _http_error(409, "Received quantity cannot exceed the authorized return quantity")
    line.received_quantity += payload.quantity
    if return_order.status == "OPEN":
        return_order.status = "INSPECTING"
    _audit(
        db,
        request,
        user,
        "return_order",
        return_order.id,
        "RECEIVE",
        {"line_id": str(line.id), "quantity": payload.quantity},
    )
    db.commit()
    return _return_data(_load_return(db, return_order.id))


@router.post("/returns/{return_id}/lines/{line_id}/disposition")
def disposition_return_line(
    return_id: UUID,
    line_id: UUID,
    payload: ReturnDispositionInput,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return_order = (
        db.query(ReturnOrder)
        .options(joinedload(ReturnOrder.lines).joinedload(ReturnLine.product))
        .filter(ReturnOrder.id == return_id)
        .with_for_update()
        .one_or_none()
    )
    if return_order is None:
        raise _http_error(404, "Return request not found")
    require_customer_facility(
        db, user, return_order.customer_id, return_order.warehouse_id
    )
    line = next(
        (candidate for candidate in return_order.lines if candidate.id == line_id),
        None,
    )
    if line is None:
        raise _http_error(404, "Return line not found")
    if (
        line.disposition != "PENDING"
        or line.received_quantity != line.quantity
        or line.received_quantity == 0
    ):
        raise _http_error(409, "Receive the full authorized line before disposition")

    location = None
    stock_status = None
    if payload.disposition in {"RESTOCK", "QUARANTINE"}:
        if payload.location_id is None:
            raise _http_error(422, "Select a location for restock or quarantine")
        location = db.get(Location, payload.location_id)
        if (
            location is None
            or location.warehouse_id != return_order.warehouse_id
            or location.status != "ACTIVE"
        ):
            raise _http_error(422, "Disposition location must be active in the return facility")
        if payload.disposition == "QUARANTINE":
            if location.type.casefold() != "quarantine":
                raise _http_error(422, "Quarantined goods must be put in a quarantine location")
            stock_status = "QUARANTINE"
        else:
            if location.type.casefold() == "quarantine":
                raise _http_error(422, "Use the quarantine disposition for quarantine locations")
            stock_status = "AVAILABLE"
        stock = (
            db.query(InventoryItem)
            .filter(
                InventoryItem.warehouse_id == return_order.warehouse_id,
                InventoryItem.product_id == line.product_id,
                InventoryItem.location_id == location.id,
                InventoryItem.lot_number == line.lot_number,
                InventoryItem.status == stock_status,
            )
            .with_for_update()
            .one_or_none()
        )
        if stock is None:
            stock = InventoryItem(
                warehouse_id=return_order.warehouse_id,
                product_id=line.product_id,
                location_id=location.id,
                lot_number=line.lot_number,
                quantity_each=line.received_quantity,
                status=stock_status,
            )
            db.add(stock)
        else:
            stock.quantity_each += line.received_quantity
        db.add(
            InventoryMovement(
                warehouse_id=return_order.warehouse_id,
                product_id=line.product_id,
                location_id=location.id,
                quantity_change=line.received_quantity,
                movement_type="RETURN_RESTOCK" if stock_status == "AVAILABLE" else "RETURN_QUARANTINE",
                reference_type="return",
                reference_id=return_order.id,
                performed_by=user.id,
            )
        )

    line.disposition = payload.disposition
    line.location_id = location.id if location else None
    line.inspection_note = payload.inspection_note
    line.inspected_by = user.id
    line.inspected_at = datetime.now(timezone.utc)
    if all(candidate.disposition != "PENDING" for candidate in return_order.lines):
        return_order.status = "COMPLETED"
        return_order.completed_at = datetime.now(timezone.utc)
        _record_billable_event(
            db,
            customer_id=return_order.customer_id,
            warehouse_id=return_order.warehouse_id,
            event_type="RETURN_PROCESSING",
            source_type="return",
            source_id=return_order.id,
            quantity=sum(candidate.received_quantity for candidate in return_order.lines),
            unit="EACH",
        )
    _audit(
        db,
        request,
        user,
        "return_order",
        return_order.id,
        "DISPOSITION",
        {"line_id": str(line.id), "disposition": payload.disposition},
    )
    db.commit()
    return _return_data(_load_return(db, return_order.id))


@router.get("/billing/rates")
def list_billing_rates(
    _: AdminUser,
    customer_id: UUID | None = None,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(BillingRate)
    if customer_id is not None:
        query = query.filter(BillingRate.customer_id == customer_id)
    return [
        {
            "id": rate.id,
            "customer_id": rate.customer_id,
            "event_type": rate.event_type,
            "unit": rate.unit,
            "unit_rate": rate.unit_rate,
            "currency": rate.currency,
            "effective_from": rate.effective_from,
            "effective_to": rate.effective_to,
            "version": rate.version,
        }
        for rate in query.order_by(
            BillingRate.customer_id,
            BillingRate.event_type,
            BillingRate.unit,
            BillingRate.effective_from.desc(),
        ).all()
    ]


@router.post("/billing/rates", status_code=status.HTTP_201_CREATED)
def create_billing_rate(
    payload: BillingRateCreate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    customer = db.get(CustomerAccount, payload.customer_id)
    if customer is None or not customer.is_active:
        raise _http_error(404, "Active client account not found")
    overlap_filters = [
        BillingRate.customer_id == payload.customer_id,
        BillingRate.event_type == payload.event_type,
        BillingRate.unit == payload.unit,
        or_(
            BillingRate.effective_to.is_(None),
            BillingRate.effective_to >= payload.effective_from,
        ),
    ]
    if payload.effective_to is not None:
        overlap_filters.append(BillingRate.effective_from <= payload.effective_to)
    existing_rates = (
        db.query(BillingRate)
        .filter(
            *overlap_filters,
        )
        .all()
    )
    if existing_rates:
        raise _http_error(
            409,
            "Rate effective dates overlap; close the prior version before adding this rate",
        )
    version = (
        db.query(func.coalesce(func.max(BillingRate.version), 0))
        .filter(
            BillingRate.customer_id == payload.customer_id,
            BillingRate.event_type == payload.event_type,
            BillingRate.unit == payload.unit,
        )
        .scalar()
        + 1
    )
    rate = BillingRate(
        customer_id=payload.customer_id,
        event_type=payload.event_type,
        unit=payload.unit,
        unit_rate=payload.unit_rate,
        currency=payload.currency,
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
        version=version,
        created_by=user.id,
    )
    db.add(rate)
    db.flush()
    unpriced_events = (
        db.query(BillableEvent)
        .filter(
            BillableEvent.customer_id == payload.customer_id,
            BillableEvent.event_type == payload.event_type,
            BillableEvent.unit == payload.unit,
            BillableEvent.rate_id.is_(None),
            BillableEvent.status == "NEEDS_RATE",
            BillableEvent.occurred_at >= datetime.combine(
                payload.effective_from, datetime.min.time(), timezone.utc
            ),
        )
        .with_for_update()
        .all()
    )
    for event in unpriced_events:
        event_day = event.occurred_at.date()
        if payload.effective_to is not None and event_day > payload.effective_to:
            continue
        event.rate_id = rate.id
        event.unit_rate = rate.unit_rate
        event.currency = rate.currency
        event.status = "PENDING"
    _audit(
        db,
        request,
        user,
        "billing_rate",
        rate.id,
        "CREATE",
        {"version": version, "effective_from": payload.effective_from.isoformat()},
    )
    db.commit()
    return {
        "id": rate.id,
        "customer_id": rate.customer_id,
        "event_type": rate.event_type,
        "unit": rate.unit,
        "unit_rate": rate.unit_rate,
        "currency": rate.currency,
        "effective_from": rate.effective_from,
        "effective_to": rate.effective_to,
        "version": rate.version,
    }


@router.get("/billing/events")
def list_billable_events(
    _: AdminUser,
    customer_id: UUID,
    start_date: date | None = None,
    end_date: date | None = None,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(BillableEvent).filter(BillableEvent.customer_id == customer_id)
    if start_date is not None:
        query = query.filter(
            BillableEvent.occurred_at
            >= datetime.combine(start_date, datetime.min.time(), timezone.utc)
        )
    if end_date is not None:
        query = query.filter(
            BillableEvent.occurred_at
            < datetime.combine(end_date + timedelta(days=1), datetime.min.time(), timezone.utc)
        )
    return [
        _billable_event_data(event)
        for event in query.order_by(BillableEvent.occurred_at.desc()).all()
    ]


@router.post("/billing/events/{event_id}/review")
def review_billable_event(
    event_id: UUID,
    payload: BillableEventReview,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    event = (
        db.query(BillableEvent)
        .filter(BillableEvent.id == event_id)
        .with_for_update()
        .one_or_none()
    )
    if event is None:
        raise _http_error(404, "Billable event not found")
    if event.status != "PENDING":
        raise _http_error(409, "Only priced events awaiting review can be approved or disputed")
    event.status = payload.status
    event.review_reason = payload.reason
    event.reviewed_by = user.id
    event.reviewed_at = datetime.now(timezone.utc)
    _audit(
        db,
        request,
        user,
        "billable_event",
        event.id,
        payload.status,
        {"reason": payload.reason},
    )
    db.commit()
    return _billable_event_data(event)


@router.post("/billing/runs", status_code=status.HTTP_201_CREATED)
def create_billing_run(
    payload: BillingRunCreate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    customer = db.get(CustomerAccount, payload.customer_id)
    if customer is None:
        raise _http_error(404, "Client account not found")
    billing_run = BillingRun(
        customer_id=customer.id,
        period_start=payload.period_start,
        period_end=payload.period_end,
        created_by=user.id,
    )
    db.add(billing_run)
    db.flush()
    _audit(
        db,
        request,
        user,
        "billing_run",
        billing_run.id,
        "CREATE_DRAFT",
    )
    db.commit()
    return _billing_run_data(db, billing_run)


@router.get("/billing/runs/{run_id}")
def get_billing_run(
    run_id: UUID,
    _: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    billing_run = db.get(BillingRun, run_id)
    if billing_run is None:
        raise _http_error(404, "Billing run not found")
    return _billing_run_data(db, billing_run)


@router.post("/billing/runs/{run_id}/finalize")
def finalize_billing_run(
    run_id: UUID,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    billing_run = (
        db.query(BillingRun)
        .filter(BillingRun.id == run_id)
        .with_for_update()
        .one_or_none()
    )
    if billing_run is None:
        raise _http_error(404, "Billing run not found")
    if billing_run.status == "FINALIZED":
        return _billing_run_data(db, billing_run)

    start_at = datetime.combine(
        billing_run.period_start, datetime.min.time(), timezone.utc
    )
    end_at = datetime.combine(
        billing_run.period_end + timedelta(days=1), datetime.min.time(), timezone.utc
    )
    events = (
        db.query(BillableEvent)
        .options(joinedload(BillableEvent.rate))
        .filter(
            BillableEvent.customer_id == billing_run.customer_id,
            BillableEvent.occurred_at >= start_at,
            BillableEvent.occurred_at < end_at,
            BillableEvent.status != "FINALIZED",
        )
        .with_for_update()
        .all()
    )
    if not events:
        raise _http_error(409, "No unfinalized billable events exist in this period")
    unresolved = [
        event
        for event in events
        if event.status != "APPROVED"
        or event.rate is None
        or event.unit_rate is None
        or event.currency is None
    ]
    if unresolved:
        counts = {
            status_name: sum(event.status == status_name for event in unresolved)
            for status_name in ("NEEDS_RATE", "PENDING", "DISPUTED")
        }
        raise _http_error(409, f"Billing run has unresolved events: {counts}")

    for event in events:
        unit_rate = Decimal(str(event.unit_rate))
        amount = unit_rate * event.quantity
        db.add(
            BillingRunLine(
                billing_run_id=billing_run.id,
                billable_event_id=event.id,
                rate_id=event.rate_id,
                rate_version=event.rate.version,
                quantity=event.quantity,
                unit=event.unit,
                unit_rate=unit_rate,
                currency=event.currency,
                amount=amount,
            )
        )
        event.status = "FINALIZED"
    billing_run.status = "FINALIZED"
    billing_run.finalized_at = datetime.now(timezone.utc)
    _audit(db, request, user, "billing_run", billing_run.id, "FINALIZE")
    db.commit()
    return _billing_run_data(db, billing_run)


@router.get("/billing/runs/{run_id}/export")
def export_billing_run(
    run_id: UUID,
    _: AdminUser,
    db: Session = Depends(get_db),
) -> Response:
    billing_run = db.get(BillingRun, run_id)
    if billing_run is None:
        raise _http_error(404, "Billing run not found")
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Charge review"
    sheet.append(
        [
            "Event ID",
            "Event type",
            "Source type",
            "Source ID",
            "Quantity",
            "Unit",
            "Unit rate",
            "Currency",
            "Amount",
            "Status",
            "Rate version",
        ]
    )
    start_at = datetime.combine(
        billing_run.period_start, datetime.min.time(), timezone.utc
    )
    end_at = datetime.combine(
        billing_run.period_end + timedelta(days=1), datetime.min.time(), timezone.utc
    )
    if billing_run.status == "FINALIZED":
        lines = (
            db.query(BillingRunLine)
            .join(BillableEvent)
            .filter(BillingRunLine.billing_run_id == billing_run.id)
            .order_by(BillableEvent.occurred_at, BillableEvent.id)
            .all()
        )
        for line in lines:
            event = line.billable_event
            sheet.append(
                [
                    str(event.id),
                    event.event_type,
                    event.source_type,
                    str(event.source_id),
                    line.quantity,
                    line.unit,
                    float(line.unit_rate),
                    line.currency,
                    float(line.amount),
                    event.status,
                    line.rate_version,
                ]
            )
    else:
        events = (
            db.query(BillableEvent)
            .filter(
                BillableEvent.customer_id == billing_run.customer_id,
                BillableEvent.occurred_at >= start_at,
                BillableEvent.occurred_at < end_at,
            )
            .order_by(BillableEvent.occurred_at, BillableEvent.id)
            .all()
        )
        for event in events:
            sheet.append(
                [
                    str(event.id),
                    event.event_type,
                    event.source_type,
                    str(event.source_id),
                    event.quantity,
                    event.unit,
                    float(event.unit_rate) if event.unit_rate is not None else None,
                    event.currency,
                    float(event.quantity * event.unit_rate)
                    if event.unit_rate is not None
                    else None,
                    event.status,
                    event.rate.version if event.rate else None,
                ]
            )
    output = BytesIO()
    workbook.save(output)
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="billing-run-{billing_run.id}.xlsx"'
        },
    )


@router.get("/country-settings")
def list_country_settings(
    _: AdminUser,
    country_code: str | None = None,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(CountrySetting)
    if country_code is not None:
        query = query.filter(CountrySetting.country_code == country_code.upper())
    return [
        {
            "id": item.id,
            "country_code": item.country_code,
            "country_name": item.country_name,
            "default_currency": item.default_currency,
            "time_zone": item.time_zone,
            "languages": json.loads(item.languages),
            "address_format": item.address_format,
            "document_template": item.document_template,
            "source": item.source,
            "owner": item.owner,
            "effective_from": item.effective_from,
        }
        for item in query.order_by(
            CountrySetting.country_code, CountrySetting.effective_from.desc()
        ).all()
    ]


@router.get("/integrations/keys")
def list_integration_keys(
    _: AdminUser,
    customer_id: UUID | None = None,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = db.query(IntegrationCredential)
    if customer_id is not None:
        query = query.filter(IntegrationCredential.customer_id == customer_id)
    return [
        {
            "id": key.id,
            "customer_id": key.customer_id,
            "name": key.name,
            "key_prefix": key.key_prefix,
            "scopes": json.loads(key.scopes),
            "is_active": key.is_active,
            "expires_at": key.expires_at,
            "last_used_at": key.last_used_at,
            "rate_limit_per_minute": key.rate_limit_per_minute,
            "created_at": key.created_at,
        }
        for key in query.order_by(IntegrationCredential.created_at.desc()).all()
    ]


@router.post("/integrations/keys", status_code=status.HTTP_201_CREATED)
def create_integration_key(
    payload: IntegrationKeyCreate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    customer = db.get(CustomerAccount, payload.customer_id)
    if customer is None or not customer.is_active:
        raise _http_error(404, "Active client account not found")
    secret = f"wms_live_{secrets.token_urlsafe(32)}"
    key = IntegrationCredential(
        customer_id=customer.id,
        name=payload.name,
        key_prefix=secret[:16],
        key_hash=hashlib.sha256(secret.encode("utf-8")).hexdigest(),
        scopes=json.dumps(sorted(set(payload.scopes))),
        rate_limit_per_minute=payload.rate_limit_per_minute,
        expires_at=payload.expires_at,
        created_by=user.id,
    )
    db.add(key)
    db.flush()
    _audit(
        db,
        request,
        user,
        "integration_credential",
        key.id,
        "CREATE",
        {"customer_id": str(customer.id), "scopes": sorted(set(payload.scopes))},
    )
    db.commit()
    return {
        "id": key.id,
        "customer_id": key.customer_id,
        "name": key.name,
        "key_prefix": key.key_prefix,
        "scopes": json.loads(key.scopes),
        "rate_limit_per_minute": key.rate_limit_per_minute,
        "is_active": key.is_active,
        "expires_at": key.expires_at,
        "created_at": key.created_at,
        "secret": secret,
        "warning": "Copy this secret now; it cannot be retrieved again.",
    }


@router.post("/integrations/keys/{key_id}/revoke")
def revoke_integration_key(
    key_id: UUID,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    key = (
        db.query(IntegrationCredential)
        .filter(IntegrationCredential.id == key_id)
        .with_for_update()
        .one_or_none()
    )
    if key is None:
        raise _http_error(404, "Integration key not found")
    if key.is_active:
        key.is_active = False
        _audit(db, request, user, "integration_credential", key.id, "REVOKE")
        db.commit()
    return {"id": key.id, "is_active": key.is_active}


@router.post("/country-settings", status_code=status.HTTP_201_CREATED)
def create_country_setting(
    payload: CountrySettingCreate,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if (
        db.query(CountrySetting.id)
        .filter(
            CountrySetting.country_code == payload.country_code,
            CountrySetting.effective_from == payload.effective_from,
        )
        .first()
    ):
        raise _http_error(409, "Country settings already exist for this effective date")
    item = CountrySetting(
        country_code=payload.country_code,
        country_name=payload.country_name,
        default_currency=payload.default_currency,
        time_zone=payload.time_zone,
        languages=json.dumps(payload.languages),
        address_format=payload.address_format,
        document_template=payload.document_template,
        source=payload.source,
        owner=payload.owner,
        effective_from=payload.effective_from,
        updated_by=user.id,
    )
    db.add(item)
    db.flush()
    _audit(
        db,
        request,
        user,
        "country_setting",
        item.id,
        "CREATE_VERSION",
        {"country_code": item.country_code, "effective_from": item.effective_from.isoformat()},
    )
    db.commit()
    return {
        "id": item.id,
        "country_code": item.country_code,
        "country_name": item.country_name,
        "default_currency": item.default_currency,
        "time_zone": item.time_zone,
        "languages": json.loads(item.languages),
        "address_format": item.address_format,
        "document_template": item.document_template,
        "source": item.source,
        "owner": item.owner,
        "effective_from": item.effective_from,
    }


@router.get("/products/{product_id}/classifications")
def list_product_classifications(
    product_id: UUID,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    product = db.get(Product, product_id)
    if product is None:
        raise _http_error(404, "Product not found")
    require_customer_access(db, user, product.customer_id)
    classifications = (
        db.query(ProductClassification)
        .filter(ProductClassification.product_id == product.id)
        .order_by(
            ProductClassification.jurisdiction,
            ProductClassification.effective_from.desc(),
        )
        .all()
    )
    return [_classification_data(item) for item in classifications]


@router.post(
    "/products/{product_id}/classifications", status_code=status.HTTP_201_CREATED
)
def create_product_classification(
    product_id: UUID,
    payload: ProductClassificationCreate,
    request: Request,
    user: StaffUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    product = db.get(Product, product_id)
    if product is None or not product.is_active:
        raise _http_error(404, "Active product not found")
    require_customer_access(db, user, product.customer_id)
    overlap_filters = [
        ProductClassification.product_id == product.id,
        ProductClassification.jurisdiction == payload.jurisdiction,
        or_(
            ProductClassification.effective_to.is_(None),
            ProductClassification.effective_to >= payload.effective_from,
        ),
    ]
    if payload.effective_to is not None:
        overlap_filters.append(
            ProductClassification.effective_from <= payload.effective_to
        )
    if db.query(ProductClassification.id).filter(*overlap_filters).first():
        raise _http_error(
            409, "Classification effective dates overlap an existing product record"
        )
    classification = ProductClassification(
        product_id=product.id,
        jurisdiction=payload.jurisdiction,
        code_system_version=payload.code_system_version,
        code=payload.code,
        description=payload.description,
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
        source=payload.source,
        status="UNVERIFIED",
        created_by=user.id,
    )
    db.add(classification)
    db.flush()
    _audit(
        db,
        request,
        user,
        "product_classification",
        classification.id,
        "CREATE_UNVERIFIED",
        {"jurisdiction": classification.jurisdiction, "code": classification.code},
    )
    db.commit()
    return _classification_data(classification)


@router.post("/product-classifications/{classification_id}/review")
def review_product_classification(
    classification_id: UUID,
    payload: ProductClassificationReview,
    request: Request,
    user: AdminUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    classification = (
        db.query(ProductClassification)
        .filter(ProductClassification.id == classification_id)
        .with_for_update()
        .one_or_none()
    )
    if classification is None:
        raise _http_error(404, "Product classification not found")
    if classification.status == "SUPERSEDED":
        raise _http_error(409, "Superseded classifications are immutable")
    classification.status = payload.status
    classification.review_note = payload.review_note
    classification.reviewed_by = user.id
    classification.reviewed_at = datetime.now(timezone.utc)
    _audit(
        db,
        request,
        user,
        "product_classification",
        classification.id,
        payload.status,
        {"review_note": payload.review_note},
    )
    db.commit()
    return _classification_data(classification)


@router.get("/outbound/{order_id}/broker-pack")
def export_broker_pack(
    order_id: UUID,
    request: Request,
    user: StaffUser,
    jurisdiction: str = "KW",
    db: Session = Depends(get_db),
) -> Response:
    if not re.fullmatch(r"[A-Z]{2}", jurisdiction):
        raise _http_error(422, "jurisdiction must be a two-letter uppercase country code")
    order = (
        db.query(OutboundOrder)
        .options(
            joinedload(OutboundOrder.customer),
            joinedload(OutboundOrder.warehouse),
            joinedload(OutboundOrder.lines).joinedload(OutboundLine.product),
        )
        .filter(OutboundOrder.id == order_id)
        .one_or_none()
    )
    if order is None:
        raise _http_error(404, "Outbound order not found")
    require_customer_facility(db, user, order.customer_id, order.warehouse_id)
    if order.status not in {"SHIPPED", "DELIVERED"}:
        raise _http_error(409, "Broker packs are available after dispatch")

    today = datetime.now(timezone.utc).date()
    classification_by_product: dict[UUID, ProductClassification] = {}
    for line in order.lines:
        classification = (
            db.query(ProductClassification)
            .filter(
                ProductClassification.product_id == line.product_id,
                ProductClassification.jurisdiction == jurisdiction,
                ProductClassification.effective_from <= today,
                or_(
                    ProductClassification.effective_to.is_(None),
                    ProductClassification.effective_to >= today,
                ),
                ProductClassification.status != "SUPERSEDED",
            )
            .order_by(
                ProductClassification.status == "UNVERIFIED",
                ProductClassification.effective_from.desc(),
            )
            .first()
        )
        if classification is not None:
            classification_by_product[line.product_id] = classification

    workbook = Workbook()
    manifest = workbook.active
    manifest.title = "Shipment"
    manifest.append(["Field", "Value"])
    manifest_rows = [
        ("Order number", order.order_number),
        ("Client reference", order.client_reference or ""),
        ("Client", order.customer.name),
        ("Warehouse", order.warehouse.name),
        ("Status", order.status),
        ("Carrier", order.carrier or ""),
        ("Service", order.carrier_service or ""),
        ("Tracking reference", order.tracking_reference or ""),
        ("Ship-to name", order.ship_to_name or ""),
        ("Ship-to address", order.ship_to_address or ""),
        ("Ship-to country", order.ship_to_country or ""),
        ("Requested classification jurisdiction", jurisdiction),
        ("Prepared at (UTC)", datetime.now(timezone.utc).isoformat()),
        ("Prepared by", user.email),
    ]
    for row in manifest_rows:
        manifest.append(list(row))

    goods = workbook.create_sheet("Goods")
    goods.append(
        ["SKU", "Product", "Quantity", "Country of origin", "Classification code", "Code system version", "Review status", "Source"]
    )
    gaps = workbook.create_sheet("Data gaps")
    gaps.append(["SKU", "Missing or review-required information"])
    for line in order.lines:
        product = line.product
        classification = classification_by_product.get(product.id)
        missing: list[str] = []
        if not order.ship_to_name:
            missing.append("ship-to name")
        if not order.ship_to_address:
            missing.append("ship-to address")
        if not order.ship_to_country:
            missing.append("ship-to country")
        if not product.country_of_origin:
            missing.append("country of origin")
        if classification is None:
            missing.append(f"classification for {jurisdiction}")
        elif classification.status == "UNVERIFIED":
            missing.append(f"classification {classification.code} requires review")
        goods.append(
            [
                product.sku,
                product.name,
                line.quantity,
                product.country_of_origin or "",
                classification.code if classification else "",
                classification.code_system_version if classification else "",
                classification.status if classification else "MISSING",
                classification.source if classification else "",
            ]
        )
        if missing:
            gaps.append([product.sku, "; ".join(missing)])
    if gaps.max_row == 1:
        gaps.append(["", "No configured data gaps found; broker must independently validate declarations."])
    _audit(
        db,
        request,
        user,
        "outbound_order",
        order.id,
        "BROKER_PACK_EXPORT",
        {"jurisdiction": jurisdiction},
    )
    db.commit()
    output = BytesIO()
    workbook.save(output)
    return Response(
        content=output.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="broker-pack-{order.order_number}.xlsx"'
        },
    )


@router.get("/dashboard/kpi")
def dashboard(user: StaffUser, db: Session = Depends(get_db)) -> dict[str, Any]:
    customer_ids = accessible_customer_ids(db, user)
    warehouse_ids = accessible_warehouse_ids(db, user)
    inventory_query = db.query(InventoryItem).join(InventoryItem.product)
    inbound_query = db.query(InboundOrder)
    outbound_query = db.query(OutboundOrder)
    if customer_ids is not None:
        inventory_query = inventory_query.filter(Product.customer_id.in_(customer_ids))
        inbound_query = inbound_query.filter(InboundOrder.customer_id.in_(customer_ids))
        outbound_query = outbound_query.filter(OutboundOrder.customer_id.in_(customer_ids))
    if warehouse_ids is not None:
        inventory_query = inventory_query.filter(
            InventoryItem.warehouse_id.in_(warehouse_ids)
        )
        inbound_query = inbound_query.filter(InboundOrder.warehouse_id.in_(warehouse_ids))
        outbound_query = outbound_query.filter(OutboundOrder.warehouse_id.in_(warehouse_ids))
        inventory_query = inventory_query.join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == Product.customer_id,
                CustomerFacility.warehouse_id == InventoryItem.warehouse_id,
            ),
        )
        inbound_query = inbound_query.join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == InboundOrder.customer_id,
                CustomerFacility.warehouse_id == InboundOrder.warehouse_id,
            ),
        )
        outbound_query = outbound_query.join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == OutboundOrder.customer_id,
                CustomerFacility.warehouse_id == OutboundOrder.warehouse_id,
            ),
        )
    total_units = inventory_query.with_entities(
        func.coalesce(func.sum(InventoryItem.quantity_each), 0)
    ).scalar()
    available_units = inventory_query.with_entities(
        func.coalesce(
            func.sum(InventoryItem.quantity_each - InventoryItem.allocated_quantity), 0
        )
    ).scalar()
    warehouse_query = db.query(func.count(Warehouse.id)).filter(
        Warehouse.is_active.is_(True)
    )
    customer_query = db.query(func.count(CustomerAccount.id)).filter(
        CustomerAccount.is_active.is_(True)
    )
    product_query = db.query(func.count(Product.id)).filter(Product.is_active.is_(True))
    if warehouse_ids is not None:
        warehouse_query = warehouse_query.filter(Warehouse.id.in_(warehouse_ids))
    if customer_ids is not None:
        customer_query = customer_query.filter(CustomerAccount.id.in_(customer_ids))
        product_query = product_query.filter(Product.customer_id.in_(customer_ids))
    return {
        "warehouses": warehouse_query.scalar(),
        "customers": customer_query.scalar(),
        "products": product_query.scalar(),
        "total_units": int(total_units),
        "available_units": int(available_units),
        "allocated_units": int(total_units - available_units),
        "inbound_open": inbound_query.filter(InboundOrder.status.in_(("PENDING", "PARTIAL")))
        .with_entities(func.count(InboundOrder.id))
        .scalar(),
        "outbound_open": outbound_query.filter(
            OutboundOrder.status.in_(("PENDING", "PICKING", "READY"))
        )
        .with_entities(func.count(OutboundOrder.id))
        .scalar(),
        "current_user": _user_data(user),
    }


@router.get("/reports/inventory")
def inventory_report(user: StaffUser, db: Session = Depends(get_db)) -> dict[str, Any]:
    query = db.query(
        Product.customer_id,
        CustomerAccount.name,
        func.count(func.distinct(Product.id)),
        func.coalesce(func.sum(InventoryItem.quantity_each), 0),
        func.coalesce(
            func.sum(InventoryItem.quantity_each - InventoryItem.allocated_quantity),
            0,
        ),
    ).join(Product, Product.customer_id == CustomerAccount.id)
    customer_ids = accessible_customer_ids(db, user)
    warehouse_ids = accessible_warehouse_ids(db, user)
    if warehouse_ids is None:
        query = query.outerjoin(InventoryItem, InventoryItem.product_id == Product.id)
    else:
        query = (
            query.join(
                CustomerFacility,
                CustomerFacility.customer_id == Product.customer_id,
            )
            .outerjoin(
                InventoryItem,
                and_(
                    InventoryItem.product_id == Product.id,
                    InventoryItem.warehouse_id == CustomerFacility.warehouse_id,
                ),
            )
            .filter(CustomerFacility.warehouse_id.in_(warehouse_ids))
        )
    if customer_ids is not None:
        query = query.filter(Product.customer_id.in_(customer_ids))
    rows = (
        query.group_by(Product.customer_id, CustomerAccount.name)
        .order_by(CustomerAccount.name)
        .all()
    )
    return {
        "customers": [
            {
                "customer_id": row[0],
                "customer_name": row[1],
                "product_count": row[2],
                "on_hand": int(row[3]),
                "available": int(row[4]),
            }
            for row in rows
        ]
    }


@router.get("/audit")
def audit_history(
    _: AdminUser,
    limit: int = 100,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    if limit < 1 or limit > 500:
        raise _http_error(422, "limit must be between 1 and 500")
    entries = (
        db.query(AuditLog)
        .options(joinedload(AuditLog.performed_by_user))
        .order_by(AuditLog.performed_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": entry.id,
            "entity_type": entry.entity_type,
            "entity_id": entry.entity_id,
            "action": entry.action,
            "changes": entry.changes,
            "performed_by": entry.performed_by_user.email
            if entry.performed_by_user
            else None,
            "performed_at": entry.performed_at,
            "ip_address": entry.ip_address,
        }
        for entry in entries
    ]


@router.get("/portal/stock")
def customer_stock(
    user: CustomerUser,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    query = (
        db.query(InventoryItem)
        .join(InventoryItem.product)
        .join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == Product.customer_id,
                CustomerFacility.warehouse_id == InventoryItem.warehouse_id,
            ),
        )
        .options(
            joinedload(InventoryItem.warehouse),
            joinedload(InventoryItem.location),
            joinedload(InventoryItem.product).joinedload(Product.customer),
        )
        .filter(Product.customer_id == user.customer_id)
        .order_by(Product.sku, InventoryItem.warehouse_id, InventoryItem.location_id)
    )
    return [_inventory_data(item) for item in query.all()]


@router.get("/portal/orders")
def customer_orders(
    user: CustomerUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    inbound = (
        db.query(InboundOrder)
        .join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == InboundOrder.customer_id,
                CustomerFacility.warehouse_id == InboundOrder.warehouse_id,
            ),
        )
        .options(
            joinedload(InboundOrder.warehouse),
            joinedload(InboundOrder.customer),
            joinedload(InboundOrder.lines).joinedload(InboundLine.product),
            joinedload(InboundOrder.lines).joinedload(InboundLine.location),
        )
        .filter(InboundOrder.customer_id == user.customer_id)
        .order_by(InboundOrder.created_at.desc())
        .limit(100)
        .all()
    )
    outbound = (
        db.query(OutboundOrder)
        .join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == OutboundOrder.customer_id,
                CustomerFacility.warehouse_id == OutboundOrder.warehouse_id,
            ),
        )
        .options(
            joinedload(OutboundOrder.warehouse),
            joinedload(OutboundOrder.customer),
            joinedload(OutboundOrder.lines).joinedload(OutboundLine.product),
            joinedload(OutboundOrder.lines)
            .joinedload(OutboundLine.allocations)
            .joinedload(OutboundAllocation.inventory_item)
            .joinedload(InventoryItem.location),
        )
        .filter(OutboundOrder.customer_id == user.customer_id)
        .order_by(OutboundOrder.created_at.desc())
        .limit(100)
        .all()
    )
    returns = (
        db.query(ReturnOrder)
        .join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == ReturnOrder.customer_id,
                CustomerFacility.warehouse_id == ReturnOrder.warehouse_id,
            ),
        )
        .options(
            joinedload(ReturnOrder.customer),
            joinedload(ReturnOrder.warehouse),
            joinedload(ReturnOrder.lines).joinedload(ReturnLine.product),
        )
        .filter(ReturnOrder.customer_id == user.customer_id)
        .order_by(ReturnOrder.created_at.desc())
        .limit(100)
        .all()
    )
    return {
        "inbound": [_inbound_data(order) for order in inbound],
        "outbound": [_outbound_data(order) for order in outbound],
        "returns": [_return_data(return_order) for return_order in returns],
    }


@router.get("/portal/catalog")
def customer_catalog(
    user: CustomerUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    warehouses = (
        db.query(Warehouse)
        .join(
            CustomerFacility,
            CustomerFacility.warehouse_id == Warehouse.id,
        )
        .filter(
            CustomerFacility.customer_id == user.customer_id,
            Warehouse.is_active.is_(True),
        )
        .order_by(Warehouse.name)
        .all()
    )
    products = (
        db.query(Product)
        .filter(
            Product.customer_id == user.customer_id,
            Product.is_active.is_(True),
        )
        .order_by(Product.sku)
        .all()
    )
    return {
        "warehouses": [_warehouse_data(item) for item in warehouses],
        "products": [_product_data(item) for item in products],
    }


@router.post("/integrations/v1/asns", status_code=status.HTTP_201_CREATED)
def integration_create_asn(
    payload: ASNCreate,
    request: Request,
    credential: IntegrationCredential = Depends(integration_credential),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_integration_scope(credential, "asns:write")
    if payload.customer_id != credential.customer_id:
        raise _http_error(404, "Client not found")
    customer = db.get(CustomerAccount, credential.customer_id)
    if customer is None or not customer.is_active:
        raise _http_error(404, "Active client account not found")
    warehouse = (
        db.query(Warehouse)
        .join(CustomerFacility, CustomerFacility.warehouse_id == Warehouse.id)
        .filter(
            CustomerFacility.customer_id == customer.id,
            Warehouse.id == payload.warehouse_id,
            Warehouse.is_active.is_(True),
        )
        .one_or_none()
    )
    if warehouse is None:
        raise _http_error(422, "Warehouse is not assigned to this client account")
    actor = db.get(User, credential.created_by) if credential.created_by else None
    if actor is None:
        raise _http_error(401, "Integration key owner is no longer available")
    request.state.integration_key_id = credential.id
    return create_inbound(
        InboundCreate(**payload.model_dump()),
        request,
        actor,
        db,
    )


@router.post("/integrations/v1/orders", status_code=status.HTTP_201_CREATED)
def integration_create_outbound(
    payload: OutboundCreate,
    request: Request,
    credential: IntegrationCredential = Depends(integration_credential),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_integration_scope(credential, "orders:write")
    if payload.customer_id != credential.customer_id:
        raise _http_error(404, "Client not found")
    customer = db.get(CustomerAccount, credential.customer_id)
    if customer is None or not customer.is_active:
        raise _http_error(404, "Active client account not found")
    warehouse = (
        db.query(Warehouse)
        .join(CustomerFacility, CustomerFacility.warehouse_id == Warehouse.id)
        .filter(
            CustomerFacility.customer_id == customer.id,
            Warehouse.id == payload.warehouse_id,
            Warehouse.is_active.is_(True),
        )
        .one_or_none()
    )
    if warehouse is None:
        raise _http_error(422, "Warehouse is not assigned to this client account")
    retry = _outbound_reference_retry(db, customer.id, payload)
    if retry is not None:
        return retry
    product_ids = {line.product_id for line in payload.lines}
    products = {
        product.id: product
        for product in db.query(Product)
        .filter(Product.id.in_(product_ids), Product.customer_id == customer.id)
        .all()
    }
    if len(products) != len(product_ids) or any(
        not product.is_active for product in products.values()
    ):
        raise _http_error(422, "Order lines must reference active products for this client")
    actor = db.get(User, credential.created_by) if credential.created_by else None
    if actor is None:
        raise _http_error(401, "Integration key owner is no longer available")
    request.state.integration_key_id = credential.id
    order = OutboundOrder(
        warehouse_id=warehouse.id,
        customer_id=customer.id,
        created_by=actor.id,
        order_number=f"OUT-{datetime.now(timezone.utc):%y%m%d}-{secrets.token_hex(3).upper()}",
        client_reference=payload.customer_reference,
        cod_amount=payload.cod_amount,
        cod_currency=payload.cod_currency,
        cod_status="UNCOLLECTED" if payload.cod_amount is not None else "NOT_APPLICABLE",
        customer_name=customer.name,
        ship_to_name=payload.ship_to_name,
        ship_to_address=payload.ship_to_address,
        ship_to_country=payload.ship_to_country,
        storer=customer.name,
        status="PENDING",
        priority=payload.priority,
        picking_strategy=payload.picking_strategy,
        total_quantity=sum(line.quantity for line in payload.lines),
        notes=payload.notes,
    )
    db.add(order)
    db.flush()
    for line in payload.lines:
        db.add(
            OutboundLine(
                order_id=order.id,
                product_id=line.product_id,
                quantity=line.quantity,
                pick_status="NOT_PICKED",
            )
        )
    _audit(db, request, actor, "outbound_order", order.id, "INTEGRATION_CREATE")
    db.commit()
    return _outbound_data(_load_outbound(db, order.id))


@router.get("/integrations/v1/stock")
def integration_read_stock(
    credential: IntegrationCredential = Depends(integration_credential),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    require_integration_scope(credential, "stock:read")
    stock = (
        db.query(InventoryItem)
        .join(InventoryItem.product)
        .join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == Product.customer_id,
                CustomerFacility.warehouse_id == InventoryItem.warehouse_id,
            ),
        )
        .options(
            joinedload(InventoryItem.warehouse),
            joinedload(InventoryItem.location),
            joinedload(InventoryItem.product).joinedload(Product.customer),
        )
        .filter(Product.customer_id == credential.customer_id)
        .order_by(Product.sku, InventoryItem.warehouse_id, InventoryItem.location_id)
        .all()
    )
    return [_inventory_data(item) for item in stock]


@router.get("/integrations/v1/shipments/{client_reference}")
def integration_read_shipment(
    client_reference: str,
    credential: IntegrationCredential = Depends(integration_credential),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    require_integration_scope(credential, "shipments:read")
    order = (
        db.query(OutboundOrder)
        .join(
            CustomerFacility,
            and_(
                CustomerFacility.customer_id == OutboundOrder.customer_id,
                CustomerFacility.warehouse_id == OutboundOrder.warehouse_id,
            ),
        )
        .options(
            joinedload(OutboundOrder.warehouse),
            joinedload(OutboundOrder.customer),
            joinedload(OutboundOrder.lines).joinedload(OutboundLine.product),
            joinedload(OutboundOrder.lines)
            .joinedload(OutboundLine.allocations)
            .joinedload(OutboundAllocation.inventory_item)
            .joinedload(InventoryItem.location),
        )
        .filter(
            OutboundOrder.customer_id == credential.customer_id,
            OutboundOrder.client_reference == client_reference,
        )
        .one_or_none()
    )
    if order is None:
        raise _http_error(404, "Shipment not found")
    return _outbound_data(order)


@router.post("/portal/outbound", status_code=status.HTTP_201_CREATED)
def customer_create_outbound(
    payload: OutboundCreate,
    request: Request,
    user: CustomerUser,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if user.customer_id is None or payload.customer_id != user.customer_id:
        raise _http_error(403, "You can only submit orders for your own client account")
    warehouse = (
        db.query(Warehouse)
        .join(
            CustomerFacility,
            CustomerFacility.warehouse_id == Warehouse.id,
        )
        .filter(
            CustomerFacility.customer_id == user.customer_id,
            Warehouse.id == payload.warehouse_id,
            Warehouse.is_active.is_(True),
        )
        .one_or_none()
    )
    if warehouse is None:
        raise _http_error(422, "Warehouse is not assigned to your client account")
    retry = _outbound_reference_retry(db, user.customer_id, payload)
    if retry is not None:
        return retry
    product_ids = {line.product_id for line in payload.lines}
    products = {
        product.id: product
        for product in db.query(Product)
        .filter(Product.id.in_(product_ids), Product.customer_id == user.customer_id)
        .all()
    }
    if len(products) != len(product_ids) or any(
        not product.is_active for product in products.values()
    ):
        raise _http_error(422, "Order lines must reference your active products")

    order = OutboundOrder(
        warehouse_id=warehouse.id,
        customer_id=user.customer_id,
        created_by=user.id,
        order_number=f"OUT-{datetime.now(timezone.utc):%y%m%d}-{secrets.token_hex(3).upper()}",
        client_reference=payload.customer_reference,
        cod_amount=payload.cod_amount,
        cod_currency=payload.cod_currency,
        cod_status="UNCOLLECTED" if payload.cod_amount is not None else "NOT_APPLICABLE",
        customer_name=user.customer.name if user.customer else None,
        ship_to_name=payload.ship_to_name,
        ship_to_address=payload.ship_to_address,
        ship_to_country=payload.ship_to_country,
        storer=user.customer.name if user.customer else None,
        status="PENDING",
        priority=payload.priority,
        picking_strategy=payload.picking_strategy,
        total_quantity=sum(line.quantity for line in payload.lines),
        notes=payload.notes,
    )
    db.add(order)
    db.flush()
    for line in payload.lines:
        db.add(
            OutboundLine(
                order_id=order.id,
                product_id=line.product_id,
                quantity=line.quantity,
                pick_status="NOT_PICKED",
            )
        )
    _audit(db, request, user, "outbound_order", order.id, "CLIENT_CREATE")
    db.commit()
    return _outbound_data(_load_outbound(db, order.id))
