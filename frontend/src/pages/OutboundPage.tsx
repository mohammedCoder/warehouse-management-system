import { useEffect, useState, type FormEvent } from "react";

import {
  api,
  apiWithOfflineQueue,
  downloadFile,
  OfflineQueuedError,
  type Customer,
  type OutboundOrder,
  type Product,
  type Warehouse,
} from "../api/client";
import { useAuth } from "../auth/AuthContext";
import Notice from "../components/Notice";
import PageTitle from "../components/PageTitle";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

const fieldClass = "mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2";

export default function OutboundPage() {
  const { user } = useAuth();
  const { t } = useLocale();
  const orders = useApiResource<OutboundOrder[]>("/outbound");
  const warehouses = useApiResource<Warehouse[]>("/warehouses");
  const customers = useApiResource<Customer[]>("/customers");
  const products = useApiResource<Product[]>("/products");
  const [customerId, setCustomerId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [pendingNotice, setPendingNotice] = useState<string | null>(null);
  const [workingOrder, setWorkingOrder] = useState<string | null>(null);
  const [pickRequestIds, setPickRequestIds] = useState<Record<string, string>>({});

  useEffect(() => {
    const refreshAfterSync = () => {
      orders.reload();
      setPendingNotice(null);
    };
    window.addEventListener("wms-offline-action-synced", refreshAfterSync);
    return () => window.removeEventListener("wms-offline-action-synced", refreshAfterSync);
  }, [orders.reload]);

  async function createOrder(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setError(null);
    setSuccess(null);
    setPendingNotice(null);
    try {
      await api<OutboundOrder>("/outbound", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: form.get("warehouse_id"),
          customer_id: form.get("customer_id"),
          customer_reference: form.get("customer_reference") || null,
          ship_to_name: form.get("ship_to_name") || null,
          ship_to_address: form.get("ship_to_address") || null,
          ship_to_country: form.get("ship_to_country") || null,
          cod_amount: form.get("cod_amount") || null,
          cod_currency: form.get("cod_amount") ? form.get("cod_currency") : null,
          priority: form.get("priority"),
          lines: [
            {
              product_id: form.get("product_id"),
              quantity: Number(form.get("quantity")),
            },
          ],
        }),
      });
      formElement.reset();
      setCustomerId("");
      setSuccess(t("Outbound order created. Allocate stock to start fulfillment."));
      orders.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create outbound order");
    }
  }

  async function runAction(order: OutboundOrder, action: "allocate") {
    setWorkingOrder(order.id);
    setError(null);
    setSuccess(null);
    setPendingNotice(null);
    try {
      const updated = await api<OutboundOrder>(`/outbound/${order.id}/${action}`, {
        method: "POST",
      });
      setSuccess(t("Order {{number}} is now {{status}}.", {
        number: updated.order_number,
        status: t(`status.${updated.status}`),
      }));
      orders.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : `Could not ${action} order`);
    } finally {
      setWorkingOrder(null);
    }
  }

  async function scanPick(event: FormEvent<HTMLFormElement>, order: OutboundOrder) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setWorkingOrder(order.id);
    setError(null);
    setSuccess(null);
    const requestId = pickRequestIds[order.id] ?? crypto.randomUUID();
    if (!pickRequestIds[order.id]) {
      setPickRequestIds((current) => ({ ...current, [order.id]: requestId }));
    }
    try {
      const updated = await apiWithOfflineQueue<OutboundOrder>(`/outbound/${order.id}/pick-scan`, {
        method: "POST",
        body: JSON.stringify({
          request_id: requestId,
          location_code: form.get("location_code"),
          product_code: form.get("product_code"),
          lot_number: form.get("lot_number") || null,
          quantity: Number(form.get("quantity")),
        }),
      }, user?.id ?? "");
      setPickRequestIds((current) => ({ ...current, [order.id]: crypto.randomUUID() }));
      formElement.reset();
      setSuccess(t("Scan recorded for {{number}}; order is {{status}}.", {
        number: updated.order_number,
        status: t(`status.${updated.status}`),
      }));
      orders.reload();
    } catch (cause) {
      if (cause instanceof OfflineQueuedError) {
        setPendingNotice(t("offline.queued"));
      } else {
        setError(cause instanceof Error ? cause.message : "Could not confirm scanned pick");
      }
    } finally {
      setWorkingOrder(null);
    }
  }

  async function dispatchOrder(event: FormEvent<HTMLFormElement>, order: OutboundOrder) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setWorkingOrder(order.id);
    setError(null);
    setSuccess(null);
    try {
      const updated = await api<OutboundOrder>(`/outbound/${order.id}/dispatch`, {
        method: "POST",
        body: JSON.stringify({
          carrier: form.get("carrier") || null,
          carrier_service: form.get("carrier_service") || null,
          tracking_reference: form.get("tracking_reference") || null,
        }),
      });
      setSuccess(t("Order {{number}} has shipped.", { number: updated.order_number }));
      orders.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not dispatch order");
    } finally {
      setWorkingOrder(null);
    }
  }

  async function recordDeliveryEvent(event: FormEvent<HTMLFormElement>, order: OutboundOrder) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setWorkingOrder(order.id);
    setError(null);
    setSuccess(null);
    try {
      const result = await api<{ order_status: string; cod_status: string }>(
        `/outbound/${order.id}/delivery-events`,
        {
          method: "POST",
          body: JSON.stringify({
            event_type: form.get("event_type"),
            source_reference: form.get("source_reference"),
            failure_reason: form.get("failure_reason") || null,
            collection_reference: form.get("collection_reference") || null,
          }),
        },
      );
      setSuccess(t("Delivery update recorded. Shipment: {{shipment}}; COD: {{cod}}.", {
        shipment: t(`status.${result.order_status}`),
        cod: t(`status.${result.cod_status}`),
      }));
      orders.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not record delivery update");
    } finally {
      setWorkingOrder(null);
    }
  }

  async function downloadBrokerPack(order: OutboundOrder) {
    setError(null);
    try {
      await downloadFile(
        `/outbound/${order.id}/broker-pack?jurisdiction=${encodeURIComponent(order.ship_to_country ?? "KW")}`,
        `broker-pack-${order.order_number}.xlsx`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not download broker pack");
    }
  }

  const availableProducts = (products.data ?? []).filter(
    (product) => product.customer_id === customerId,
  );

  return (
    <>
      <PageTitle title={t("Outbound fulfillment")} description={t("Reserve by FEFO, confirm picking, then dispatch to deduct stock.")} />
      {error && <Notice>{error}</Notice>}
      {success && <Notice tone="success">{success}</Notice>}
      {pendingNotice && <Notice tone="info">{pendingNotice}</Notice>}
      <section className="rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Create outbound order")}</h2>
        <form className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4" onSubmit={(event) => void createOrder(event)}>
          <label className="text-sm">{t("Warehouse")}<select className={fieldClass} name="warehouse_id" defaultValue="" required>
            <option value="" disabled>{t("Select warehouse")}</option>
            {(warehouses.data ?? []).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Customer")}<select className={fieldClass} name="customer_id" value={customerId} onChange={(event) => setCustomerId(event.target.value)} required>
            <option value="" disabled>{t("Select customer")}</option>
            {(customers.data ?? []).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Product")}<select className={fieldClass} name="product_id" defaultValue="" required>
            <option value="" disabled>{t("Select product")}</option>
            {availableProducts.map((item) => <option key={item.id} value={item.id}>{item.sku} — {item.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Quantity")}<input className={fieldClass} name="quantity" type="number" min="1" defaultValue="1" required /></label>
          <label className="text-sm">{t("Customer reference")}<input className={fieldClass} name="customer_reference" required maxLength={100} /></label>
          <label className="text-sm">{t("Ship-to name")}<input className={fieldClass} name="ship_to_name" required maxLength={200} /></label>
          <label className="text-sm">{t("Ship-to address")}<input className={fieldClass} name="ship_to_address" required maxLength={1000} /></label>
          <label className="text-sm">{t("Ship-to country")}<input className={fieldClass} name="ship_to_country" required maxLength={2} pattern="[A-Z]{2}" placeholder="KW" /></label>
          <label className="text-sm">{t("COD amount (optional)")}<input className={fieldClass} name="cod_amount" type="number" min="0.001" step="0.001" /></label>
          <label className="text-sm">{t("COD currency")}<select className={fieldClass} name="cod_currency" defaultValue="KWD"><option value="KWD">KWD</option><option value="SAR">SAR</option><option value="AED">AED</option><option value="BHD">BHD</option><option value="OMR">OMR</option><option value="QAR">QAR</option></select></label>
          <label className="text-sm">{t("Priority")}<select className={fieldClass} name="priority"><option value="NORMAL">{t("Normal")}</option><option value="HIGH">{t("High")}</option><option value="URGENT">{t("Urgent")}</option></select></label>
          <div className="flex items-end"><button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white" disabled={!warehouses.data?.length || !customers.data?.length || !products.data?.length}>{t("Create order")}</button></div>
        </form>
      </section>
      <section className="mt-5 rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Fulfillment queue")}</h2>
        {orders.loading ? <p className="py-5 text-sm text-ink-soft">{t("Loading outbound orders…")}</p> : orders.error ? <p className="py-5 text-sm text-red-700">{orders.error}</p> : (
          <div className="mt-3 space-y-3">
            {(orders.data ?? []).map((order) => {
              const action =
                order.status === "PENDING" ? "allocate" : null;
              return (
                <article key={order.id} className="rounded border border-ink/10 p-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <div className="font-semibold"><bdi dir="ltr">{order.order_number}</bdi><span className="ms-2 rounded bg-cream px-2 py-1 text-xs">{t(`status.${order.status}`)}</span></div>
                      <p className="mt-1 text-sm text-ink-soft">{order.customer_name} · {order.warehouse_name} · {t(`status.${order.priority}`)} {t("priority")}{order.cod_amount !== null ? ` · ${t("COD")} ${order.cod_amount.toFixed(3)} ${order.cod_currency} (${t(`status.${order.cod_status}`)})` : ""}</p>
                    </div>
                    {action && <button className="rounded border border-ink/20 px-3 py-2 text-sm font-medium disabled:opacity-50" onClick={() => void runAction(order, action)} disabled={workingOrder === order.id}>{workingOrder === order.id ? t("Working…") : t("Allocate stock")}</button>}
                  </div>
                  <div className="mt-3 grid gap-2 text-sm md:grid-cols-2">
                    {order.lines.map((line) => <div key={line.id} className="rounded bg-cream/70 px-3 py-2"><bdi dir="ltr">{line.sku}</bdi> — {line.product_name}<span className="float-end">{line.quantity_picked} / {line.quantity} {t("picked")}</span><div className="mt-1 text-xs text-ink-soft">{line.allocations.map((allocation) => `${allocation.location_code ?? t("No bin")} · ${t("Lot")} ${allocation.lot_number || "—"} · ${allocation.quantity_picked}/${allocation.quantity_allocated}`).join(" | ")}</div></div>)}
                  </div>
                  {order.status === "PICKING" && <form className="mt-3 grid gap-2 rounded bg-cream/50 p-3 sm:grid-cols-5" onSubmit={(event) => void scanPick(event, order)}>
                    <label className="text-xs">{t("Scanned location")}<input className={fieldClass} name="location_code" required /></label>
                    <label className="text-xs">{t("Scanned SKU / barcode")}<input className={fieldClass} name="product_code" required /></label>
                    <label className="text-xs">{t("Lot / batch")}<input className={fieldClass} name="lot_number" /></label>
                    <label className="text-xs">{t("Quantity")}<input className={fieldClass} name="quantity" type="number" min="1" defaultValue="1" required /></label>
                    <div className="flex items-end"><button className="w-full rounded bg-ink px-3 py-2 text-sm font-medium text-white disabled:opacity-50" disabled={workingOrder === order.id}>{workingOrder === order.id ? t("Saving…") : t("Confirm scan")}</button></div>
                  </form>}
                  {order.status === "READY" && <form className="mt-3 grid gap-2 sm:grid-cols-4" onSubmit={(event) => void dispatchOrder(event, order)}>
                    <label className="text-xs">{t("Carrier")}<input className={fieldClass} name="carrier" defaultValue={order.carrier ?? ""} maxLength={100} /></label>
                    <label className="text-xs">{t("Service")}<input className={fieldClass} name="carrier_service" defaultValue={order.carrier_service ?? ""} maxLength={100} /></label>
                    <label className="text-xs">{t("Tracking reference")}<input className={fieldClass} name="tracking_reference" defaultValue={order.tracking_reference ?? ""} maxLength={150} /></label>
                    <div className="flex items-end"><button className="w-full rounded bg-ink px-3 py-2 text-sm font-medium text-white disabled:opacity-50" disabled={workingOrder === order.id}>{workingOrder === order.id ? t("Dispatching…") : t("Dispatch order")}</button></div>
                  </form>}
                  {order.status === "SHIPPED" && <p className="mt-3 text-sm text-ink-soft">{t("Shipment")}: {order.carrier ?? t("Carrier not recorded")}{order.carrier_service ? ` · ${order.carrier_service}` : ""}{order.tracking_reference && <> · {t("Tracking")} <bdi dir="ltr">{order.tracking_reference}</bdi></>}</p>}
                  {["SHIPPED", "DELIVERED"].includes(order.status) && <button type="button" className="mt-3 rounded border border-ink/20 px-3 py-2 text-sm" onClick={() => void downloadBrokerPack(order)}>{t("Download broker review pack")}</button>}
                  {["SHIPPED", "DELIVERED"].includes(order.status) && <form className="mt-3 grid gap-2 rounded bg-cream/50 p-3 sm:grid-cols-5" onSubmit={(event) => void recordDeliveryEvent(event, order)}>
                    <label className="text-xs">{t("Delivery outcome")}<select className={fieldClass} name="event_type" defaultValue="ATTEMPT">
                      <option value="ATTEMPT">{t("Delivery attempt")}</option><option value="FAILED">{t("Failed delivery")}</option><option value="DELIVERED">{t("status.DELIVERED")}</option>
                      {order.cod_amount !== null && order.cod_status === "UNCOLLECTED" && <option value="COD_COLLECTED">{t("COD collected")}</option>}
                      {order.cod_amount !== null && order.cod_status === "COLLECTED" && <option value="COD_SETTLED">{t("COD settled")}</option>}
                    </select></label>
                    <label className="text-xs">{t("Carrier event reference")}<input className={fieldClass} name="source_reference" required maxLength={120} /></label>
                    <label className="text-xs">{t("Failure reason")}<input className={fieldClass} name="failure_reason" maxLength={500} /></label>
                    <label className="text-xs">{t("Collection / settlement reference")}<input className={fieldClass} name="collection_reference" maxLength={120} /></label>
                    <div className="flex items-end"><button className="w-full rounded border border-ink/20 px-3 py-2 text-sm font-medium disabled:opacity-50" disabled={workingOrder === order.id}>{workingOrder === order.id ? t("Saving…") : t("Record update")}</button></div>
                  </form>}
                </article>
              );
            })}
            {!orders.data?.length && <p className="py-3 text-sm text-ink-soft">{t("No outbound orders yet.")}</p>}
          </div>
        )}
      </section>
    </>
  );
}
