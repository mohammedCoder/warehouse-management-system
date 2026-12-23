"""WMS SQLAlchemy models - one module per aggregate."""

from datetime import date, datetime
from typing import Optional
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime as SADateTime,
    Index,
    String,
    Text,
    Integer,
    Numeric,
    ForeignKey,
    UniqueConstraint,
    DateTime,
    Date,
)
from sqlalchemy.orm import (
    Mapped,
    mapped_column,
    relationship,
)
from sqlalchemy.sql import functions

from app.db.base import Base


def uuid4() -> uuid.UUID:
    """UUID generator for column defaults."""
    return uuid.uuid4()


class CountrySetting(Base):
    __tablename__ = "country_settings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False)
    country_name: Mapped[str] = mapped_column(String(100), nullable=False)
    default_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    time_zone: Mapped[str] = mapped_column(String(50), nullable=False)
    languages: Mapped[str] = mapped_column(Text, nullable=False, default='["en"]')
    address_format: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    document_template: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    source: Mapped[str] = mapped_column(String(300), nullable=False)
    owner: Mapped[str] = mapped_column(String(100), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    updated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    __table_args__ = (
        UniqueConstraint(
            "country_code", "effective_from", name="uq_country_setting_effective"
        ),
    )


class IntegrationCredential(Base):
    __tablename__ = "integration_credentials"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    scopes: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    rate_limit_per_minute: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    rate_window_start: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    rate_window_requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    customer: Mapped["CustomerAccount"] = relationship()

    __table_args__ = (
        CheckConstraint(
            "rate_limit_per_minute > 0", name="ck_integration_rate_limit_positive"
        ),
        CheckConstraint(
            "rate_window_requests >= 0", name="ck_integration_rate_window_nonnegative"
        ),
    )


class InboundReceiptEvent(Base):
    __tablename__ = "inbound_receipt_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    inbound_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("inbound_orders.id", ondelete="CASCADE"), nullable=False
    )
    request_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    __table_args__ = (
        UniqueConstraint(
            "inbound_order_id", "request_id", name="uq_inbound_receipt_request"
        ),
    )


# ──────────────────────────────────────────────────────────────
# Organizations (Warehouses)
# ──────────────────────────────────────────────────────────────

class Warehouse(Base):
    __tablename__ = "warehouses"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid4
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    address: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    country_code: Mapped[str] = mapped_column(String(2), nullable=False, default="KW")
    time_zone: Mapped[str] = mapped_column(String(50), nullable=False, default="UTC")
    operating_hours: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        server_default=functions.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=functions.now(), onupdate=functions.now()
    )

    __table_args__ = (
        CheckConstraint(
            "length(operating_hours) IS NULL OR length(operating_hours) > 0",
            name="ck_wh_oh_len",
        ),
    )

    # Relationships
    members: Mapped[list["WarehouseMember"]] = relationship(
        "WarehouseMember", back_populates="warehouse", cascade="all, delete-orphan"
    )
    locations: Mapped[list["Location"]] = relationship(
        "Location", back_populates="warehouse", cascade="all, delete-orphan"
    )
    inventory_items: Mapped[list["InventoryItem"]] = relationship(
        "InventoryItem", back_populates="warehouse", cascade="all, delete-orphan"
    )
    inbound_orders: Mapped[list["InboundOrder"]] = relationship(
        "InboundOrder", back_populates="warehouse", cascade="save-update"
    )
    outbound_orders: Mapped[list["OutboundOrder"]] = relationship(
        "OutboundOrder", back_populates="warehouse", cascade="save-update"
    )
    inventory_adjustments: Mapped[list["InventoryAdjustment"]] = relationship(
        "InventoryAdjustment", back_populates="warehouse", cascade="save-update"
    )


# ──────────────────────────────────────────────────────────────
# Warehouse members (roles per warehouse)
# ──────────────────────────────────────────────────────────────

class WarehouseMember(Base):
    __tablename__ = "warehouse_members"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(50), nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(
        server_default=functions.now()
    )
    assigned_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("warehouse_id", "user_id", name="uq_wh_member"),
    )

    # Relationships
    warehouse: Mapped["Warehouse"] = relationship(back_populates="members")
    user: Mapped["User"] = relationship(
        back_populates="warehouse_members", foreign_keys=[user_id]
    )


# ──────────────────────────────────────────────────────────────
# Users
# ──────────────────────────────────────────────────────────────

class CustomerAccount(Base):
    __tablename__ = "customer_accounts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    code: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    contact_email: Mapped[Optional[str]] = mapped_column(String(254), nullable=True)
    time_zone: Mapped[str] = mapped_column(
        String(50), nullable=False, default="Asia/Kuwait"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    users: Mapped[list["User"]] = relationship(
        "User", back_populates="customer", foreign_keys="User.customer_id"
    )
    staff_memberships: Mapped[list["CustomerMembership"]] = relationship(
        "CustomerMembership", back_populates="customer", cascade="all, delete-orphan"
    )
    facility_assignments: Mapped[list["CustomerFacility"]] = relationship(
        "CustomerFacility", back_populates="customer", cascade="all, delete-orphan"
    )
    products: Mapped[list["Product"]] = relationship(
        "Product", back_populates="customer"
    )


class CustomerMembership(Base):
    __tablename__ = "customer_memberships"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    assigned_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    assigned_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    user: Mapped["User"] = relationship(
        "User", back_populates="customer_memberships", foreign_keys=[user_id]
    )
    customer: Mapped["CustomerAccount"] = relationship(
        "CustomerAccount", back_populates="staff_memberships"
    )


class CustomerFacility(Base):
    __tablename__ = "customer_facilities"

    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), primary_key=True
    )
    assigned_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    assigned_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    customer: Mapped["CustomerAccount"] = relationship(
        "CustomerAccount", back_populates="facility_assignments"
    )
    warehouse: Mapped["Warehouse"] = relationship()


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    full_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(30), nullable=False, default="operator")
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="CASCADE"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_superuser: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(
        server_default=functions.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=functions.now(), onupdate=functions.now()
    )

    # Relationships (reverse side)
    warehouse_members: Mapped[list["WarehouseMember"]] = relationship(
        "WarehouseMember",
        back_populates="user",
        cascade="all, delete-orphan",
        foreign_keys="WarehouseMember.user_id",
    )
    customer: Mapped[Optional["CustomerAccount"]] = relationship(
        "CustomerAccount", back_populates="users", foreign_keys=[customer_id]
    )
    customer_memberships: Mapped[list["CustomerMembership"]] = relationship(
        "CustomerMembership",
        back_populates="user",
        cascade="all, delete-orphan",
        foreign_keys="CustomerMembership.user_id",
    )
    sessions: Mapped[list["UserSession"]] = relationship(
        "UserSession", back_populates="user", cascade="all, delete-orphan"
    )


# ──────────────────────────────────────────────────────────────
# Products (Master data)
# ──────────────────────────────────────────────────────────────

class Product(Base):
    __tablename__ = "products"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    sku: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    upc: Mapped[Optional[str]] = mapped_column(String(30), unique=True, nullable=True)
    ean13: Mapped[Optional[str]] = mapped_column(String(30), unique=True, nullable=True)
    tracks_lot: Mapped[bool] = mapped_column(Boolean, default=False)
    tracks_expiry: Mapped[bool] = mapped_column(Boolean, default=False)
    tracks_serial: Mapped[bool] = mapped_column(Boolean, default=False)
    storage_class: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    country_of_origin: Mapped[Optional[str]] = mapped_column(String(2), nullable=True)
    length: Mapped[Optional[float]] = mapped_column(Numeric(10, 3), nullable=True)
    width: Mapped[Optional[float]] = mapped_column(Numeric(10, 3), nullable=True)
    height: Mapped[Optional[float]] = mapped_column(Numeric(10, 3), nullable=True)
    cbm: Mapped[Optional[float]] = mapped_column(Numeric(10, 3), nullable=True)
    weight: Mapped[Optional[float]] = mapped_column(Numeric(10, 3), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        server_default=functions.now()
    )

    __table_args__ = (
        CheckConstraint("length IS NULL OR length > 0", name="ck_product_len_pos"),
        CheckConstraint("width IS NULL OR width > 0", name="ck_product_width_pos"),
        CheckConstraint("height IS NULL OR height > 0", name="ck_product_height_pos"),
    )

    # Relationships
    inventory_items: Mapped[list["InventoryItem"]] = relationship(
        "InventoryItem", back_populates="product", cascade="all, delete-orphan"
    )
    classifications: Mapped[list["ProductClassification"]] = relationship(
        "ProductClassification", back_populates="product", cascade="all, delete-orphan"
    )
    customer: Mapped["CustomerAccount"] = relationship(
        "CustomerAccount", back_populates="products"
    )


class ProductClassification(Base):
    __tablename__ = "product_classifications"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False
    )
    jurisdiction: Mapped[str] = mapped_column(String(2), nullable=False)
    code_system_version: Mapped[str] = mapped_column(String(40), nullable=False)
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    source: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="UNVERIFIED")
    review_note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    __table_args__ = (
        UniqueConstraint(
            "product_id",
            "jurisdiction",
            "code_system_version",
            "effective_from",
            name="uq_product_classification_version",
        ),
        CheckConstraint(
            "status IN ('UNVERIFIED', 'REVIEWED', 'SUPERSEDED')",
            name="ck_product_classification_status",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_product_classification_period",
        ),
    )

    product: Mapped["Product"] = relationship(back_populates="classifications")


# ──────────────────────────────────────────────────────────────
# Locations (Approved location master per warehouse)
# ──────────────────────────────────────────────────────────────

class Location(Base):
    __tablename__ = "locations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="ACTIVE"
    )
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        server_default=functions.now()
    )

    __table_args__ = (
        UniqueConstraint("warehouse_id", "name", name="uq_loc_wh_name"),
        CheckConstraint("capacity > 0", name="ck_loc_capacity_pos"),
    )

    # Relationships
    warehouse: Mapped["Warehouse"] = relationship(back_populates="locations")
    inventory_items: Mapped[list["InventoryItem"]] = relationship(
        "InventoryItem", back_populates="location", cascade="all, delete-orphan"
    )


# ──────────────────────────────────────────────────────────────
# Inventory (Stock levels by location/product/warehouse)
# ──────────────────────────────────────────────────────────────

class InventoryItem(Base):
    __tablename__ = "inventory_items"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    location_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("locations.id", ondelete="SET NULL"), nullable=True
    )
    quantity_each: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quantity_case: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quantity_pallet: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    allocated_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lot_number: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    batch_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    serial_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    expiry_date: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="AVAILABLE"
    )
    last_counted: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    last_updated: Mapped[datetime] = mapped_column(
        server_default=functions.now(), onupdate=functions.now()
    )
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")

    __table_args__ = (
        UniqueConstraint(
            "warehouse_id",
            "product_id",
            "location_id",
            "lot_number",
            "status",
            name="uq_inv_wpl_lot",
        ),
        CheckConstraint("quantity_each >= 0", name="ck_inv_qty_each"),
        CheckConstraint("quantity_case >= 0", name="ck_inv_qty_case"),
        CheckConstraint("quantity_pallet >= 0", name="ck_inv_qty_pallet"),
        CheckConstraint(
            "allocated_quantity >= 0 AND allocated_quantity <= quantity_each",
            name="ck_inv_allocated_quantity",
        ),
    )
    __mapper_args__ = {"version_id_col": version}

    # Relationships
    warehouse: Mapped["Warehouse"] = relationship(back_populates="inventory_items")
    product: Mapped["Product"] = relationship(back_populates="inventory_items")
    location: Mapped["Location"] = relationship(back_populates="inventory_items")


# ──────────────────────────────────────────────────────────────
# Inbound Orders
# ──────────────────────────────────────────────────────────────

class InboundOrder(Base):
    __tablename__ = "inbound_orders"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    po_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    asn_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    storer: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="PENDING"
    )
    expected_date: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    expected_arrival: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    sender_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    transport_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    received_date: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        server_default=functions.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=functions.now(), onupdate=functions.now()
    )

    # Relationships
    warehouse: Mapped["Warehouse"] = relationship(back_populates="inbound_orders")
    customer: Mapped["CustomerAccount"] = relationship()
    lines: Mapped[list["InboundLine"]] = relationship(
        "InboundLine", back_populates="order", cascade="all, delete-orphan"
    )
    exceptions: Mapped[list["InboundException"]] = relationship(
        "InboundException", back_populates="order", cascade="all, delete-orphan"
    )


class InboundLine(Base):
    __tablename__ = "inbound_lines"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("inbound_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    location_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("locations.id", ondelete="SET NULL"), nullable=True
    )
    quantity_ordered: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unit_of_measure: Mapped[str] = mapped_column(
        String(20), nullable=False, default="EA"
    )
    lot_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    batch_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    expiry_date: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="PENDING"
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    order: Mapped["InboundOrder"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()
    location: Mapped[Optional["Location"]] = relationship()


class InboundException(Base):
    __tablename__ = "inbound_exceptions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    inbound_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("inbound_orders.id", ondelete="CASCADE"), nullable=False
    )
    inbound_line_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("inbound_lines.id", ondelete="SET NULL"), nullable=True
    )
    exception_type: Mapped[str] = mapped_column(String(30), nullable=False)
    expected_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    actual_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    disposition: Mapped[str] = mapped_column(
        String(30), nullable=False, default="PENDING"
    )
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    resolved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    order: Mapped["InboundOrder"] = relationship(back_populates="exceptions")

    __table_args__ = (
        CheckConstraint(
            "exception_type IN ('SHORT', 'OVER', 'DAMAGED', 'UNKNOWN', 'MISMATCH')",
            name="ck_inbound_exception_type",
        ),
        CheckConstraint(
            "disposition IN ('PENDING', 'ACCEPT', 'QUARANTINE', 'REJECT', 'CLIENT_REVIEW')",
            name="ck_inbound_exception_disposition",
        ),
        CheckConstraint(
            "expected_quantity >= 0 AND actual_quantity >= 0",
            name="ck_inbound_exception_quantities",
        ),
    )


class LogisticUnit(Base):
    __tablename__ = "logistic_units"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    inbound_order_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("inbound_orders.id", ondelete="SET NULL"), nullable=True
    )
    parent_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("logistic_units.id", ondelete="SET NULL"), nullable=True
    )
    sscc: Mapped[str] = mapped_column(String(30), unique=True, nullable=False)
    contents: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="EXPECTED")
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    __table_args__ = (
        CheckConstraint(
            "status IN ('EXPECTED', 'RECEIVED', 'STORED', 'SHIPPED', 'CANCELLED')",
            name="ck_logistic_unit_status",
        ),
    )


# ──────────────────────────────────────────────────────────────
# Outbound Orders
# ──────────────────────────────────────────────────────────────

class OutboundOrder(Base):
    __tablename__ = "outbound_orders"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    order_number: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    client_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    carrier: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    carrier_service: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    tracking_reference: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    cod_amount: Mapped[Optional[float]] = mapped_column(Numeric(12, 3), nullable=True)
    cod_currency: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)
    cod_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="NOT_APPLICABLE"
    )
    customer_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    ship_to_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    ship_to_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ship_to_country: Mapped[Optional[str]] = mapped_column(String(2), nullable=True)
    storer: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="PENDING"
    )
    priority: Mapped[str] = mapped_column(
        String(20), nullable=False, default="NORMAL"
    )
    picking_strategy: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    total_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_weight: Mapped[Optional[float]] = mapped_column(Numeric(10, 3), nullable=True)
    total_cbm: Mapped[Optional[float]] = mapped_column(Numeric(10, 3), nullable=True)
    shipped_date: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    delivered_date: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        server_default=functions.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=functions.now(), onupdate=functions.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "customer_id", "client_reference", name="uq_outbound_client_reference"
        ),
        CheckConstraint(
            "(cod_amount IS NULL AND cod_currency IS NULL AND cod_status = 'NOT_APPLICABLE') "
            "OR (cod_amount > 0 AND cod_currency IS NOT NULL AND "
            "cod_status IN ('UNCOLLECTED', 'COLLECTED', 'SETTLED'))",
            name="ck_outbound_cod_details",
        ),
    )

    # Relationships
    warehouse: Mapped["Warehouse"] = relationship(back_populates="outbound_orders")
    customer: Mapped["CustomerAccount"] = relationship()
    lines: Mapped[list["OutboundLine"]] = relationship(
        "OutboundLine", back_populates="order", cascade="all, delete-orphan"
    )
    returns: Mapped[list["ReturnOrder"]] = relationship(
        "ReturnOrder", back_populates="outbound_order", cascade="all, delete-orphan"
    )
    delivery_events: Mapped[list["DeliveryEvent"]] = relationship(
        "DeliveryEvent", back_populates="outbound_order", cascade="all, delete-orphan"
    )


class DeliveryEvent(Base):
    __tablename__ = "delivery_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    outbound_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("outbound_orders.id", ondelete="CASCADE"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    source_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    collection_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(server_default=functions.now())
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "event_type IN ('ATTEMPT', 'FAILED', 'DELIVERED', 'COD_COLLECTED', 'COD_SETTLED')",
            name="ck_delivery_event_type",
        ),
        UniqueConstraint(
            "outbound_order_id",
            "source_reference",
            name="uq_delivery_order_source_reference",
        ),
    )

    outbound_order: Mapped["OutboundOrder"] = relationship(
        back_populates="delivery_events"
    )


class BillingRate(Base):
    __tablename__ = "billing_rates"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    unit_rate: Mapped[float] = mapped_column(Numeric(12, 3), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    __table_args__ = (
        UniqueConstraint(
            "customer_id",
            "event_type",
            "unit",
            "effective_from",
            name="uq_billing_rate_effective_version",
        ),
        CheckConstraint("unit_rate >= 0", name="ck_billing_rate_nonnegative"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_billing_rate_period",
        ),
    )

    customer: Mapped["CustomerAccount"] = relationship()


class BillableEvent(Base):
    __tablename__ = "billable_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(server_default=functions.now())
    rate_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("billing_rates.id", ondelete="RESTRICT"), nullable=True
    )
    unit_rate: Mapped[Optional[float]] = mapped_column(Numeric(12, 3), nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(String(3), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="NEEDS_RATE")
    review_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint(
            "customer_id",
            "source_type",
            "source_id",
            "event_type",
            name="uq_billable_source_event",
        ),
        CheckConstraint("quantity > 0", name="ck_billable_event_quantity"),
        CheckConstraint(
            "status IN ('NEEDS_RATE', 'PENDING', 'APPROVED', 'DISPUTED', 'FINALIZED')",
            name="ck_billable_event_status",
        ),
    )

    customer: Mapped["CustomerAccount"] = relationship()
    warehouse: Mapped["Warehouse"] = relationship()
    rate: Mapped[Optional["BillingRate"]] = relationship()


class BillingRun(Base):
    __tablename__ = "billing_runs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="DRAFT")
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())
    finalized_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("period_end >= period_start", name="ck_billing_run_period"),
        CheckConstraint(
            "status IN ('DRAFT', 'FINALIZED')", name="ck_billing_run_status"
        ),
    )

    customer: Mapped["CustomerAccount"] = relationship()
    lines: Mapped[list["BillingRunLine"]] = relationship(
        "BillingRunLine", back_populates="billing_run", cascade="all, delete-orphan"
    )


class BillingRunLine(Base):
    __tablename__ = "billing_run_lines"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    billing_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("billing_runs.id", ondelete="CASCADE"), nullable=False
    )
    billable_event_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("billable_events.id", ondelete="RESTRICT"), nullable=False
    )
    rate_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("billing_rates.id", ondelete="RESTRICT"), nullable=False
    )
    rate_version: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    unit_rate: Mapped[float] = mapped_column(Numeric(12, 3), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(12, 3), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "billable_event_id", name="uq_billing_run_line_event_once"
        ),
        CheckConstraint("quantity > 0", name="ck_billing_run_line_quantity"),
    )

    billing_run: Mapped["BillingRun"] = relationship(back_populates="lines")
    billable_event: Mapped["BillableEvent"] = relationship()


class OutboundLine(Base):
    __tablename__ = "outbound_lines"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("outbound_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_picked: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    location_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("locations.id"), nullable=True
    )
    pick_status: Mapped[str] = mapped_column(
        String(50), nullable=False, default="NOT_PICKED"
    )
    pick_sequence: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    order: Mapped["OutboundOrder"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()
    location: Mapped[Optional["Location"]] = relationship()
    allocations: Mapped[list["OutboundAllocation"]] = relationship(
        "OutboundAllocation", back_populates="outbound_line", cascade="all, delete-orphan"
    )


class OutboundAllocation(Base):
    __tablename__ = "outbound_allocations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    outbound_line_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("outbound_lines.id", ondelete="CASCADE"), nullable=False
    )
    inventory_item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("inventory_items.id", ondelete="RESTRICT"), nullable=False
    )
    quantity_allocated: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_picked: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        UniqueConstraint(
            "outbound_line_id", "inventory_item_id", name="uq_outbound_alloc_line_stock"
        ),
        Index("ix_outbound_allocations_inventory_item", "inventory_item_id"),
        CheckConstraint(
            "quantity_allocated > 0 AND quantity_picked >= 0 "
            "AND quantity_picked <= quantity_allocated",
            name="ck_outbound_allocation_quantity",
        ),
    )

    outbound_line: Mapped["OutboundLine"] = relationship(back_populates="allocations")
    inventory_item: Mapped["InventoryItem"] = relationship()


class OutboundPickScanEvent(Base):
    __tablename__ = "outbound_pick_scan_events"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    outbound_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("outbound_orders.id", ondelete="CASCADE"), nullable=False
    )
    request_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    location_code: Mapped[str] = mapped_column(String(100), nullable=False)
    product_code: Mapped[str] = mapped_column(String(100), nullable=False)
    lot_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    __table_args__ = (
        UniqueConstraint(
            "outbound_order_id", "request_id", name="uq_outbound_pick_request"
        ),
        CheckConstraint("quantity > 0", name="ck_outbound_pick_scan_quantity"),
    )


class ReturnOrder(Base):
    __tablename__ = "return_orders"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="RESTRICT"), nullable=False
    )
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    outbound_order_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("outbound_orders.id", ondelete="RESTRICT"), nullable=True
    )
    rma_reference: Mapped[str] = mapped_column(String(100), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN")
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        UniqueConstraint("customer_id", "rma_reference", name="uq_return_client_rma"),
        CheckConstraint(
            "status IN ('OPEN', 'INSPECTING', 'COMPLETED', 'CANCELLED')",
            name="ck_return_order_status",
        ),
    )

    customer: Mapped["CustomerAccount"] = relationship()
    warehouse: Mapped["Warehouse"] = relationship()
    outbound_order: Mapped[Optional["OutboundOrder"]] = relationship(
        back_populates="returns"
    )
    lines: Mapped[list["ReturnLine"]] = relationship(
        "ReturnLine", back_populates="return_order", cascade="all, delete-orphan"
    )


class ReturnLine(Base):
    __tablename__ = "return_lines"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    return_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("return_orders.id", ondelete="CASCADE"), nullable=False
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    outbound_line_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("outbound_lines.id", ondelete="SET NULL"), nullable=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    received_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lot_number: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    disposition: Mapped[str] = mapped_column(String(20), nullable=False, default="PENDING")
    location_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("locations.id", ondelete="SET NULL"), nullable=True
    )
    inspection_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    inspected_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    inspected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_return_line_quantity"),
        CheckConstraint(
            "received_quantity >= 0 AND received_quantity <= quantity",
            name="ck_return_line_received_quantity",
        ),
        CheckConstraint(
            "disposition IN ('PENDING', 'RESTOCK', 'QUARANTINE', 'REPAIR', 'DISPOSE')",
            name="ck_return_line_disposition",
        ),
    )

    return_order: Mapped["ReturnOrder"] = relationship(back_populates="lines")
    product: Mapped["Product"] = relationship()
    location: Mapped[Optional["Location"]] = relationship()


# ──────────────────────────────────────────────────────────────
# Inventory Adjustments
# ──────────────────────────────────────────────────────────────

class InventoryAdjustment(Base):
    __tablename__ = "inventory_adjustments"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[str] = mapped_column(String(100), nullable=False)
    quantity_change: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    reference_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        nullable=True
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        server_default=functions.now()
    )

    __table_args__ = (
        CheckConstraint(
            "reason IN ('RECEIVE', 'DAMAGE', 'THEFT', 'EXPIRY', 'TRANSFER', "
            "'CORRECTION', 'RETURN', 'OTHER')",
            name="ck_adj_reason",
        ),
        CheckConstraint("quantity_change != 0", name="ck_adj_qty_nonzero"),
    )

    # Relationships
    warehouse: Mapped["Warehouse"] = relationship(back_populates="inventory_adjustments")
    created_by_user: Mapped["User | None"] = relationship()


# ──────────────────────────────────────────────────────────────
# Audit Log
# ──────────────────────────────────────────────────────────────

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    changes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    performed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    performed_at: Mapped[datetime] = mapped_column(
        server_default=functions.now()
    )
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    __table_args__ = (
        Index("ix_audit_entity", "entity_type", "entity_id"),
        Index("ix_audit_performed", "performed_by", "performed_at"),
    )

    performed_by_user: Mapped[Optional["User"]] = relationship()


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    user: Mapped["User"] = relationship(back_populates="sessions")

    __table_args__ = (Index("ix_user_sessions_user_id", "user_id"),)


class InventoryMovement(Base):
    __tablename__ = "inventory_movements"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    location_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("locations.id", ondelete="SET NULL"), nullable=True
    )
    quantity_change: Mapped[int] = mapped_column(Integer, nullable=False)
    movement_type: Mapped[str] = mapped_column(String(40), nullable=False)
    reference_type: Mapped[Optional[str]] = mapped_column(String(40))
    reference_id: Mapped[Optional[uuid.UUID]] = mapped_column()
    performed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=functions.now())

    __table_args__ = (
        CheckConstraint("quantity_change != 0", name="ck_movement_nonzero"),
        Index("ix_inventory_movements_product_created", "product_id", "created_at"),
        Index("ix_inventory_movements_reference", "reference_type", "reference_id"),
    )


class CycleCountTask(Base):
    __tablename__ = "cycle_count_tasks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    warehouse_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("warehouses.id", ondelete="RESTRICT"), nullable=False
    )
    customer_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("customer_accounts.id", ondelete="RESTRICT"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="IN_PROGRESS"
    )
    blind_count: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=functions.now(), nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('IN_PROGRESS', 'REVIEW', 'COMPLETED', 'CANCELLED')",
            name="ck_cycle_count_task_status",
        ),
        Index("ix_cycle_count_tasks_warehouse_status", "warehouse_id", "status"),
    )


class CycleCountLocation(Base):
    __tablename__ = "cycle_count_locations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cycle_count_tasks.id", ondelete="CASCADE"), nullable=False
    )
    location_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("locations.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING"
    )
    recount_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    recount_completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    counted_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    counted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    __table_args__ = (
        UniqueConstraint("task_id", "location_id", name="uq_cycle_count_location"),
        CheckConstraint(
            "status IN ('PENDING', 'COUNTED')",
            name="ck_cycle_count_location_status",
        ),
        Index("ix_cycle_count_locations_task_status", "task_id", "status"),
    )


class CycleCountLine(Base):
    __tablename__ = "cycle_count_lines"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid4)
    cycle_count_location_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("cycle_count_locations.id", ondelete="CASCADE"), nullable=False
    )
    inventory_item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("inventory_items.id", ondelete="SET NULL"), nullable=True
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    lot_number: Mapped[str] = mapped_column(
        String(100), nullable=False, default=""
    )
    expiry_date: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    expected_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    counted_quantity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    snapshot_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    counted_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=functions.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "cycle_count_location_id",
            "product_id",
            "lot_number",
            name="uq_cycle_count_line_product_lot",
        ),
        CheckConstraint("expected_quantity >= 0", name="ck_cycle_count_expected"),
        CheckConstraint(
            "counted_quantity IS NULL OR counted_quantity >= 0",
            name="ck_cycle_count_counted",
        ),
        CheckConstraint(
            "snapshot_version IS NULL OR snapshot_version > 0",
            name="ck_cycle_count_version",
        ),
        Index("ix_cycle_count_lines_inventory", "inventory_item_id"),
    )
