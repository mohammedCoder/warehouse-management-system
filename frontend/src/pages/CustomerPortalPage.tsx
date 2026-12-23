import { useState, type FormEvent } from "react";

import { api, type InboundOrder, type InventoryRow, type OutboundOrder, type Product, type Warehouse } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import Notice from "../components/Notice";
import PageTitle from "../components/PageTitle";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

interface CustomerCatalog {
  warehouses: Warehouse[];
  products: Product[];
}

interface CustomerOrders {
  inbound: InboundOrder[];
  outbound: OutboundOrder[];
}

export default function CustomerPortalPage() {
  const { user } = useAuth();
  const { t } = useLocale();
  const stock = useApiResource<InventoryRow[]>("/portal/stock");
  const orders = useApiResource<CustomerOrders>("/portal/orders");
  const catalog = useApiResource<CustomerCatalog>("/portal/catalog");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const totalUnits = (stock.data ?? []).reduce((total, item) => total + item.quantity_each, 0);
  const availableUnits = (stock.data ?? []).reduce((total, item) => total + item.available_quantity, 0);

  async function submitAsn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setError(null);
    setSuccess(null);
    try {
      await api<InboundOrder>("/asns", {
        method: "POST",
        body: JSON.stringify({
          customer_id: user?.customer_id,
          warehouse_id: form.get("warehouse_id"),
          asn_reference: form.get("asn_reference"),
          sender_name: form.get("sender_name") || null,
          expected_arrival: form.get("expected_arrival") || null,
          transport_reference: form.get("transport_reference") || null,
          lines: [{
            product_id: form.get("product_id"),
            quantity_ordered: Number(form.get("quantity")),
            unit_of_measure: "EA",
            lot_number: form.get("lot_number") || "",
            expiry_date: form.get("expiry_date") || null,
          }],
        }),
      });
      formElement.reset();
      setSuccess(t("ASN submitted to your 3PL warehouse."));
      orders.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not submit ASN");
    }
  }

  async function submitOutbound(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setError(null);
    setSuccess(null);
    try {
      await api<OutboundOrder>("/portal/outbound", {
        method: "POST",
        body: JSON.stringify({
          customer_id: user?.customer_id,
          warehouse_id: form.get("outbound_warehouse_id"),
          customer_reference: form.get("outbound_reference"),
          ship_to_name: form.get("outbound_ship_to_name"),
          ship_to_address: form.get("outbound_ship_to_address"),
          ship_to_country: form.get("outbound_ship_to_country"),
          cod_amount: form.get("outbound_cod_amount") || null,
          cod_currency: form.get("outbound_cod_amount") ? form.get("outbound_cod_currency") : null,
          priority: form.get("outbound_priority"),
          lines: [{
            product_id: form.get("outbound_product_id"),
            quantity: Number(form.get("outbound_quantity")),
          }],
        }),
      });
      formElement.reset();
      setSuccess(t("Outbound order submitted. Your warehouse team can now allocate it."));
      orders.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not submit outbound order");
    }
  }

  return (
    <>
      <PageTitle
        title={`${t("Stock portal")}${user?.customer_name ? ` · ${user.customer_name}` : ""}`}
        description={t("A private view of your products, inventory, and warehouse order progress.")}
      />
      {stock.error && <p className="mb-4 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{stock.error}</p>}
      {error && <Notice>{error}</Notice>}
      {success && <Notice tone="success">{success}</Notice>}
      <section className="mb-5 rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Submit an advance shipment notice")}</h2>
        <p className="mt-1 text-sm text-ink-soft">{t("Tell your warehouse what is expected. Receiving discrepancies remain subject to review.")}</p>
        <form className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4" onSubmit={(event) => void submitAsn(event)}>
          <label className="text-sm">{t("ASN reference")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="asn_reference" required maxLength={100} /></label>
          <label className="text-sm">{t("Destination warehouse")}<select className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="warehouse_id" defaultValue="" required>
            <option value="" disabled>{t("Select warehouse")}</option>
            {(catalog.data?.warehouses ?? []).map((warehouse) => <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Supplier / sender")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="sender_name" maxLength={200} /></label>
          <label className="text-sm">{t("Expected arrival")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="expected_arrival" type="datetime-local" /></label>
          <label className="text-sm">{t("Transport reference")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="transport_reference" maxLength={100} /></label>
          <label className="text-sm">{t("Product")}<select className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="product_id" defaultValue="" required>
            <option value="" disabled>{t("Select product")}</option>
            {(catalog.data?.products ?? []).map((product) => <option key={product.id} value={product.id}>{product.sku} — {product.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Expected quantity")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="quantity" type="number" min="1" defaultValue="1" required /></label>
          <label className="text-sm">{t("Lot / batch")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="lot_number" maxLength={100} /></label>
          <label className="text-sm">{t("Expiry date")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="expiry_date" type="date" /></label>
          <div className="flex items-end"><button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white" disabled={!catalog.data?.products.length || !catalog.data?.warehouses.length}>{t("Submit ASN")}</button></div>
        </form>
      </section>
      <section className="mb-5 rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Submit an outbound order")}</h2>
        <p className="mt-1 text-sm text-ink-soft">{t("The client reference makes safe retries return the original order instead of creating duplicates.")}</p>
        <form className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4" onSubmit={(event) => void submitOutbound(event)}>
          <label className="text-sm">{t("Client order reference")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="outbound_reference" required maxLength={100} /></label>
          <label className="text-sm">{t("Ship-to name")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="outbound_ship_to_name" required maxLength={200} /></label>
          <label className="text-sm">{t("Ship-to address")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="outbound_ship_to_address" required maxLength={1000} /></label>
          <label className="text-sm">{t("Ship-to country")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="outbound_ship_to_country" required maxLength={2} pattern="[A-Z]{2}" defaultValue="KW" /></label>
          <label className="text-sm">{t("Warehouse")}<select className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="outbound_warehouse_id" defaultValue="" required>
            <option value="" disabled>{t("Select warehouse")}</option>
            {(catalog.data?.warehouses ?? []).map((warehouse) => <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Product")}<select className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="outbound_product_id" defaultValue="" required>
            <option value="" disabled>{t("Select product")}</option>
            {(catalog.data?.products ?? []).map((product) => <option key={product.id} value={product.id}>{product.sku} — {product.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Quantity")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="outbound_quantity" type="number" min="1" defaultValue="1" required /></label>
          <label className="text-sm">{t("Priority")}<select className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="outbound_priority"><option value="NORMAL">{t("Normal")}</option><option value="HIGH">{t("High")}</option><option value="URGENT">{t("Urgent")}</option></select></label>
          <label className="text-sm">{t("COD amount (optional)")}<input className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="outbound_cod_amount" type="number" min="0.001" step="0.001" /></label>
          <label className="text-sm">{t("COD currency")}<select className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2" name="outbound_cod_currency" defaultValue="KWD"><option value="KWD">KWD</option><option value="SAR">SAR</option><option value="AED">AED</option><option value="BHD">BHD</option><option value="OMR">OMR</option><option value="QAR">QAR</option></select></label>
          <div className="flex items-end"><button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white" disabled={!catalog.data?.products.length || !catalog.data?.warehouses.length}>{t("Submit order")}</button></div>
        </form>
      </section>
      <div className="mb-5 grid gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-ink/10 bg-white p-5"><div className="text-sm text-ink-soft">{t("Units in warehouse")}</div><div className="mt-2 text-3xl font-display font-bold">{totalUnits.toLocaleString()}</div></div>
        <div className="rounded-lg border border-ink/10 bg-white p-5"><div className="text-sm text-ink-soft">{t("Available units")}</div><div className="mt-2 text-3xl font-display font-bold">{availableUnits.toLocaleString()}</div></div>
        <div className="rounded-lg border border-ink/10 bg-white p-5"><div className="text-sm text-ink-soft">{t("Reserved for orders")}</div><div className="mt-2 text-3xl font-display font-bold">{(totalUnits - availableUnits).toLocaleString()}</div></div>
      </div>
      <section className="rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Your stock")}</h2>
        {stock.loading ? <p className="py-5 text-sm text-ink-soft">{t("Loading your stock…")}</p> : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-start text-sm"><thead><tr className="border-b border-ink/10 text-ink-soft"><th className="p-2">{t("Product")}</th><th className="p-2">{t("Warehouse")}</th><th className="p-2">{t("Location / lot")}</th><th className="p-2">{t("On hand")}</th><th className="p-2">{t("Allocated")}</th><th className="p-2">{t("Available")}</th></tr></thead>
              <tbody>
                {(stock.data ?? []).map((item) => <tr key={item.id} className="border-b border-ink/5"><td className="p-2"><strong><bdi dir="ltr">{item.sku}</bdi></strong><div>{item.product_name}</div></td><td className="p-2">{item.warehouse_name}</td><td className="p-2"><bdi dir="ltr">{item.location_name}</bdi><div className="text-xs text-ink-soft">{t("Lot")} <bdi dir="ltr">{item.lot_number || "—"}</bdi>{item.expiry_date ? ` · ${t("Expires")} ${item.expiry_date}` : ""}</div></td><td className="p-2">{item.quantity_each}</td><td className="p-2">{item.allocated_quantity}</td><td className="p-2 font-semibold">{item.available_quantity}</td></tr>)}
                {!stock.data?.length && <tr><td className="p-3 text-ink-soft" colSpan={6}>{t("No stock is currently stored for your account.")}</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <section className="mt-5 grid gap-5 xl:grid-cols-2">
        <OrderList title="Inbound receipts" orders={orders.data?.inbound ?? []} loading={orders.loading} error={orders.error} />
        <OutboundList orders={orders.data?.outbound ?? []} loading={orders.loading} error={orders.error} />
      </section>
    </>
  );
}

function OrderList({ title, orders, loading, error }: { title: string; orders: InboundOrder[]; loading: boolean; error: string | null }) {
  const { t } = useLocale();
  return (
    <section className="rounded-lg border border-ink/10 bg-white p-5">
      <h2 className="font-display text-lg font-bold">{title}</h2>
      {loading ? <p className="py-4 text-sm text-ink-soft">{t("Loading…")}</p> : error ? <p className="py-4 text-sm text-red-700">{error}</p> : (
        <ul className="mt-3 divide-y divide-ink/10">
          {orders.map((order) => <li key={order.id} className="py-3"><div className="font-medium"><bdi dir="ltr">{order.po_reference || t("Receipt")}</bdi> · {t(`status.${order.status}`)}</div><div className="text-sm text-ink-soft">{order.warehouse_name} · {order.lines.reduce((sum, line) => sum + line.quantity_received, 0)} {t("received")}</div></li>)}
          {!orders.length && <li className="py-3 text-sm text-ink-soft">{t("No receipt history.")}</li>}
        </ul>
      )}
    </section>
  );
}

function OutboundList({ orders, loading, error }: { orders: OutboundOrder[]; loading: boolean; error: string | null }) {
  const { t } = useLocale();
  return (
    <section className="rounded-lg border border-ink/10 bg-white p-5">
      <h2 className="font-display text-lg font-bold">{t("Outbound orders")}</h2>
      {loading ? <p className="py-4 text-sm text-ink-soft">{t("Loading…")}</p> : error ? <p className="py-4 text-sm text-red-700">{error}</p> : (
        <ul className="mt-3 divide-y divide-ink/10">
          {orders.map((order) => <li key={order.id} className="py-3"><div className="font-medium"><bdi dir="ltr">{order.customer_reference || order.order_number}</bdi> · {t(`status.${order.status}`)}</div><div className="text-sm text-ink-soft">{order.warehouse_name} · {order.total_quantity} {t("units")}{order.tracking_reference ? <> · {order.carrier ?? t("Carrier")} {t("tracking")} <bdi dir="ltr">{order.tracking_reference}</bdi></> : ""}{order.cod_amount !== null ? ` · ${t("COD")} ${order.cod_amount.toFixed(3)} ${order.cod_currency} (${t(`status.${order.cod_status}`)})` : ""}</div></li>)}
          {!orders.length && <li className="py-3 text-sm text-ink-soft">{t("No outbound history.")}</li>}
        </ul>
      )}
    </section>
  );
}
