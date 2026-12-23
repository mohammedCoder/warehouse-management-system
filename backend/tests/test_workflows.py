import csv
import io
from datetime import date
from uuid import UUID, uuid4

import pytest
from openpyxl import load_workbook
from fastapi.testclient import TestClient

from app.core.security import hash_password
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
from app.models import (
    AuditLog,
    InventoryItem,
    InventoryMovement,
    Location,
    Product,
    User,
)


@pytest.fixture(scope="session", autouse=True)
def database():
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def admin():
    email = f"admin-{uuid4().hex}@example.test"
    password = "Test-Password-123!"
    with SessionLocal() as db:
        db.add(
            User(
                email=email,
                full_name="Test Admin",
                password_hash=hash_password(password),
                role="admin",
                is_active=True,
            )
        )
        db.commit()
    return email, password


def _csv_content(headers: tuple[str, ...], values: tuple[str, ...]) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerow(values)
    return output.getvalue()


def test_receiving_dispatch_customer_portal_and_access_control(admin):
    email, password = admin
    with TestClient(app) as staff:
        assert staff.get("/api/v1/inventory").status_code == 401
        login = staff.post(
            "/api/v1/auth/login",
            json={"email": email, "password": password},
        )
        assert login.status_code == 200
        assert login.json()["user"]["role"] == "admin"

        warehouse = staff.post(
            "/api/v1/warehouses",
            json={
                "name": "Test DC",
                "code": f"WH-{uuid4().hex[:8].upper()}",
                "slug": f"test-{uuid4().hex[:8]}",
            },
        )
        assert warehouse.status_code == 201, warehouse.text
        warehouse_id = warehouse.json()["id"]

        customer = staff.post(
            "/api/v1/customers",
            json={
                "name": f"Customer {uuid4().hex[:8]}",
                "code": f"C{uuid4().hex[:8].upper()}",
                "warehouse_ids": [warehouse_id],
            },
        )
        assert customer.status_code == 201, customer.text
        customer_id = customer.json()["id"]

        location = staff.post(
            "/api/v1/locations",
            json={
                "warehouse_id": warehouse_id,
                "name": "A-01",
                "type": "BIN",
                "capacity": 100,
            },
        )
        assert location.status_code == 201, location.text
        location_id = location.json()["id"]
        overflow_location = staff.post(
            "/api/v1/locations",
            json={
                "warehouse_id": warehouse_id,
                "name": "A-02",
                "type": "BIN",
                "capacity": 100,
            },
        )
        assert overflow_location.status_code == 201, overflow_location.text

        product = staff.post(
            "/api/v1/products",
            json={
                "customer_id": customer_id,
                "sku": f"SKU-{uuid4().hex[:8].upper()}",
                "name": "Test Product",
                "tracks_lot": True,
                "country_of_origin": "KW",
            },
        )
        assert product.status_code == 201, product.text
        product_id = product.json()["id"]

        inbound = staff.post(
            "/api/v1/inbound",
            json={
                "warehouse_id": warehouse_id,
                "customer_id": customer_id,
                "po_reference": "PO-TEST",
                "lines": [
                    {
                        "product_id": product_id,
                        "quantity_ordered": 10,
                        "location_id": location_id,
                        "lot_number": "LOT-1",
                    }
                ],
            },
        )
        assert inbound.status_code == 201, inbound.text
        inbound_order = inbound.json()
        receipt_payload = {
            "request_id": str(uuid4()),
                "lines": [
                    {
                        "line_id": inbound_order["lines"][0]["id"],
                        "quantity": 10,
                        "location_id": location_id,
                    }
                ]
            }
        receipt = staff.post(
            f"/api/v1/inbound/{inbound_order['id']}/receive",
            json=receipt_payload,
        )
        assert receipt.status_code == 200, receipt.text
        assert receipt.json()["status"] == "RECEIVED"
        receipt_retry = staff.post(
            f"/api/v1/inbound/{inbound_order['id']}/receive",
            json=receipt_payload,
        )
        assert receipt_retry.status_code == 200, receipt_retry.text
        assert receipt_retry.json()["lines"][0]["quantity_received"] == 10
        conflicting_receipt = staff.post(
            f"/api/v1/inbound/{inbound_order['id']}/receive",
            json={
                **receipt_payload,
                "lines": [{**receipt_payload["lines"][0], "quantity": 9}],
            },
        )
        assert conflicting_receipt.status_code == 409
        received_stock = staff.get("/api/v1/inventory").json()[0]
        putaway = staff.post(
            f"/api/v1/inventory/{received_stock['id']}/putaway",
            json={
                "destination_location_id": overflow_location.json()["id"],
                "quantity": 2,
            },
        )
        assert putaway.status_code == 200, putaway.text
        assert putaway.json()["quantity_each"] == 2

        outbound_payload = {
            "warehouse_id": warehouse_id,
            "customer_id": customer_id,
            "customer_reference": "WEB-ORDER-1",
            "ship_to_name": "Test Consignee",
            "ship_to_address": "Test Address, Kuwait",
            "ship_to_country": "KW",
            "cod_amount": "12.500",
            "cod_currency": "KWD",
            "lines": [{"product_id": product_id, "quantity": 4}],
        }
        outbound = staff.post(
            "/api/v1/outbound",
            json=outbound_payload,
        )
        assert outbound.status_code == 201, outbound.text
        outbound_order = outbound.json()
        retried_outbound = staff.post("/api/v1/outbound", json=outbound_payload)
        assert retried_outbound.status_code == 201, retried_outbound.text
        assert retried_outbound.json()["id"] == outbound_order["id"]
        order_path = f"/api/v1/outbound/{outbound_order['id']}"
        allocated = staff.post(f"{order_path}/allocate")
        assert allocated.status_code == 200, allocated.text
        assert allocated.json()["status"] == "PICKING"
        pick_allocations = allocated.json()["lines"][0]["allocations"]
        assert pick_allocations and all(
            allocation["location_code"] for allocation in pick_allocations
        )

        denied_adjustment = staff.post(
            "/api/v1/inventory/adjustments",
            json={
                "warehouse_id": warehouse_id,
                "product_id": product_id,
                "location_id": location_id,
                "quantity_change": -7,
                "lot_number": "LOT-1",
                "reason": "CORRECTION",
            },
        )
        assert denied_adjustment.status_code == 409

        wrong_bin = staff.post(
            f"{order_path}/pick-scan",
            json={
                "location_code": "WRONG-BIN",
                "product_code": product.json()["sku"],
                "lot_number": "LOT-1",
                "request_id": str(uuid4()),
                "quantity": 4,
            },
        )
        assert wrong_bin.status_code == 409
        picked = None
        for allocation in pick_allocations:
            scan_payload = {
                "request_id": str(uuid4()),
                "location_code": allocation["location_code"],
                "product_code": product.json()["sku"],
                "lot_number": allocation["lot_number"],
                "quantity": allocation["quantity_allocated"],
            }
            picked = staff.post(
                f"{order_path}/pick-scan",
                json=scan_payload,
            )
            assert picked.status_code == 200, picked.text
            picked_retry = staff.post(
                f"{order_path}/pick-scan", json=scan_payload
            )
            assert picked_retry.status_code == 200, picked_retry.text
            assert picked_retry.json()["lines"][0]["quantity_picked"] == sum(
                item["quantity_picked"]
                for item in picked.json()["lines"][0]["allocations"]
            )
            conflicting_retry = staff.post(
                f"{order_path}/pick-scan",
                json={**scan_payload, "quantity": scan_payload["quantity"] + 1},
            )
            assert conflicting_retry.status_code == 409
        assert picked is not None
        assert picked.json()["status"] == "READY"
        dispatched = staff.post(
            f"{order_path}/dispatch",
            json={
                "carrier": "Test Carrier",
                "carrier_service": "Next Day",
                "tracking_reference": "TRACK-123",
            },
        )
        assert dispatched.status_code == 200, dispatched.text
        assert dispatched.json()["status"] == "SHIPPED"
        assert dispatched.json()["tracking_reference"] == "TRACK-123"
        assert staff.post(f"{order_path}/dispatch").status_code == 409
        failed_delivery_payload = {
            "event_type": "FAILED",
            "source_reference": "CARRIER-EVENT-1",
            "failure_reason": "Customer not available",
        }
        failed_delivery = staff.post(
            f"{order_path}/delivery-events", json=failed_delivery_payload
        )
        assert failed_delivery.status_code == 201, failed_delivery.text
        assert staff.post(
            f"{order_path}/delivery-events", json=failed_delivery_payload
        ).json()["id"] == failed_delivery.json()["id"]
        collected = staff.post(
            f"{order_path}/delivery-events",
            json={
                "event_type": "COD_COLLECTED",
                "source_reference": "CARRIER-COD-1",
                "collection_reference": "CASH-RECEIPT-1",
            },
        )
        assert collected.status_code == 201, collected.text
        assert collected.json()["cod_status"] == "COLLECTED"
        settled = staff.post(
            f"{order_path}/delivery-events",
            json={
                "event_type": "COD_SETTLED",
                "source_reference": "CARRIER-SETTLEMENT-1",
                "collection_reference": "BANK-SETTLEMENT-1",
            },
        )
        assert settled.status_code == 201, settled.text
        assert settled.json()["cod_status"] == "SETTLED"
        delivered = staff.post(
            f"{order_path}/delivery-events",
            json={
                "event_type": "DELIVERED",
                "source_reference": "CARRIER-DELIVERED-1",
            },
        )
        assert delivered.status_code == 201, delivered.text
        assert delivered.json()["order_status"] == "DELIVERED"
        effective_from = date.today().isoformat()
        country_setting = staff.post(
            "/api/v1/country-settings",
            json={
                "country_code": "QA",
                "country_name": "Test Country",
                "default_currency": "QAR",
                "time_zone": "Asia/Qatar",
                "languages": ["en", "ar"],
                "address_format": "Street, City, Postal code",
                "source": "Integration test configuration",
                "owner": "Test administrator",
                "effective_from": effective_from,
            },
        )
        assert country_setting.status_code == 201, country_setting.text
        classification = staff.post(
            f"/api/v1/products/{product_id}/classifications",
            json={
                "jurisdiction": "KW",
                "code_system_version": "TEST-2026",
                "code": "123456",
                "description": "Demo classification only",
                "effective_from": effective_from,
                "source": "Integration test mapping",
            },
        )
        assert classification.status_code == 201, classification.text
        assert classification.json()["status"] == "UNVERIFIED"
        broker_pack = staff.get(
            f"{order_path}/broker-pack", params={"jurisdiction": "KW"}
        )
        assert broker_pack.status_code == 200, broker_pack.text
        broker_workbook = load_workbook(
            io.BytesIO(broker_pack.content), read_only=True
        )
        assert broker_workbook["Goods"]["G2"].value == "UNVERIFIED"
        assert "requires review" in broker_workbook["Data gaps"]["B2"].value
        broker_workbook.close()
        reviewed_classification = staff.post(
            f"/api/v1/product-classifications/{classification.json()['id']}/review",
            json={
                "status": "REVIEWED",
                "review_note": "Reviewed for test purposes; not a customs ruling",
            },
        )
        assert reviewed_classification.status_code == 200
        assert reviewed_classification.json()["status"] == "REVIEWED"

        stock = staff.get("/api/v1/inventory")
        assert stock.status_code == 200, stock.text
        assert sum(item["quantity_each"] for item in stock.json()) == 6
        assert sum(item["allocated_quantity"] for item in stock.json()) == 0

        return_order = staff.post(
            "/api/v1/returns",
            json={
                "warehouse_id": warehouse_id,
                "customer_id": customer_id,
                "outbound_order_id": outbound_order["id"],
                "rma_reference": "RMA-TEST-1",
                "reason": "Customer exchange",
                "lines": [
                    {
                        "product_id": product_id,
                        "outbound_line_id": outbound_order["lines"][0]["id"],
                        "quantity": 1,
                        "lot_number": "LOT-1",
                    }
                ],
            },
        )
        assert return_order.status_code == 201, return_order.text
        return_id = return_order.json()["id"]
        return_line_id = return_order.json()["lines"][0]["id"]
        returned = staff.post(
            f"/api/v1/returns/{return_id}/receive",
            json={"line_id": return_line_id, "quantity": 1},
        )
        assert returned.status_code == 200, returned.text
        disposition = staff.post(
            f"/api/v1/returns/{return_id}/lines/{return_line_id}/disposition",
            json={
                "disposition": "RESTOCK",
                "location_id": location_id,
                "inspection_note": "Sealed and fit for sale",
            },
        )
        assert disposition.status_code == 200, disposition.text
        assert disposition.json()["status"] == "COMPLETED"
        assert staff.get("/api/v1/inventory").json()

        for event_type, unit_rate in (
            ("RECEIVING", "0.100"),
            ("PICK", "0.200"),
            ("RETURN_PROCESSING", "0.300"),
        ):
            rate = staff.post(
                "/api/v1/billing/rates",
                json={
                    "customer_id": customer_id,
                    "event_type": event_type,
                    "unit": "EACH",
                    "unit_rate": unit_rate,
                    "currency": "KWD",
                    "effective_from": effective_from,
                },
            )
            assert rate.status_code == 201, rate.text
        billing_events = staff.get(
            "/api/v1/billing/events",
            params={
                "customer_id": customer_id,
                "start_date": effective_from,
                "end_date": effective_from,
            },
        )
        assert billing_events.status_code == 200, billing_events.text
        assert len(billing_events.json()) == 3
        for event in billing_events.json():
            reviewed = staff.post(
                f"/api/v1/billing/events/{event['id']}/review",
                json={"status": "APPROVED", "reason": "Verified against operation"},
            )
            assert reviewed.status_code == 200, reviewed.text
        run = staff.post(
            "/api/v1/billing/runs",
            json={
                "customer_id": customer_id,
                "period_start": effective_from,
                "period_end": effective_from,
            },
        )
        assert run.status_code == 201, run.text
        finalized_run = staff.post(
            f"/api/v1/billing/runs/{run.json()['id']}/finalize"
        )
        assert finalized_run.status_code == 200, finalized_run.text
        assert finalized_run.json()["status"] == "FINALIZED"
        assert len(finalized_run.json()["lines"]) == 3
        export = staff.get(f"/api/v1/billing/runs/{run.json()['id']}/export")
        assert export.status_code == 200
        assert export.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument"
        )

        second_customer = staff.post(
            "/api/v1/customers",
            json={
                "name": f"Other {uuid4().hex[:8]}",
                "code": f"O{uuid4().hex[:8].upper()}",
                "warehouse_ids": [warehouse_id],
            },
        )
        assert second_customer.status_code == 201
        second_product = staff.post(
            "/api/v1/products",
            json={
                "customer_id": second_customer.json()["id"],
                "sku": f"OTHER-{uuid4().hex[:8].upper()}",
                "name": "Other Customer Product",
            },
        )
        assert second_product.status_code == 201
        adjustment = staff.post(
            "/api/v1/inventory/adjustments",
            json={
                "warehouse_id": warehouse_id,
                "product_id": second_product.json()["id"],
                "location_id": location_id,
                "quantity_change": 3,
                "reason": "CORRECTION",
            },
        )
        assert adjustment.status_code == 201, adjustment.text
        assert staff.get("/api/v1/audit").status_code == 200

    portal_email = f"portal-{uuid4().hex}@example.test"
    portal_password = "Portal-Password-123!"
    with TestClient(app) as staff:
        staff.post("/api/v1/auth/login", json={"email": email, "password": password})
        portal_user = staff.post(
            f"/api/v1/customers/{customer_id}/portal-user",
            json={
                "email": portal_email,
                "full_name": "Portal User",
                "password": portal_password,
            },
        )
        assert portal_user.status_code == 201, portal_user.text

    with TestClient(app) as portal:
        login = portal.post(
            "/api/v1/auth/login",
            json={"email": portal_email, "password": portal_password},
        )
        assert login.status_code == 200, login.text
        assert login.json()["user"]["role"] == "customer"
        portal_stock = portal.get("/api/v1/portal/stock")
        assert portal_stock.status_code == 200, portal_stock.text
        assert len(portal_stock.json()) == 2
        assert portal_stock.json()[0]["customer_id"] == customer_id
        assert sum(item["quantity_each"] for item in portal_stock.json()) == 7
        assert portal.get("/api/v1/inventory").status_code == 403
        customer_order_payload = {
            "customer_id": customer_id,
            "warehouse_id": warehouse_id,
            "customer_reference": "PORTAL-WEB-ORDER-1",
            "ship_to_name": "Portal Consignee",
            "ship_to_address": "Portal Address, Kuwait",
            "ship_to_country": "KW",
            "lines": [{"product_id": product_id, "quantity": 1}],
        }
        customer_order = portal.post(
            "/api/v1/portal/outbound", json=customer_order_payload
        )
        assert customer_order.status_code == 201, customer_order.text
        retry = portal.post("/api/v1/portal/outbound", json=customer_order_payload)
        assert retry.status_code == 201, retry.text
        assert retry.json()["id"] == customer_order.json()["id"]
        customer_orders = portal.get("/api/v1/portal/orders")
        assert customer_orders.status_code == 200
        customer_orders = customer_orders.json()
        assert any(
            order["tracking_reference"] == "TRACK-123"
            for order in customer_orders["outbound"]
        )
        assert customer_orders["returns"][0]["rma_reference"] == "RMA-TEST-1"
        assert portal.post("/api/v1/auth/logout").status_code == 204
        assert portal.get("/api/v1/portal/stock").status_code == 401


def test_staff_client_and_facility_assignments_enforce_data_scope(admin):
    email, password = admin
    with TestClient(app) as staff:
        assert staff.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        ).status_code == 200
        warehouses = []
        customers = []
        products = []
        locations = []
        for suffix in ("ONE", "TWO"):
            warehouse = staff.post(
                "/api/v1/warehouses",
                json={
                    "name": f"Scope {suffix}",
                    "code": f"SCOPE-{suffix}-{uuid4().hex[:6].upper()}",
                    "slug": f"scope-{suffix.lower()}-{uuid4().hex[:6]}",
                },
            )
            assert warehouse.status_code == 201, warehouse.text
            warehouses.append(warehouse.json())
            customer = staff.post(
                "/api/v1/customers",
                json={
                    "name": f"Scope Client {suffix} {uuid4().hex[:6]}",
                    "code": f"SC-{suffix}-{uuid4().hex[:6].upper()}",
                    "time_zone": "Asia/Kuwait",
                    "warehouse_ids": [warehouse.json()["id"]],
                },
            )
            assert customer.status_code == 201, customer.text
            customers.append(customer.json())
            product = staff.post(
                "/api/v1/products",
                json={
                    "customer_id": customer.json()["id"],
                    "sku": f"SCOPE-{suffix}-{uuid4().hex[:8].upper()}",
                    "name": f"Scoped Product {suffix}",
                },
            )
            assert product.status_code == 201, product.text
            products.append(product.json())
            location = staff.post(
                "/api/v1/locations",
                json={
                    "warehouse_id": warehouse.json()["id"],
                    "name": f"SCOPE-{suffix}-A-01",
                    "type": "PALLET",
                },
            )
            assert location.status_code == 201, location.text
            locations.append(location.json())
            adjustment = staff.post(
                "/api/v1/inventory/adjustments",
                json={
                    "warehouse_id": warehouse.json()["id"],
                    "product_id": product.json()["id"],
                    "location_id": location.json()["id"],
                    "quantity_change": 4,
                    "reason": "CORRECTION",
                },
            )
            assert adjustment.status_code == 201, adjustment.text

        operator_email = f"scoped-{uuid4().hex}@example.test"
        operator_password = "Operator-Password-123!"
        operator = staff.post(
            "/api/v1/users",
            json={
                "email": operator_email,
                "full_name": "Scoped Operator",
                "password": operator_password,
                "role": "operator",
                "customer_ids": [customers[0]["id"]],
                "warehouse_ids": [warehouses[0]["id"]],
            },
        )
        assert operator.status_code == 201, operator.text
        operator_id = operator.json()["id"]
        assert operator.json()["customer_ids"] == [customers[0]["id"]]
        assert operator.json()["warehouse_ids"] == [warehouses[0]["id"]]

    with TestClient(app) as scoped:
        login = scoped.post(
            "/api/v1/auth/login",
            json={"email": operator_email, "password": operator_password},
        )
        assert login.status_code == 200, login.text
        assert [item["id"] for item in scoped.get("/api/v1/warehouses").json()] == [
            warehouses[0]["id"]
        ]
        assert [item["id"] for item in scoped.get("/api/v1/customers").json()] == [
            customers[0]["id"]
        ]
        assert [item["id"] for item in scoped.get("/api/v1/products").json()] == [
            products[0]["id"]
        ]
        assert scoped.get(
            f"/api/v1/products?customer_id={customers[1]['id']}"
        ).status_code == 404
        assert len(scoped.get("/api/v1/inventory").json()) == 1
        dashboard = scoped.get("/api/v1/dashboard/kpi")
        assert dashboard.status_code == 200, dashboard.text
        assert dashboard.json()["customers"] == 1
        report = scoped.get("/api/v1/reports/inventory")
        assert report.status_code == 200, report.text
        assert [
            item["customer_id"] for item in report.json()["customers"]
        ] == [customers[0]["id"]]
        product_export = scoped.get("/api/v1/products/export?file_format=xlsx")
        assert product_export.status_code == 200
        workbook = load_workbook(io.BytesIO(product_export.content), read_only=True)
        exported_skus = [
            row[0].value
            for row in workbook["Products"].iter_rows(min_row=2)
        ]
        workbook.close()
        assert exported_skus == [products[0]["sku"]]
        assert scoped.get(
            f"/api/v1/inventory?warehouse_id={warehouses[1]['id']}"
        ).status_code == 404
        assert scoped.get(
            f"/api/v1/locations/labels?warehouse_id={warehouses[1]['id']}"
        ).status_code == 404
        assert scoped.post(
            "/api/v1/cycle-counts",
            json={
                "warehouse_id": warehouses[1]["id"],
                "customer_id": customers[1]["id"],
            },
        ).status_code == 404

    with TestClient(app) as staff:
        assert staff.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        ).status_code == 200
        updated = staff.put(
            f"/api/v1/users/{operator_id}/access",
            json={
                "customer_ids": [customers[1]["id"]],
                "warehouse_ids": [warehouses[1]["id"]],
                "is_active": True,
            },
        )
        assert updated.status_code == 200, updated.text

    with TestClient(app) as scoped:
        assert scoped.post(
            "/api/v1/auth/login",
            json={"email": operator_email, "password": operator_password},
        ).status_code == 200
        assert [item["id"] for item in scoped.get("/api/v1/customers").json()] == [
            customers[1]["id"]
        ]


def test_deactivated_customer_is_editable_but_portal_access_is_blocked(admin):
    email, password = admin
    with TestClient(app) as staff:
        assert staff.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        ).status_code == 200
        warehouse = staff.post(
            "/api/v1/warehouses",
            json={
                "name": "Lifecycle DC",
                "code": f"LC-{uuid4().hex[:8].upper()}",
                "slug": f"lifecycle-{uuid4().hex[:8]}",
            },
        )
        customer = staff.post(
            "/api/v1/customers",
            json={
                "name": f"Lifecycle Client {uuid4().hex[:6]}",
                "code": f"LC-{uuid4().hex[:8].upper()}",
                "warehouse_ids": [warehouse.json()["id"]],
            },
        )
        assert customer.status_code == 201, customer.text
        portal_email = f"lifecycle-{uuid4().hex}@example.test"
        portal_password = "Portal-Password-123!"
        portal_user = staff.post(
            f"/api/v1/customers/{customer.json()['id']}/portal-user",
            json={
                "email": portal_email,
                "full_name": "Lifecycle Portal User",
                "password": portal_password,
            },
        )
        assert portal_user.status_code == 201, portal_user.text
        updated = staff.put(
            f"/api/v1/customers/{customer.json()['id']}",
            json={
                "name": customer.json()["name"],
                "contact_email": None,
                "time_zone": "Asia/Kuwait",
                "warehouse_ids": [],
                "is_active": False,
            },
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["is_active"] is False
        assert updated.json()["warehouse_ids"] == []
        assert any(
            item["id"] == customer.json()["id"] and not item["is_active"]
            for item in staff.get("/api/v1/customers").json()
        )

    with TestClient(app) as portal:
        login = portal.post(
            "/api/v1/auth/login",
            json={"email": portal_email, "password": portal_password},
        )
        assert login.status_code == 401


def test_asn_receiving_exceptions_csv_and_logistic_units(admin):
    email, password = admin
    with TestClient(app) as staff:
        assert staff.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        ).status_code == 200
        warehouse = staff.post(
            "/api/v1/warehouses",
            json={
                "name": "ASN Test DC",
                "code": f"ASN-{uuid4().hex[:8].upper()}",
                "slug": f"asn-{uuid4().hex[:8]}",
            },
        )
        assert warehouse.status_code == 201, warehouse.text
        customer = staff.post(
            "/api/v1/customers",
            json={
                "name": f"ASN Client {uuid4().hex[:6]}",
                "code": f"ASN-{uuid4().hex[:8].upper()}",
                "warehouse_ids": [warehouse.json()["id"]],
            },
        )
        assert customer.status_code == 201, customer.text
        location = staff.post(
            "/api/v1/locations",
            json={
                "warehouse_id": warehouse.json()["id"],
                "name": "ASN-A-01",
                "type": "PALLET",
            },
        )
        assert location.status_code == 201, location.text
        product = staff.post(
            "/api/v1/products",
            json={
                "customer_id": customer.json()["id"],
                "sku": f"ASN-{uuid4().hex[:8].upper()}",
                "name": "ASN Test Product",
                "tracks_lot": True,
            },
        )
        assert product.status_code == 201, product.text
        payload = {
            "warehouse_id": warehouse.json()["id"],
            "customer_id": customer.json()["id"],
            "asn_reference": f"ASN-{uuid4().hex[:8].upper()}",
            "sender_name": "Supplier Ltd",
            "expected_arrival": "2026-12-24T10:00:00+03:00",
            "transport_reference": "TRK-123",
            "lines": [
                {
                    "product_id": product.json()["id"],
                    "quantity_ordered": 10,
                    "unit_of_measure": "EA",
                    "location_id": location.json()["id"],
                    "lot_number": "LOT-ASN-01",
                }
            ],
        }
        asn = staff.post("/api/v1/asns", json=payload)
        assert asn.status_code == 201, asn.text
        assert asn.json()["asn_reference"] == payload["asn_reference"]
        assert asn.json()["sender_name"] == "Supplier Ltd"
        retry_asn = staff.post("/api/v1/asns", json=payload)
        assert retry_asn.status_code == 201, retry_asn.text
        assert retry_asn.json()["id"] == asn.json()["id"]
        mismatched_asn = {**payload, "sender_name": "Different supplier"}
        assert staff.post("/api/v1/asns", json=mismatched_asn).status_code == 409

        key_response = staff.post(
            "/api/v1/integrations/keys",
            json={
                "customer_id": customer.json()["id"],
                "name": "ASN integration test",
                "scopes": [
                    "asns:write",
                    "orders:write",
                    "stock:read",
                    "shipments:read",
                ],
            },
        )
        assert key_response.status_code == 201, key_response.text
        integration_key = key_response.json()["secret"]
        key_headers = {"X-WMS-API-Key": integration_key}
        assert staff.get("/api/v1/integrations/keys").json()[0]["key_prefix"]
        integration_asn_payload = {
            **payload,
            "asn_reference": f"API-ASN-{uuid4().hex[:8].upper()}",
        }
        integration_asn = staff.post(
            "/api/v1/integrations/v1/asns",
            json=integration_asn_payload,
            headers=key_headers,
        )
        assert integration_asn.status_code == 201, integration_asn.text
        integration_asn_retry = staff.post(
            "/api/v1/integrations/v1/asns",
            json=integration_asn_payload,
            headers=key_headers,
        )
        assert integration_asn_retry.json()["id"] == integration_asn.json()["id"]
        assert staff.get(
            "/api/v1/integrations/v1/stock", headers=key_headers
        ).status_code == 200
        integration_order_payload = {
            "warehouse_id": warehouse.json()["id"],
            "customer_id": customer.json()["id"],
            "customer_reference": "INTEGRATION-ORDER-1",
            "ship_to_name": "API Consignee",
            "ship_to_address": "API Address, Kuwait",
            "ship_to_country": "KW",
            "lines": [{"product_id": product.json()["id"], "quantity": 1}],
        }
        integration_order = staff.post(
            "/api/v1/integrations/v1/orders",
            json=integration_order_payload,
            headers=key_headers,
        )
        assert integration_order.status_code == 201, integration_order.text
        integration_order_retry = staff.post(
            "/api/v1/integrations/v1/orders",
            json=integration_order_payload,
            headers=key_headers,
        )
        assert integration_order_retry.json()["id"] == integration_order.json()["id"]
        integration_shipment = staff.get(
            "/api/v1/integrations/v1/shipments/INTEGRATION-ORDER-1",
            headers=key_headers,
        )
        assert integration_shipment.status_code == 200, integration_shipment.text
        limited_key = staff.post(
            "/api/v1/integrations/keys",
            json={
                "customer_id": customer.json()["id"],
                "name": "Rate limit test",
                "scopes": ["stock:read"],
                "rate_limit_per_minute": 1,
            },
        )
        assert limited_key.status_code == 201, limited_key.text
        limited_headers = {"X-WMS-API-Key": limited_key.json()["secret"]}
        assert staff.get(
            "/api/v1/integrations/v1/stock", headers=limited_headers
        ).status_code == 200
        rate_limited = staff.get(
            "/api/v1/integrations/v1/stock", headers=limited_headers
        )
        assert rate_limited.status_code == 429
        assert int(rate_limited.headers["Retry-After"]) > 0
        assert staff.get(
            "/api/v1/integrations/v1/stock",
            headers={"X-WMS-API-Key": "wms_live_invalid"},
        ).status_code == 401

        line_id = asn.json()["lines"][0]["id"]
        receipt_payload = {
                "request_id": str(uuid4()),
                "lines": [
                    {
                        "line_id": line_id,
                        "quantity": 6,
                        "damaged_quantity": 2,
                        "overage_quantity": 1,
                        "finalize_remaining": True,
                        "location_id": location.json()["id"],
                    }
                ]
            }
        receipt = staff.post(
            f"/api/v1/inbound/{asn.json()['id']}/receive",
            json=receipt_payload,
        )
        assert receipt.status_code == 200, receipt.text
        assert receipt.json()["status"] == "EXCEPTION"
        assert receipt.json()["lines"][0]["quantity_received"] == 6
        assert {item["exception_type"] for item in receipt.json()["exceptions"]} == {
            "SHORT",
            "DAMAGED",
            "OVER",
        }
        stock = staff.get(
            f"/api/v1/inventory?customer_id={customer.json()['id']}"
        )
        assert stock.status_code == 200, stock.text
        assert sum(item["quantity_each"] for item in stock.json()) == 6
        receipt_retry = staff.post(
            f"/api/v1/inbound/{asn.json()['id']}/receive",
            json=receipt_payload,
        )
        assert receipt_retry.status_code == 200, receipt_retry.text
        assert staff.get(
            f"/api/v1/inventory?customer_id={customer.json()['id']}"
        ).json() == stock.json()

        for item in receipt.json()["exceptions"]:
            disposition = {
                "SHORT": "CLIENT_REVIEW",
                "DAMAGED": "QUARANTINE",
                "OVER": "REJECT",
            }[item["exception_type"]]
            resolved = staff.post(
                f"/api/v1/inbound/{asn.json()['id']}/exceptions/{item['id']}/resolve",
                json={"disposition": disposition, "reason": "Reviewed by receiving lead"},
            )
            assert resolved.status_code == 200, resolved.text
        assert resolved.json()["order_status"] == "RECEIVED"

        unknown = staff.post(
            f"/api/v1/inbound/{asn.json()['id']}/exceptions/unknown",
            json={"actual_quantity": 2, "reason": "Unlisted carton at the dock"},
        )
        assert unknown.status_code == 200, unknown.text
        assert unknown.json()["exception_type"] == "UNKNOWN"

        base = "00312345678901234"
        weighted_sum = sum(
            int(digit) * (3 if index % 2 == 0 else 1)
            for index, digit in enumerate(reversed(base))
        )
        sscc = base + str((10 - weighted_sum % 10) % 10)
        unit = staff.post(
            "/api/v1/logistic-units",
            json={
                "customer_id": customer.json()["id"],
                "warehouse_id": warehouse.json()["id"],
                "inbound_order_id": asn.json()["id"],
                "sscc": sscc,
            },
        )
        assert unit.status_code == 201, unit.text
        assert staff.get(f"/api/v1/logistic-units/{sscc}").status_code == 200
        labels = staff.get(
            f"/api/v1/logistic-unit-labels?warehouse_id={warehouse.json()['id']}"
        )
        assert labels.status_code == 200
        assert labels.content.startswith(b"%PDF")

        template = staff.get("/api/v1/asns/import-template")
        assert template.status_code == 200
        import_csv = _csv_content(
            (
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
            ),
            (
                customer.json()["code"],
                warehouse.json()["code"],
                f"CSV-ASN-{uuid4().hex[:8]}",
                "CSV Supplier",
                "2026-12-25T10:00:00+03:00",
                "CSV-TRK",
                product.json()["sku"],
                "5",
                "EA",
                location.json()["name"],
                "LOT-CSV-01",
                "",
            ),
        )
        preview = staff.post(
            "/api/v1/asns/import/preview",
            files={"file": ("asns.csv", import_csv, "text/csv")},
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["valid"] is True, preview.json()
        imported = staff.post(
            "/api/v1/asns/import",
            files={"file": ("asns.csv", import_csv, "text/csv")},
        )
        assert imported.status_code == 200, imported.text
        assert imported.json()["created_count"] == 1
        duplicate_preview = staff.post(
            "/api/v1/asns/import/preview",
            files={"file": ("asns.csv", import_csv, "text/csv")},
        )
        assert duplicate_preview.json()["valid"] is False
        revoked = staff.post(
            f"/api/v1/integrations/keys/{key_response.json()['id']}/revoke"
        )
        assert revoked.status_code == 200
        assert staff.get(
            "/api/v1/integrations/v1/stock", headers=key_headers
        ).status_code == 401


def test_bulk_location_generation_is_inclusive_and_idempotent(admin):
    email, password = admin
    with TestClient(app) as staff:
        login = staff.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200
        warehouse = staff.post(
            "/api/v1/warehouses",
            json={
                "name": "Bulk Test DC",
                "code": f"WH-{uuid4().hex[:8].upper()}",
                "slug": f"bulk-{uuid4().hex[:8]}",
            },
        )
        assert warehouse.status_code == 201, warehouse.text

        payload = {
            "warehouse_code": warehouse.json()["code"],
            "aisle_start": "A",
            "aisle_end": "B",
            "bay_start": 0,
            "bay_end": 1,
            "level_start": 0,
            "level_end": 0,
            "pallet_start": 0,
            "pallet_end": 1,
        }
        preview = staff.post("/api/v1/locations/bulk-generate/preview", json=payload)
        assert preview.status_code == 200, preview.text
        assert preview.json()["total_count"] == 8
        assert preview.json()["create_count"] == 8
        assert preview.json()["sample_codes"][0] == f"{warehouse.json()['code']}-A-00-00-00"

        created = staff.post("/api/v1/locations/bulk-generate", json=payload)
        assert created.status_code == 201, created.text
        assert created.json()["created_count"] == 8
        repeated = staff.post("/api/v1/locations/bulk-generate", json=payload)
        assert repeated.status_code == 201, repeated.text
        assert repeated.json()["created_count"] == 0
        assert repeated.json()["skipped_count"] == 8

        invalid = staff.post(
            "/api/v1/locations/bulk-generate/preview",
            json={**payload, "bay_start": 2, "bay_end": 1},
        )
        assert invalid.status_code == 422

    with SessionLocal() as db:
        assert db.query(Location).filter(
            Location.warehouse_id == UUID(warehouse.json()["id"])
        ).count() == 8
        assert db.query(AuditLog).filter(AuditLog.action == "BULK_CREATE").count() == 8


def test_csv_imports_are_validated_audited_and_exportable(admin):
    email, password = admin
    with TestClient(app) as staff:
        login = staff.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200
        warehouse = staff.post(
            "/api/v1/warehouses",
            json={
                "name": "Import Test DC",
                "code": f"WH-{uuid4().hex[:8].upper()}",
                "slug": f"import-{uuid4().hex[:8]}",
            },
        )
        assert warehouse.status_code == 201, warehouse.text
        customer = staff.post(
            "/api/v1/customers",
            json={
                "name": "Import Customer",
                "code": f"C-{uuid4().hex[:8].upper()}",
                "warehouse_ids": [warehouse.json()["id"]],
            },
        )
        assert customer.status_code == 201, customer.text
        location = staff.post(
            "/api/v1/locations",
            json={
                "warehouse_id": warehouse.json()["id"],
                "name": "WH-A-00-00-00",
                "type": "PALLET",
                "capacity": 1,
            },
        )
        assert location.status_code == 201, location.text

        sku = "=1+1"
        product_csv = _csv_content(
            (
                "customer_code",
                "sku",
                "upc",
                "ean13",
                "name",
                "description",
                "tracks_lot",
                "tracks_expiry",
            ),
            (
                customer.json()["code"],
                sku,
                "098765432109",
                "",
                "CSV Product",
                "",
                "false",
                "false",
            ),
        )
        product_preview = staff.post(
            "/api/v1/products/import/preview",
            files={"file": ("products.csv", product_csv, "text/csv")},
        )
        assert product_preview.status_code == 200, product_preview.text
        assert product_preview.json()["valid"] is True
        imported_product = staff.post(
            "/api/v1/products/import",
            files={"file": ("products.csv", product_csv, "text/csv")},
        )
        assert imported_product.status_code == 200, imported_product.text
        assert imported_product.json()["created_count"] == 1

        inventory_csv = _csv_content(
            (
                "warehouse_code",
                "sku",
                "location_code",
                "lot_number",
                "expiry_date",
                "quantity_each",
            ),
            (warehouse.json()["code"], sku, "WH-A-00-00-00", "", "", "15"),
        )
        invalid_inventory_csv = _csv_content(
            (
                "warehouse_code",
                "sku",
                "location_code",
                "lot_number",
                "expiry_date",
                "quantity_each",
            ),
            (warehouse.json()["code"], sku, "WH-A-00-00-00", "", "20261220", "2147483648"),
        )
        invalid_preview = staff.post(
            "/api/v1/inventory/import/preview",
            files={"file": ("invalid-inventory.csv", invalid_inventory_csv, "text/csv")},
        )
        assert invalid_preview.status_code == 200
        assert invalid_preview.json()["valid"] is False

        inventory_preview = staff.post(
            "/api/v1/inventory/import/preview",
            files={"file": ("inventory.csv", inventory_csv, "text/csv")},
        )
        assert inventory_preview.status_code == 200, inventory_preview.text
        assert inventory_preview.json()["valid"] is True
        imported_inventory = staff.post(
            "/api/v1/inventory/import",
            files={"file": ("inventory.csv", inventory_csv, "text/csv")},
        )
        assert imported_inventory.status_code == 200, imported_inventory.text
        assert imported_inventory.json()["created_count"] == 1

        duplicate_preview = staff.post(
            "/api/v1/inventory/import/preview",
            files={"file": ("inventory.csv", inventory_csv, "text/csv")},
        )
        assert duplicate_preview.status_code == 200
        assert duplicate_preview.json()["valid"] is False
        duplicate_commit = staff.post(
            "/api/v1/inventory/import",
            files={"file": ("inventory.csv", inventory_csv, "text/csv")},
        )
        assert duplicate_commit.status_code == 422

        xlsx = staff.get("/api/v1/products/export?file_format=xlsx")
        pdf = staff.get("/api/v1/inventory/export?file_format=pdf")
        assert xlsx.status_code == 200 and xlsx.content.startswith(b"PK")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
        workbook = load_workbook(io.BytesIO(xlsx.content), read_only=True)
        sku_cell = next(
            row[0]
            for row in workbook["Products"].iter_rows(min_row=2)
            if row[0].value == "'=1+1"
        )
        assert sku_cell.data_type == "s"
        workbook.close()

    with SessionLocal() as db:
        product = db.query(Product).filter(Product.sku == sku).one()
        assert product.upc == "098765432109"
        item = db.query(InventoryItem).filter(InventoryItem.product_id == product.id).one()
        assert item.quantity_each == 15
        assert (
            db.query(InventoryMovement)
            .filter(InventoryMovement.movement_type == "OPENING_BALANCE")
            .count()
            == 1
        )
        assert (
            db.query(AuditLog)
            .filter(AuditLog.action == "OPENING_BALANCE_IMPORT")
            .count()
            == 1
        )


def test_blind_cycle_count_scanning_review_reconciliation_and_labels(admin):
    email, password = admin
    with TestClient(app) as staff:
        assert staff.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        ).status_code == 200
        warehouse = staff.post(
            "/api/v1/warehouses",
            json={
                "name": "Cycle Count DC",
                "code": f"CC-{uuid4().hex[:8].upper()}",
                "slug": f"cycle-count-{uuid4().hex[:8]}",
            },
        )
        assert warehouse.status_code == 201, warehouse.text
        customer = staff.post(
            "/api/v1/customers",
            json={
                "name": f"Count Client {uuid4().hex[:6]}",
                "code": f"CC-{uuid4().hex[:8].upper()}",
                "warehouse_ids": [warehouse.json()["id"]],
            },
        )
        assert customer.status_code == 201, customer.text
        location = staff.post(
            "/api/v1/locations",
            json={
                "warehouse_id": warehouse.json()["id"],
                "name": "CC-A-01-01",
                "type": "PALLET",
                "capacity": 1,
            },
        )
        assert location.status_code == 201, location.text
        product = staff.post(
            "/api/v1/products",
            json={
                "customer_id": customer.json()["id"],
                "sku": f"COUNT-{uuid4().hex[:8].upper()}",
                "upc": "012345678905",
                "name": "Cycle Count Product",
                "tracks_lot": False,
            },
        )
        assert product.status_code == 201, product.text
        other_customer = staff.post(
            "/api/v1/customers",
            json={
                "name": f"Other Count Client {uuid4().hex[:6]}",
                "code": f"OTHER-CC-{uuid4().hex[:6].upper()}",
            },
        )
        assert other_customer.status_code == 201, other_customer.text
        other_product = staff.post(
            "/api/v1/products",
            json={
                "customer_id": other_customer.json()["id"],
                "sku": f"OTHER-COUNT-{uuid4().hex[:8].upper()}",
                "name": "Other Client Product",
                "tracks_lot": False,
            },
        )
        assert other_product.status_code == 201, other_product.text
        adjustment = staff.post(
            "/api/v1/inventory/adjustments",
            json={
                "warehouse_id": warehouse.json()["id"],
                "product_id": product.json()["id"],
                "location_id": location.json()["id"],
                "quantity_change": 6,
                "reason": "CORRECTION",
            },
        )
        assert adjustment.status_code == 201, adjustment.text

        task_response = staff.post(
            "/api/v1/cycle-counts",
            json={
                "warehouse_id": warehouse.json()["id"],
                "customer_id": customer.json()["id"],
            },
        )
        assert task_response.status_code == 201, task_response.text
        task = task_response.json()
        assert task["status"] == "IN_PROGRESS"
        assert task["blind_count"] is True
        assert task["locations"][0]["lines"] == []

        unconfirmed_empty = staff.post(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/complete",
            json={"confirm_empty": False},
        )
        assert unconfirmed_empty.status_code == 422

        wrong_client_scan = staff.put(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/items",
            json={
                "sku": other_product.json()["sku"],
                "counted_quantity": 1,
            },
        )
        assert wrong_client_scan.status_code == 422

        scanned = staff.put(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/items",
            json={
                "sku": product.json()["upc"],
                "lot_number": "",
                "counted_quantity": 4,
            },
        )
        assert scanned.status_code == 200, scanned.text
        visible_line = scanned.json()["locations"][0]["lines"][0]
        assert visible_line["expected_quantity"] is None
        assert visible_line["counted_quantity"] == 4

        location_complete = staff.post(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/complete",
            json={"confirm_empty": False},
        )
        assert location_complete.status_code == 200, location_complete.text
        review_line = location_complete.json()["locations"][0]["lines"][0]
        assert location_complete.json()["status"] == "REVIEW"
        assert review_line["expected_quantity"] == 6
        assert review_line["variance"] == -2
        assert location_complete.json()["locations"][0]["recount_required"] is True
        assert staff.post(f"/api/v1/cycle-counts/{task['id']}/reconcile").status_code == 409

        recount = staff.post(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/recount"
        )
        assert recount.status_code == 200, recount.text
        assert recount.json()["status"] == "IN_PROGRESS"
        rescan = staff.put(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/items",
            json={
                "sku": product.json()["sku"],
                "lot_number": "",
                "counted_quantity": 4,
            },
        )
        assert rescan.status_code == 200, rescan.text
        recounted = staff.post(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/complete",
            json={"confirm_empty": False},
        )
        assert recounted.status_code == 200, recounted.text
        assert recounted.json()["locations"][0]["recount_completed"] is True

        labels = staff.get(
            f"/api/v1/locations/labels?warehouse_id={warehouse.json()['id']}"
        )
        assert labels.status_code == 200, labels.text
        assert labels.content.startswith(b"%PDF")

        reconciled = staff.post(f"/api/v1/cycle-counts/{task['id']}/reconcile")
        assert reconciled.status_code == 200, reconciled.text
        assert reconciled.json()["task"]["status"] == "COMPLETED"
        assert reconciled.json()["adjustment_lines"] == 1
        assert reconciled.json()["units_adjusted"] == 2
        assert reconciled.json()["signed_delta"] == -2

    with SessionLocal() as db:
        inventory = (
            db.query(InventoryItem)
            .filter(InventoryItem.product_id == UUID(product.json()["id"]))
            .one()
        )
        assert inventory.quantity_each == 4
        assert inventory.version == 2
        assert (
            db.query(InventoryMovement)
            .filter(InventoryMovement.movement_type == "CYCLE_COUNT")
            .count()
            == 1
        )
        assert (
            db.query(AuditLog)
            .filter(AuditLog.action == "CYCLE_COUNT_ADJUSTMENT")
            .count()
            == 1
        )


def test_cycle_count_reconciliation_rejects_inventory_changed_after_snapshot(admin):
    email, password = admin
    with TestClient(app) as staff:
        assert staff.post(
            "/api/v1/auth/login", json={"email": email, "password": password}
        ).status_code == 200
        warehouse = staff.post(
            "/api/v1/warehouses",
            json={
                "name": "Count Conflict DC",
                "code": f"CF-{uuid4().hex[:8].upper()}",
                "slug": f"count-conflict-{uuid4().hex[:8]}",
            },
        )
        customer = staff.post(
            "/api/v1/customers",
            json={
                "name": f"Conflict Client {uuid4().hex[:6]}",
                "code": f"CF-{uuid4().hex[:8].upper()}",
                "warehouse_ids": [warehouse.json()["id"]],
            },
        )
        location = staff.post(
            "/api/v1/locations",
            json={
                "warehouse_id": warehouse.json()["id"],
                "name": "CF-A-01",
                "type": "PALLET",
            },
        )
        product = staff.post(
            "/api/v1/products",
            json={
                "customer_id": customer.json()["id"],
                "sku": f"CONFLICT-{uuid4().hex[:8].upper()}",
                "name": "Concurrent Count Product",
                "tracks_lot": False,
            },
        )
        initial = staff.post(
            "/api/v1/inventory/adjustments",
            json={
                "warehouse_id": warehouse.json()["id"],
                "product_id": product.json()["id"],
                "location_id": location.json()["id"],
                "quantity_change": 10,
                "reason": "CORRECTION",
            },
        )
        assert initial.status_code == 201, initial.text
        task = staff.post(
            "/api/v1/cycle-counts",
            json={
                "warehouse_id": warehouse.json()["id"],
                "customer_id": customer.json()["id"],
            },
        ).json()
        scanned = staff.put(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/items",
            json={"sku": product.json()["sku"], "counted_quantity": 9},
        )
        assert scanned.status_code == 200, scanned.text
        completed = staff.post(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/complete",
            json={"confirm_empty": False},
        )
        assert completed.status_code == 200, completed.text
        recount = staff.post(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/recount"
        )
        assert recount.status_code == 200, recount.text
        rescan = staff.put(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/items",
            json={"sku": product.json()["sku"], "counted_quantity": 9},
        )
        assert rescan.status_code == 200, rescan.text
        recounted = staff.post(
            f"/api/v1/cycle-counts/{task['id']}/locations/{location.json()['id']}/complete",
            json={"confirm_empty": False},
        )
        assert recounted.status_code == 200, recounted.text
        concurrent_adjustment = staff.post(
            "/api/v1/inventory/adjustments",
            json={
                "warehouse_id": warehouse.json()["id"],
                "product_id": product.json()["id"],
                "location_id": location.json()["id"],
                "quantity_change": 1,
                "reason": "CORRECTION",
            },
        )
        assert concurrent_adjustment.status_code == 201, concurrent_adjustment.text

        conflict = staff.post(f"/api/v1/cycle-counts/{task['id']}/reconcile")
        assert conflict.status_code == 409
        assert "changed after the count snapshot" in conflict.json()["detail"]
