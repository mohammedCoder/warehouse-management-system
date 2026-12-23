import { useState, type FormEvent } from "react";

import {
  api,
  downloadFile,
  type InventoryRow,
  type Location,
  type Product,
  type Warehouse,
} from "../api/client";
import { useAuth } from "../auth/AuthContext";
import CsvImportPanel from "../components/CsvImportPanel";
import Notice from "../components/Notice";
import PageTitle from "../components/PageTitle";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

const fieldClass = "mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2";

export default function InventoryPage() {
  const { user } = useAuth();
  const { t } = useLocale();
  const [search, setSearch] = useState("");
  const [searchValue, setSearchValue] = useState("");
  const query = search ? `?product_search=${encodeURIComponent(search)}` : "";
  const inventory = useApiResource<InventoryRow[]>(`/inventory${query}`);
  const warehouses = useApiResource<Warehouse[]>("/warehouses");
  const products = useApiResource<Product[]>("/products");
  const locations = useApiResource<Location[]>("/locations");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  async function exportInventory(fileFormat: "xlsx" | "pdf") {
    setError(null);
    const params = new URLSearchParams({ file_format: fileFormat });
    if (search) params.set("product_search", search);
    try {
      await downloadFile(
        `/inventory/export?${params.toString()}`,
        `wms-inventory.${fileFormat}`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not export inventory.");
    }
  }

  async function adjust(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setError(null);
    setSuccess(null);
    try {
      await api("/inventory/adjustments", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: form.get("warehouse_id"),
          product_id: form.get("product_id"),
          location_id: form.get("location_id"),
          quantity_change: Number(form.get("quantity_change")),
          lot_number: form.get("lot_number") || "",
          reason: form.get("reason"),
          notes: form.get("notes") || null,
        }),
      });
      formElement.reset();
      setSuccess(t("Stock adjustment saved to the inventory movement ledger."));
      inventory.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not adjust inventory");
    }
  }

  return (
    <>
      <PageTitle title={t("Inventory")} description={t("Customer-owned stock by warehouse, bin, lot, and allocation status.")} />
      {error && <Notice>{error}</Notice>}
      {success && <Notice tone="success">{success}</Notice>}
      <section className="rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Make a controlled adjustment")}</h2>
        <form className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4" onSubmit={(event) => void adjust(event)}>
          <label className="text-sm">{t("Warehouse")}<select className={fieldClass} name="warehouse_id" defaultValue="" required>
            <option value="" disabled>{t("Select warehouse")}</option>
            {(warehouses.data ?? []).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Product")}<select className={fieldClass} name="product_id" defaultValue="" required>
            <option value="" disabled>{t("Select product")}</option>
            {(products.data ?? []).map((item) => <option key={item.id} value={item.id}>{item.sku} — {item.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Storage location")}<select className={fieldClass} name="location_id" defaultValue="" required>
            <option value="" disabled>{t("Select location")}</option>
            {(locations.data ?? []).map((item) => <option key={item.id} value={item.id}>{item.warehouse_name} / {item.name}</option>)}
          </select></label>
          <label className="text-sm">{t("Quantity change (+ or −)")}<input className={fieldClass} name="quantity_change" type="number" step="1" required /></label>
          <label className="text-sm">{t("Lot / batch")}<input className={fieldClass} name="lot_number" maxLength={100} /></label>
          <label className="text-sm">{t("Reason")}<select className={fieldClass} name="reason"><option value="CORRECTION">{t("Correction")}</option><option value="DAMAGE">{t("Damage")}</option><option value="THEFT">{t("Theft")}</option><option value="RETURN">{t("Return")}</option><option value="OTHER">{t("Other")}</option></select></label>
          <label className="text-sm">{t("Notes")}<input className={fieldClass} name="notes" /></label>
          <div className="flex items-end"><button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white">{t("Save adjustment")}</button></div>
        </form>
      </section>

      {user?.role === "admin" && (
        <CsvImportPanel kind="inventory" onImported={inventory.reload} />
      )}

      <section className="mt-5 rounded-lg border border-ink/10 bg-white p-5">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div><h2 className="font-display text-lg font-bold">{t("Stock on hand")}</h2><p className="text-sm text-ink-soft">{t("Negative adjustments cannot consume units reserved for outbound orders.")}</p></div>
          <div className="flex flex-wrap gap-2">
            <form className="flex gap-2" onSubmit={(event) => { event.preventDefault(); setSearch(searchValue.trim()); }}>
              <input className="rounded border border-ink/20 px-3 py-2 text-sm" placeholder={t("Search SKU or product")} value={searchValue} onChange={(event) => setSearchValue(event.target.value)} />
              <button className="rounded border border-ink/20 px-3 py-2 text-sm">{t("Search")}</button>
            </form>
            <button type="button" className="rounded border border-ink/20 px-3 py-2 text-sm" onClick={() => void exportInventory("xlsx")}>{t("Download Excel")}</button>
            <button type="button" className="rounded border border-ink/20 px-3 py-2 text-sm" onClick={() => void exportInventory("pdf")}>{t("Download PDF")}</button>
          </div>
        </div>
        {inventory.loading ? <p className="py-5 text-sm text-ink-soft">{t("Loading inventory…")}</p> : inventory.error ? <p className="py-5 text-sm text-red-700">{inventory.error}</p> : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-start text-sm">
              <thead><tr className="border-b border-ink/10 text-ink-soft"><th className="p-2">{t("Customer / SKU")}</th><th className="p-2">{t("Warehouse / bin")}</th><th className="p-2">{t("Lot / expiry")}</th><th className="p-2">{t("On hand")}</th><th className="p-2">{t("Allocated")}</th><th className="p-2">{t("Available")}</th></tr></thead>
              <tbody>
                {(inventory.data ?? []).map((item) => <tr key={item.id} className="border-b border-ink/5"><td className="p-2"><div className="font-semibold"><bdi dir="ltr">{item.sku}</bdi> · {item.product_name}</div><div className="text-xs text-ink-soft">{item.customer_name}</div></td><td className="p-2">{item.warehouse_name}<div className="text-xs text-ink-soft"><bdi dir="ltr">{item.location_name}</bdi></div></td><td className="p-2"><bdi dir="ltr">{item.lot_number || "—"}</bdi><div className="text-xs text-ink-soft">{item.expiry_date || t("No expiry")}</div></td><td className="p-2">{item.quantity_each.toLocaleString()}</td><td className="p-2">{item.allocated_quantity.toLocaleString()}</td><td className="p-2 font-semibold">{item.available_quantity.toLocaleString()}</td></tr>)}
                {!inventory.data?.length && <tr><td className="p-3 text-ink-soft" colSpan={6}>{t("No stock matches this search.")}</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
