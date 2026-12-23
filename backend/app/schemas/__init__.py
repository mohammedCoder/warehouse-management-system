"""WMS Pydantic schemas - request/response models for API."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field, validator, root_validator


# ────────────────────────────────────────────────────────────
# Enums
# ────────────────────────────────────────────────────────────

class WarehouseRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"


class InventoryStatus(str, Enum):
    AVAILABLE = "available"
    RESERVED = "reserved"
    ALLOCATED = "allocated"
    QUARANTINE = "quarantine"
    DAMAGED = "damaged"


class OrderStatus(str, Enum):
    PENDING = "pending"
    PICKING = "picking"
    PARTIAL = "partial"
    READY = "ready"
    SHIPPED = "shipped"
    CANCELLED = "cancelled"


class OrderPriority(str, Enum):
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class OrderPickingStrategy(str, Enum):
    FEFO = "fefo"
    FIFO = "fifo"
    MANUAL = "manual"


class AdjustmentReason(str, Enum):
    RECEIVE = "receive"
    DAMAGE = "damage"
    THEFT = "theft"
    EXPIRY = "expiry"
    TRANSFER = "transfer"
    CORRECTION = "correction"
    RETURN = "return"
    OTHER = "other"


class AuditAction(str, Enum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"
    LOGIN = "login"
    APPROVE = "approve"


# ────────────────────────────────────────────────────────────
# Warehouse Schemas
# ────────────────────────────────────────────────────────────

class WarehouseCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    slug: str = Field(..., min_length=1, max_length=120)
    address: Optional[str] = Field(None, max_length=500)
    time_zone: str = "UTC"
    operating_hours: Optional[str] = Field(None, max_length=100)

    @validator("slug")
    def slug_must_be_valid(cls, v):
        import re
        if not re.match(r"^[a-z0-9_-]+$", v):
            raise ValueError("slug must contain only lowercase letters, numbers, hyphens, underscores")
        return v


class WarehouseUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    slug: Optional[str] = Field(None, min_length=1, max_length=120)
    address: Optional[str] = Field(None, max_length=500)
    operating_hours: Optional[str] = Field(None, max_length=100)
    is_active: Optional[bool] = None


class WarehouseInDB(BaseModel):
    id: str
    name: str
    slug: str
    address: Optional[str]
    time_zone: str
    operating_hours: Optional[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class WarehouseMemberCreate(BaseModel):
    user_id: str
    role: WarehouseRole = WarehouseRole.MEMBER


class WarehouseMemberInDB(BaseModel):
    id: str
    warehouse_id: str
    user_id: str
    role: WarehouseRole
    assigned_at: datetime
    assigned_by: Optional[str] = None

    class Config:
        from_attributes = True


# ────────────────────────────────────────────────────────────
# User Schemas
# ────────────────────────────────────────────────────────────

class UserCreate(BaseModel):
    email: str = Field(..., max_length=254)
    full_name: Optional[str] = Field(None, max_length=200)
    password: str = Field(..., min_length=8)


class UserInDB(BaseModel):
    id: str
    email: str
    full_name: Optional[str]
    is_active: bool
    is_superuser: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class UserUpdate(BaseModel):
    email: Optional[str] = Field(None, max_length=254)
    full_name: Optional[str] = Field(None, max_length=200)
    is_active: Optional[bool] = None


# ────────────────────────────────────────────────────────────
# Product Schemas
# ────────────────────────────────────────────────────────────

class ProductCreate(BaseModel):
    sku: str = Field(..., min_length=3, max_length=50)
    name: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = Field(None)
    upc: Optional[str] = Field(None, max_length=30)
    ean13: Optional[str] = Field(None, max_length=30)
    tracks_lot: bool = False
    tracks_expiry: bool = False
    tracks_serial: bool = False
    storage_class: Optional[str] = Field(None, max_length=50)
    length: Optional[Decimal] = Field(None, ge=0)
    width: Optional[Decimal] = Field(None, ge=0)
    height: Optional[Decimal] = Field(None, ge=0)
    cbm: Optional[Decimal] = Field(None, ge=0)
    weight: Optional[Decimal] = Field(None, ge=0)
    is_active: bool = True


class ProductUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=200)
    description: Optional[str] = Field(None)
    upc: Optional[str] = Field(None, max_length=30)
    ean13: Optional[str] = Field(None, max_length=30)
    tracks_lot: Optional[bool] = None
    tracks_expiry: Optional[bool] = None
    tracks_serial: Optional[bool] = None
    storage_class: Optional[str] = Field(None, max_length=50)
    length: Optional[Decimal] = Field(None, ge=0)
    width: Optional[Decimal] = Field(None, ge=0)
    height: Optional[Decimal] = Field(None, ge=0)
    cbm: Optional[Decimal] = Field(None, ge=0)
    weight: Optional[Decimal] = Field(None, ge=0)
    is_active: Optional[bool] = None


class ProductInDB(BaseModel):
    id: str
    sku: str
    name: str
    description: Optional[str]
    upc: Optional[str]
    ean13: Optional[str]
    tracks_lot: bool
    tracks_expiry: bool
    tracks_serial: bool
    storage_class: Optional[str]
    length: Optional[Decimal]
    width: Optional[Decimal]
    height: Optional[Decimal]
    cbm: Optional[Decimal]
    weight: Optional[Decimal]
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


# ────────────────────────────────────────────────────────────
# Location Schemas
# ────────────────────────────────────────────────────────────

class LocationCreate(BaseModel):
    warehouse_id: str
    name: str = Field(..., min_length=1, max_length=100)
    type: str = Field(..., max_length=50)  # SHELF, RACK, BIN, etc.
    capacity: int = Field(default=1, ge=1)
    status: str = Field(default="ACTIVE", max_length=50)
    description: Optional[str] = Field(None, max_length=500)


class LocationUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    type: Optional[str] = Field(None, max_length=50)
    capacity: Optional[int] = Field(None, ge=1)
    status: Optional[str] = Field(None, max_length=50)
    description: Optional[str] = Field(None, max_length=500)


class LocationInDB(BaseModel):
    id: str
    warehouse_id: str
    name: str
    type: str
    capacity: int
    status: str
    description: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


# ────────────────────────────────────────────────────────────
# Inventory Schemas
# ────────────────────────────────────────────────────────────

class InventoryQuery(BaseModel):
    storer: Optional[str] = Field(None, max_length=200)
    product_sku: Optional[str] = Field(None, max_length=50)
    location_name: Optional[str] = Field(None, max_length=100)
    pallet_id: Optional[str] = Field(None, max_length=100)
    lot_number: Optional[str] = Field(None, max_length=100)
    status: Optional[InventoryStatus] = Field(None)


class InventoryItemCreate(BaseModel):
    warehouse_id: str
    product_id: str
    location_id: str
    quantity_each: int = Field(default=0, ge=0)
    quantity_case: int = Field(default=0, ge=0)
    quantity_pallet: int = Field(default=0, ge=0)
    lot_number: Optional[str] = Field(None, max_length=100)
    batch_number: Optional[str] = Field(None, max_length=100)
    expiry_date: Optional[str] = Field(None, max_length=50)
    status: InventoryStatus = InventoryStatus.AVAILABLE


class InventoryItemInDB(BaseModel):
    id: str
    warehouse_id: str
    product_id: Optional[str]
    location_id: Optional[str]
    quantity_each: int
    quantity_case: int
    quantity_pallet: int
    lot_number: Optional[str]
    batch_number: Optional[str]
    serial_number: Optional[str]
    expiry_date: Optional[str]
    status: InventoryStatus
    last_counted: Optional[datetime]
    last_updated: datetime
    version: int

    class Config:
        from_attributes = True


class InventoryAdjustmentCreate(BaseModel):
    warehouse_id: str
    reason: AdjustmentReason
    quantity_change: int  # positive = add, negative = remove
    reference_type: Optional[str] = Field(None, max_length=50)
    reference_id: Optional[str] = Field(None, max_length=38)


class InventoryAdjustmentInDB(BaseModel):
    id: str
    warehouse_id: str
    reason: AdjustmentReason
    quantity_change: int
    reference_type: Optional[str]
    reference_id: Optional[str]
    created_by: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


# ────────────────────────────────────────────────────────────
# Inbound Order Schemas
# ────────────────────────────────────────────────────────────

class InboundOrderCreate(BaseModel):
    warehouse_id: str
    po_reference: Optional[str] = Field(None, max_length=100)
    asn_reference: Optional[str] = Field(None, max_length=100)
    storer: Optional[str] = Field(None, max_length=200)


class InboundOrderInDB(BaseModel):
    id: str
    warehouse_id: str
    po_reference: Optional[str]
    asn_reference: Optional[str]
    storer: Optional[str]
    status: OrderStatus
    expected_date: Optional[str]  # ISO format
    received_date: Optional[str]  # ISO format
    notes: Optional[str]
    created_at: datetime
    lines: List["InboundLineInDB"] = []

    class Config:
        from_attributes = True


class InboundLineCreate(BaseModel):
    product_id: str
    quantity_ordered: int = Field(ge=1)
    lot_number: Optional[str] = Field(None, max_length=100)
    batch_number: Optional[str] = Field(None, max_length=100)
    expiry_date: Optional[str] = Field(None, max_length=50)


class InboundLineInDB(BaseModel):
    id: str
    order_id: str
    product_id: str
    quantity_ordered: int
    quantity_received: int = 0
    lot_number: Optional[str]
    batch_number: Optional[str]
    expiry_date: Optional[str]
    status: OrderStatus = OrderStatus.PENDING
    notes: Optional[str]

    class Config:
        from_attributes = True


# ────────────────────────────────────────────────────────────
# Outbound Order Schemas
# ────────────────────────────────────────────────────────────

class OutboundOrderCreate(BaseModel):
    warehouse_id: str
    customer_name: Optional[str] = Field(None, max_length=200)
    storer: Optional[str] = Field(None, max_length=200)
    priority: OrderPriority = OrderPriority.NORMAL
    picking_strategy: Optional[OrderPickingStrategy] = None


class OutboundOrderUpdate(BaseModel):
    status: Optional[OrderStatus] = Field(None)
    priority: Optional[OrderPriority] = Field(None)
    picking_strategy: Optional[OrderPickingStrategy] = Field(None)


class OutboundOrderInDB(BaseModel):
    id: str
    warehouse_id: str
    order_number: str
    customer_name: Optional[str]
    storer: Optional[str]
    status: OrderStatus
    priority: OrderPriority
    picking_strategy: Optional[OrderPickingStrategy]
    total_quantity: int
    total_weight: Optional[Decimal]
    total_cbm: Optional[Decimal]
    shipped_date: Optional[str]
    delivered_date: Optional[str]
    notes: Optional[str]
    lines: List["OutboundLineInDB"] = []

    class Config:
        from_attributes = True


class OutboundLineCreate(BaseModel):
    product_id: str
    quantity: int = Field(ge=1)
    location_id: Optional[str] = Field(None, max_length=38)


class OutboundLineInDB(BaseModel):
    id: str
    order_id: str
    product_id: str
    quantity: int
    location_id: Optional[str]
    pick_status: str = "NOT_PICKED"
    pick_sequence: Optional[int] = None
    notes: Optional[str]

    class Config:
        from_attributes = True


# ────────────────────────────────────────────────────────────
# Report/Dashboard Schemas
# ────────────────────────────────────────────────────────────

class KPIDashboard(BaseModel):
    order_accuracy: Decimal = Field(default="0")
    fill_rate: Decimal = Field(default="0")
    on_time_dispatch: Decimal = Field(default="0")
    warehouse_utilization: Decimal = Field(default="0")
    productivity_picks_per_hour: Decimal = Field(default="0")


class WarehouseKPI(BaseModel):
    warehouse_id: str
    warehouse_name: str
    on_time_dispatch: Decimal
    inventory_accuracy: Decimal
    fill_rate: Decimal
    active_orders: int


class InventoryAccuracyReport(BaseModel):
    total_units: int
    available_units: int
    reserved_units: int
    in_transit_units: int
    near_expiry_count: int
    near_expiry_products: List[str]


# ────────────────────────────────────────────────────────────
# API Response Envelopes
# ────────────────────────────────────────────────────────────

class APIResponse(BaseModel):
    success: bool = True
    message: Optional[str] = None
    data: Any = None
    errors: Optional[List[str]] = None


class PaginationParams(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=50, ge=1, le=1000)


class PaginatedResponse(BaseModel):
    items: List[Any]
    total: int
    page: int
    page_size: int
    total_pages: int

