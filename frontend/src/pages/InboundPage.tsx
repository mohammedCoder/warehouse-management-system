import { useEffect, useState, type FormEvent } from "react";

import {
  api,
  apiWithOfflineQueue,
  downloadFile,
  OfflineQueuedError,
  type Customer,
  type InboundOrder,
  type Location,
  type Product,
  type Warehouse,
} from "../api/client";
import { useAuth } from "../auth/AuthContext";
import Notice from "../components/Notice";
import PageTitle from "../components/PageTitle";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

const fieldClass = "mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2";

export default function InboundPage() {
  const { user } = useAuth();
  const { t } = useLocale();
  const orders = useApiResource<InboundOrder[]>("/inbound");
  const warehouses = useApiResource<Warehouse[]>("/warehouses");
  const customers = useApiResource<Customer[]>("/customers");
  const products = useApiResource<Product[]>("/products");
  const locations = useApiResource<Location[]>("/locations");
  const [customerId, setCustomerId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [pendingNotice, setPendingNotice] = useState<string | null>(null);
  const [workingOrder, setWorkingOrder] = useState<string | null>(null);
  const [receiptRequestIds, setReceiptRequestIds] = useState<Record<string, string>>({});
  const [asnFile, setAsnFile] = useState<File | null>(null);
  const [asnPreview, setAsnPreview] = useState<{
    valid: boolean;
    total_rows: number;
    preview: { customer_code: string; warehouse_code: string; asn_reference: string; line_count: number; expected_units: number }[];
    errors: { row: number; message: string }[];
  } | null>(null);
  const [importingAsn, setImportingAsn] = useState(false);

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
    try {
      await api<InboundOrder>("/asns", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: form.get("warehouse_id"),
          customer_id: form.get("customer_id"),
          po_reference: form.get("po_reference") || null,
          asn_reference: form.get("asn_reference"),
          sender_name: form.get("sender_name") || null,
          expected_arrival: form.get("expected_arrival") || null,
          transport_reference: form.get("transport_reference") || null,
          expected_date: form.get("expected_date") || null,
          lines: [
            {
              product_id: form.get("product_id"),
              quantity_ordered: Number(form.get("quantity")),
              unit_of_measure: "EA",
              location_id: form.get("location_id") || null,
              lot_number: form.get("lot_number") || "",
              expiry_date: form.get("expiry_date") || null,
            },
          ],
        }),
      });
      formElement.reset();
      setCustomerId("");
      setSuccess(t("ASN submitted. Receive and reconcile the shipment when it arrives."));
      orders.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create inbound order");
    }
  }

  async function previewAsnImport() {
    if (!asnFile) return;
    setError(null);
    setSuccess(null);
    setAsnPreview(null);
    const body = new FormData();
    body.set("file", asnFile);
    try {
      const result = await api<NonNullable<typeof asnPreview>>("/asns/import/preview", {
        method: "POST",
        body,
      });
      setAsnPreview(result);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not preview ASN import");
    }
  }

  async function commitAsnImport() {
    if (!asnFile || !asnPreview?.valid) return;
    setImportingAsn(true);
    setError(null);
    setSuccess(null);
    const body = new FormData();
    body.set("file", asnFile);
    try {
      const result = await api<{ created_count: number; total_rows: number }>("/asns/import", {
        method: "POST",
        body,
      });
      setSuccess(t("Imported {{count}} ASNs from {{rows}} lines.", {
        count: result.created_count,
        rows: result.total_rows,
      }));
      setAsnFile(null);
      setAsnPreview(null);
      orders.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not import ASNs");
    } finally {
      setImportingAsn(false);
    }
  }

  async function resolveException(order: InboundOrder, exceptionId: string, disposition: "QUARANTINE" | "REJECT" | "CLIENT_REVIEW") {
    const reason = window.prompt(`Reason for ${disposition.toLowerCase()} disposition:`);
    if (!reason?.trim()) return;
    setWorkingOrder(order.id);
    setError(null);
    try {
      await api(`/inbound/${order.id}/exceptions/${exceptionId}/resolve`, {
        method: "POST",
        body: JSON.stringify({ disposition, reason: reason.trim() }),
      });
      setSuccess(t("Receiving exception updated: {{status}}.", { status: t(`disposition.${disposition}`) }));
      orders.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not resolve receiving exception");
    } finally {
      setWorkingOrder(null);
    }
  }

  async function receiveOrder(order: InboundOrder) {
    setWorkingOrder(order.id);
    setError(null);
    setSuccess(null);
    setPendingNotice(null);
    try {
      const lines = order.lines
        .filter((line) => line.quantity_received < line.quantity_ordered)
        .map((line) => ({
          line_id: line.id,
          quantity: line.quantity_ordered - line.quantity_received,
          location_id: line.location_id,
        }));
      if (!lines.length) throw new Error("This order has no remaining units to receive.");
      const requestId = receiptRequestIds[order.id] ?? crypto.randomUUID();
      if (!receiptRequestIds[order.id]) {
        setReceiptRequestIds((current) => ({ ...current, [order.id]: requestId }));
      }
      await apiWithOfflineQueue<InboundOrder>(`/inbound/${order.id}/receive`, {
        method: "POST",
        body: JSON.stringify({ request_id: requestId, lines }),
      }, user?.id ?? "");
      setReceiptRequestIds((current) => ({ ...current, [order.id]: crypto.randomUUID() }));
      setSuccess(t("Received {{reference}}. Inventory has been updated.", {
        reference: order.po_reference || t("Inbound order"),
      }));
      orders.reload();
    } catch (cause) {
      if (cause instanceof OfflineQueuedError) {
        setPendingNotice(t("offline.queued"));
      } else {
        setError(cause instanceof Error ? cause.message : "Could not receive order");
      }
    } finally {
      setWorkingOrder(null);
    }
  }

  const availableProducts = (products.data ?? []).filter(
    (product) => product.customer_id === customerId,
  );

  return (
    <>
      <PageTitle title={t("Inbound receiving")} description={t("Submit advance shipment notices, receive expected goods, and review discrepancies.")} />
      {error && <Notice>{error}</Notice>}
      {success && <Notice tone="success">{success}</Notice>}
      {pendingNotice && <Notice tone="info">{pendingNotice}</Notice>}
      <section className="rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Submit an advance shipment notice")}</h2>
        <form className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4" onSubmit={(event) => void createOrder(event)}>
          <label className="text-sm">{t("Warehouse")}<select className={fieldClass} name="warehouse_id" defaultValue="" required>
            <option value="" disabled>{t("Select warehouse")}</option>
            {(warehouses.data ?? []).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Customer")}<select className={fieldClass} name="customer_id" value={customerId} onChange={(event) => setCustomerId(event.target.value)} required>
            <option value="" disabled>{t("Select customer")}</option>
            {(customers.data ?? []).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Purchase order / reference")}<input className={fieldClass} name="po_reference" maxLength={100} /></label>
          <label className="text-sm">{t("ASN reference")}<input className={fieldClass} name="asn_reference" maxLength={100} required /></label>
          <label className="text-sm">{t("Sender / supplier")}<input className={fieldClass} name="sender_name" maxLength={200} /></label>
          <label className="text-sm">{t("Expected arrival")}<input className={fieldClass} name="expected_arrival" type="datetime-local" /></label>
          <label className="text-sm">{t("Carrier / transport reference")}<input className={fieldClass} name="transport_reference" maxLength={100} /></label>
          <label className="text-sm">{t("Product")}<select className={fieldClass} name="product_id" defaultValue="" required>
            <option value="" disabled>{t("Select product")}</option>
            {availableProducts.map((item) => <option key={item.id} value={item.id}>{item.sku} — {item.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Quantity")}<input className={fieldClass} name="quantity" type="number" min="1" defaultValue="1" required /></label>
          <label className="text-sm">{t("Put-away location")}<select className={fieldClass} name="location_id" defaultValue="" required>
            <option value="" disabled>{t("Select location")}</option>
            {(locations.data ?? []).map((item) => <option key={item.id} value={item.id}>{item.warehouse_name} / {item.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Lot / batch")}<input className={fieldClass} name="lot_number" maxLength={100} /></label>
          <label className="text-sm">{t("Expiry date")}<input className={fieldClass} name="expiry_date" type="date" /></label>
          <div className="flex items-end"><button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white" disabled={!warehouses.data?.length || !customers.data?.length || !products.data?.length || !locations.data?.length}>{t("Submit ASN")}</button></div>
        </form>
      </section>
      <section className="mt-5 rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Import ASN lines from CSV")}</h2>
        <p className="mt-1 text-sm text-ink-soft">{t("Each row is one ASN product/lot line. Preview validates the entire file before import.")}</p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <button type="button" className="rounded border border-ink/20 px-3 py-2 text-sm" onClick={() => void downloadFile("/asns/import-template", "wms-asn-import-template.csv")}>{t("Download template")}</button>
          <input type="file" accept=".csv,text/csv" onChange={(event) => { setAsnFile(event.target.files?.[0] ?? null); setAsnPreview(null); }} />
          <button type="button" className="rounded bg-ink px-3 py-2 text-sm text-white disabled:opacity-50" onClick={() => void previewAsnImport()} disabled={!asnFile}>{t("Preview")}</button>
          {asnPreview?.valid && <button type="button" className="rounded bg-green-800 px-3 py-2 text-sm text-white disabled:opacity-50" onClick={() => void commitAsnImport()} disabled={importingAsn}>{importingAsn ? t("Importing…") : t("Import validated ASNs")}</button>}
        </div>
        {asnPreview && <div className="mt-3 rounded bg-cream/70 p-3 text-sm">
          <p>{asnPreview.valid ? t("Valid") : t("Needs correction")} · {asnPreview.total_rows} {t("row(s)")} · {asnPreview.preview.length} {t("ASN(s) previewed")}</p>
          {asnPreview.preview.map((item) => <p key={`${item.customer_code}-${item.asn_reference}`} className="mt-1">{item.asn_reference} · {item.customer_code} · {item.warehouse_code} · {item.line_count} lines / {item.expected_units} units</p>)}
          {asnPreview.errors.map((item, index) => <p key={`${item.row}-${index}`} className="text-red-700">{t("Row {{row}}", { row: item.row })}: {item.message}</p>)}
        </div>}
      </section>
      <section className="mt-5 rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Receiving queue")}</h2>
        {orders.loading ? <p className="py-5 text-sm text-ink-soft">{t("Loading inbound orders…")}</p> : orders.error ? <p className="py-5 text-sm text-red-700">{orders.error}</p> : (
          <div className="mt-3 space-y-3">
            {(orders.data ?? []).map((order) => (
              <article key={order.id} className="rounded border border-ink/10 p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="font-semibold"><bdi dir="ltr">{order.asn_reference || order.po_reference || t("Inbound order")}</bdi> <span className="ms-2 rounded bg-cream px-2 py-1 text-xs">{t(`status.${order.status}`)}</span></div>
                    <p className="mt-1 text-sm text-ink-soft">{order.customer_name} · {order.warehouse_name}{order.sender_name ? ` · ${t("from")} ${order.sender_name}` : ""}{order.expected_arrival ? ` · ${t("ETA")} ${order.expected_arrival}` : ""}</p>
                  </div>
                  {order.status !== "RECEIVED" && (
                    <button className="rounded border border-ink/20 px-3 py-2 text-sm font-medium disabled:opacity-50" onClick={() => void receiveOrder(order)} disabled={workingOrder === order.id}>
                      {workingOrder === order.id ? t("Receiving…") : t("Receive remaining units")}
                    </button>
                  )}
                </div>
                <div className="mt-3 grid gap-2 text-sm md:grid-cols-2">
                  {order.lines.map((line) => <div key={line.id} className="rounded bg-cream/70 px-3 py-2"><bdi dir="ltr">{line.sku}</bdi> — {line.product_name}<span className="float-end">{line.quantity_received} / {line.quantity_ordered} {line.unit_of_measure}</span><div className="text-xs text-ink-soft">{line.location_name || t("No location")} · {t("Lot")} <bdi dir="ltr">{line.lot_number || "—"}</bdi> · {t(`status.${line.status}`)}</div></div>)}
                </div>
                {order.exceptions.length > 0 && <div className="mt-3 rounded border border-amber-300 bg-amber-50 p-3">
                  <h3 className="text-sm font-semibold">{t("Receiving exceptions")}</h3>
                  {order.exceptions.map((exception) => <div key={exception.id} className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm">
                    <span>{t(`exception.${exception.exception_type}`)}: {exception.actual_quantity} ({t("expected")} {exception.expected_quantity}) · {t(`disposition.${exception.disposition}`)}{exception.reason ? ` · ${exception.reason}` : ""}</span>
                    {exception.disposition === "PENDING" && <div className="flex gap-2">
                      <button className="underline" disabled={workingOrder === order.id} onClick={() => void resolveException(order, exception.id, "QUARANTINE")}>{t("Quarantine")}</button>
                      <button className="underline" disabled={workingOrder === order.id} onClick={() => void resolveException(order, exception.id, "REJECT")}>{t("Reject")}</button>
                      <button className="underline" disabled={workingOrder === order.id} onClick={() => void resolveException(order, exception.id, "CLIENT_REVIEW")}>{t("Ask client")}</button>
                    </div>}
                  </div>)}
                </div>}
              </article>
            ))}
            {!orders.data?.length && <p className="py-3 text-sm text-ink-soft">{t("No inbound orders yet.")}</p>}
          </div>
        )}
      </section>
    </>
  );
}
