import re
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(RequestModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("A valid email address is required")
        return value


class WarehouseCreate(RequestModel):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=2, max_length=120, pattern=r"^[A-Z0-9_-]+$")
    slug: str = Field(min_length=1, max_length=120, pattern=r"^[a-z0-9_-]+$")
    address: str | None = Field(default=None, max_length=500)
    country_code: str = Field(default="KW", pattern=r"^[A-Z]{2}$")
    time_zone: str = Field(default="Asia/Kuwait", min_length=1, max_length=50)

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value

class LocationCreate(RequestModel):
    warehouse_id: UUID
    name: str = Field(min_length=1, max_length=100)
    type: str = Field(default="BIN", min_length=1, max_length=50)
    capacity: int = Field(default=1, ge=1)
    description: str | None = Field(default=None, max_length=500)


class LocationBulkGenerate(RequestModel):
    warehouse_code: str = Field(
        min_length=2, max_length=120, pattern=r"^[A-Z0-9_-]+$"
    )
    aisle_start: str = Field(pattern=r"^[A-Z]$")
    aisle_end: str = Field(pattern=r"^[A-Z]$")
    bay_start: int = Field(ge=0, le=999)
    bay_end: int = Field(ge=0, le=999)
    level_start: int = Field(ge=0, le=999)
    level_end: int = Field(ge=0, le=999)
    pallet_start: int = Field(ge=0, le=999)
    pallet_end: int = Field(ge=0, le=999)

    @field_validator("warehouse_code", mode="before")
    @classmethod
    def normalize_warehouse_code(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("aisle_start", "aisle_end", mode="before")
    @classmethod
    def normalize_aisle(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_ranges(self):
        for start_name, end_name in (
            ("aisle_start", "aisle_end"),
            ("bay_start", "bay_end"),
            ("level_start", "level_end"),
            ("pallet_start", "pallet_end"),
        ):
            start = getattr(self, start_name)
            end = getattr(self, end_name)
            if start > end:
                raise ValueError(f"{start_name} must be less than or equal to {end_name}")
        return self


class CustomerCreate(RequestModel):
    name: str = Field(min_length=1, max_length=200)
    code: str = Field(min_length=2, max_length=50, pattern=r"^[A-Z0-9_-]+$")
    contact_email: str | None = Field(default=None, max_length=254)
    time_zone: str = Field(default="Asia/Kuwait", min_length=1, max_length=50)
    warehouse_ids: list[UUID] = Field(default_factory=list, max_length=100)

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A client name is required")
        return value

    @field_validator("code", mode="before")
    @classmethod
    def normalize_code(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("contact_email")
    @classmethod
    def normalize_contact_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("A valid email address is required")
        return value

    @field_validator("time_zone")
    @classmethod
    def validate_time_zone(cls, value: str) -> str:
        value = value.strip()
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("A valid IANA time zone is required") from error
        return value

    @model_validator(mode="after")
    def unique_warehouses(self):
        if len(self.warehouse_ids) != len(set(self.warehouse_ids)):
            raise ValueError("warehouse_ids must be unique")
        return self


class CustomerUpdate(RequestModel):
    name: str = Field(min_length=1, max_length=200)
    contact_email: str | None = Field(default=None, max_length=254)
    time_zone: str = Field(min_length=1, max_length=50)
    warehouse_ids: list[UUID] = Field(max_length=100)
    is_active: bool

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A client name is required")
        return value

    @field_validator("contact_email")
    @classmethod
    def normalize_contact_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("A valid email address is required")
        return value

    @field_validator("time_zone")
    @classmethod
    def validate_time_zone(cls, value: str) -> str:
        value = value.strip()
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as error:
            raise ValueError("A valid IANA time zone is required") from error
        return value

    @model_validator(mode="after")
    def unique_warehouses(self):
        if len(self.warehouse_ids) != len(set(self.warehouse_ids)):
            raise ValueError("warehouse_ids must be unique")
        return self

class PortalUserCreate(RequestModel):
    email: str = Field(min_length=3, max_length=254)
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("A valid email address is required")
        return value


class StaffUserCreate(PortalUserCreate):
    role: Literal["admin", "operator"] = "operator"
    customer_ids: list[UUID] = Field(default_factory=list, max_length=100)
    warehouse_ids: list[UUID] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def unique_assignments(self):
        if len(self.customer_ids) != len(set(self.customer_ids)):
            raise ValueError("customer_ids must be unique")
        if len(self.warehouse_ids) != len(set(self.warehouse_ids)):
            raise ValueError("warehouse_ids must be unique")
        return self


class UserAccessUpdate(RequestModel):
    customer_ids: list[UUID] = Field(max_length=100)
    warehouse_ids: list[UUID] = Field(max_length=100)
    is_active: bool

    @model_validator(mode="after")
    def unique_assignments(self):
        if len(self.customer_ids) != len(set(self.customer_ids)):
            raise ValueError("customer_ids must be unique")
        if len(self.warehouse_ids) != len(set(self.warehouse_ids)):
            raise ValueError("warehouse_ids must be unique")
        return self


class ProductCreate(RequestModel):
    customer_id: UUID
    sku: str = Field(min_length=1, max_length=50)
    upc: str | None = Field(default=None, max_length=30)
    ean13: str | None = Field(default=None, max_length=30)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    tracks_lot: bool = True
    tracks_expiry: bool = False
    country_of_origin: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")

    @field_validator("sku")
    @classmethod
    def normalize_sku(cls, value: str) -> str:
        return value.strip()

    @field_validator("upc", "ean13")
    @classmethod
    def normalize_barcode(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class InboundLineInput(RequestModel):
    product_id: UUID
    quantity_ordered: int = Field(ge=1)
    unit_of_measure: str = Field(default="EA", min_length=1, max_length=20)
    location_id: UUID | None = None
    lot_number: str = Field(default="", max_length=100)
    expiry_date: date | None = None

    @field_validator("unit_of_measure")
    @classmethod
    def normalize_unit(cls, value: str) -> str:
        return value.strip().upper()


class InboundCreate(RequestModel):
    warehouse_id: UUID
    customer_id: UUID
    po_reference: str | None = Field(default=None, max_length=100)
    asn_reference: str | None = Field(default=None, max_length=100)
    sender_name: str | None = Field(default=None, max_length=200)
    expected_arrival: str | None = Field(default=None, max_length=50)
    transport_reference: str | None = Field(default=None, max_length=100)
    expected_date: date | None = None
    notes: str | None = None
    lines: list[InboundLineInput] = Field(min_length=1, max_length=100)


class ReceiveLineInput(RequestModel):
    line_id: UUID
    quantity: int = Field(ge=1)
    damaged_quantity: int = Field(default=0, ge=0)
    overage_quantity: int = Field(default=0, ge=0)
    finalize_remaining: bool = False
    location_id: UUID | None = None


class ReceiveRequest(RequestModel):
    request_id: UUID
    lines: list[ReceiveLineInput] = Field(min_length=1, max_length=100)


class ASNCreate(InboundCreate):
    asn_reference: str = Field(min_length=1, max_length=100)
    lines: list[InboundLineInput] = Field(min_length=1, max_length=500)

    @field_validator("asn_reference", "sender_name", "transport_reference")
    @classmethod
    def normalize_reference(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class InboundExceptionResolve(RequestModel):
    disposition: Literal["ACCEPT", "QUARANTINE", "REJECT", "CLIENT_REVIEW"]
    reason: str = Field(min_length=3, max_length=1000)


class UnknownInboundExceptionCreate(RequestModel):
    actual_quantity: int = Field(ge=1)
    reason: str = Field(min_length=3, max_length=1000)


class LogisticUnitCreate(RequestModel):
    customer_id: UUID
    warehouse_id: UUID
    inbound_order_id: UUID | None = None
    parent_sscc: str | None = Field(default=None, max_length=30)
    sscc: str = Field(pattern=r"^\d{18}$")

    @field_validator("sscc")
    @classmethod
    def validate_sscc_check_digit(cls, value: str) -> str:
        weighted_sum = sum(
            int(digit) * (3 if index % 2 == 0 else 1)
            for index, digit in enumerate(reversed(value[:17]))
        )
        if (10 - weighted_sum % 10) % 10 != int(value[-1]):
            raise ValueError("SSCC check digit is invalid")
        return value


class OutboundLineInput(RequestModel):
    product_id: UUID
    quantity: int = Field(ge=1)


class OutboundCreate(RequestModel):
    warehouse_id: UUID
    customer_id: UUID
    customer_reference: str = Field(min_length=1, max_length=100)
    ship_to_name: str = Field(min_length=1, max_length=200)
    ship_to_address: str = Field(min_length=1, max_length=1000)
    ship_to_country: str = Field(pattern=r"^[A-Z]{2}$")
    cod_amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=3)
    cod_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    priority: Literal["NORMAL", "HIGH", "URGENT"] = "NORMAL"
    picking_strategy: Literal["FEFO", "FIFO"] = "FEFO"
    notes: str | None = None
    lines: list[OutboundLineInput] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def cod_fields_must_be_paired(self):
        if (self.cod_amount is None) != (self.cod_currency is None):
            raise ValueError("cod_amount and cod_currency must be provided together")
        return self


class DeliveryEventCreate(RequestModel):
    event_type: Literal["ATTEMPT", "FAILED", "DELIVERED", "COD_COLLECTED", "COD_SETTLED"]
    source_reference: str = Field(min_length=1, max_length=120)
    failure_reason: str | None = Field(default=None, max_length=500)
    collection_reference: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def validate_delivery_event_details(self):
        if self.event_type == "FAILED" and not self.failure_reason:
            raise ValueError("failure_reason is required for failed deliveries")
        if self.event_type in {"COD_COLLECTED", "COD_SETTLED"} and not self.collection_reference:
            raise ValueError("collection_reference is required for COD events")
        return self


class BillingRateCreate(RequestModel):
    customer_id: UUID
    event_type: Literal[
        "RECEIVING", "PICK", "PACK", "PUTAWAY", "RETURN_PROCESSING", "STORAGE"
    ]
    unit: Literal["EACH", "LINE", "PALLET", "DAY", "ORDER"]
    unit_rate: Decimal = Field(ge=0, max_digits=12, decimal_places=3)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    effective_from: date
    effective_to: date | None = None

    @model_validator(mode="after")
    def valid_rate_period(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot be before effective_from")
        return self


class BillableEventReview(RequestModel):
    status: Literal["APPROVED", "DISPUTED"]
    reason: str = Field(min_length=1, max_length=500)


class BillingRunCreate(RequestModel):
    customer_id: UUID
    period_start: date
    period_end: date

    @model_validator(mode="after")
    def valid_billing_period(self):
        if self.period_end < self.period_start:
            raise ValueError("period_end cannot be before period_start")
        return self


class ProductClassificationCreate(RequestModel):
    jurisdiction: str = Field(pattern=r"^[A-Z]{2}$")
    code_system_version: str = Field(min_length=1, max_length=40)
    code: str = Field(pattern=r"^\d{4,12}$")
    description: str | None = Field(default=None, max_length=500)
    effective_from: date
    effective_to: date | None = None
    source: str = Field(min_length=1, max_length=300)

    @model_validator(mode="after")
    def valid_classification_period(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("effective_to cannot be before effective_from")
        return self


class ProductClassificationReview(RequestModel):
    status: Literal["REVIEWED", "SUPERSEDED"]
    review_note: str = Field(min_length=1, max_length=500)


class CountrySettingCreate(RequestModel):
    country_code: str = Field(pattern=r"^[A-Z]{2}$")
    country_name: str = Field(min_length=1, max_length=100)
    default_currency: str = Field(pattern=r"^[A-Z]{3}$")
    time_zone: str = Field(min_length=1, max_length=50)
    languages: list[str] = Field(min_length=1, max_length=10)
    address_format: str | None = Field(default=None, max_length=1000)
    document_template: str | None = Field(default=None, max_length=100)
    source: str = Field(min_length=1, max_length=300)
    owner: str = Field(min_length=1, max_length=100)
    effective_from: date

    @field_validator("time_zone")
    @classmethod
    def validate_time_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Unknown IANA time zone") from exc
        return value

    @field_validator("languages")
    @classmethod
    def validate_languages(cls, value: list[str]) -> list[str]:
        if any(not re.fullmatch(r"[a-z]{2}(-[A-Z]{2})?", item) for item in value):
            raise ValueError("Languages must be lowercase language tags such as en or ar")
        return list(dict.fromkeys(value))


class IntegrationKeyCreate(RequestModel):
    customer_id: UUID
    name: str = Field(min_length=1, max_length=100)
    scopes: list[
        Literal["asns:write", "orders:write", "stock:read", "shipments:read"]
    ] = Field(min_length=1, max_length=4)
    rate_limit_per_minute: int = Field(default=120, ge=1, le=10000)
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def expiry_must_be_future_and_timezone_aware(
        cls, value: datetime | None
    ) -> datetime | None:
        if value is not None:
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("expires_at must include a timezone")
            if value <= datetime.now(timezone.utc):
                raise ValueError("expires_at must be in the future")
        return value


class OutboundPickScan(RequestModel):
    request_id: UUID
    location_code: str = Field(min_length=1, max_length=100)
    product_code: str = Field(min_length=1, max_length=100)
    lot_number: str | None = Field(default=None, max_length=100)
    quantity: int = Field(ge=1)


class ShipmentDispatchInput(RequestModel):
    carrier: str | None = Field(default=None, max_length=100)
    carrier_service: str | None = Field(default=None, max_length=100)
    tracking_reference: str | None = Field(default=None, max_length=150)


class PutawayInput(RequestModel):
    destination_location_id: UUID
    quantity: int = Field(ge=1)


class ReturnLineInput(RequestModel):
    product_id: UUID
    quantity: int = Field(ge=1)
    outbound_line_id: UUID | None = None
    lot_number: str = Field(default="", max_length=100)


class ReturnCreate(RequestModel):
    warehouse_id: UUID
    customer_id: UUID
    outbound_order_id: UUID | None = None
    rma_reference: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=500)
    lines: list[ReturnLineInput] = Field(min_length=1, max_length=100)


class ReturnReceiveInput(RequestModel):
    line_id: UUID
    quantity: int = Field(ge=1)


class ReturnDispositionInput(RequestModel):
    disposition: Literal["RESTOCK", "QUARANTINE", "REPAIR", "DISPOSE"]
    location_id: UUID | None = None
    inspection_note: str = Field(min_length=1, max_length=1000)


class InventoryAdjustment(RequestModel):
    warehouse_id: UUID
    product_id: UUID
    location_id: UUID
    quantity_change: int
    lot_number: str = Field(default="", max_length=100)
    reason: Literal["CORRECTION", "DAMAGE", "THEFT", "RETURN", "OTHER"]
    notes: str | None = None

    @model_validator(mode="after")
    def quantity_must_be_nonzero(self):
        if self.quantity_change == 0:
            raise ValueError("quantity_change cannot be zero")
        return self


class CycleCountCreate(RequestModel):
    warehouse_id: UUID
    customer_id: UUID | None = None
    location_ids: list[UUID] | None = Field(default=None, max_length=500)
    blind_count: bool = True


class CycleCountItemInput(RequestModel):
    sku: str = Field(min_length=1, max_length=50)
    lot_number: str = Field(default="", max_length=100)
    expiry_date: date | None = None
    counted_quantity: int = Field(ge=0, le=2_147_483_647)


class CycleCountLocationComplete(RequestModel):
    confirm_empty: bool = False
