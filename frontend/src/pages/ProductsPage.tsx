import { useState, type FormEvent } from "react";

import { api, downloadFile, type Customer, type Product } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import CsvImportPanel from "../components/CsvImportPanel";
import Notice from "../components/Notice";
import PageTitle from "../components/PageTitle";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

const fieldClass = "mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2";

export default function ProductsPage() {
  const { user } = useAuth();
  const { t } = useLocale();
  const products = useApiResource<Product[]>("/products");
  const customers = useApiResource<Customer[]>("/customers");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  async function exportProducts(fileFormat: "xlsx" | "pdf") {
    setError(null);
    try {
      await downloadFile(
        `/products/export?file_format=${fileFormat}`,
        `wms-products.${fileFormat}`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not export products.");
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setError(null);
    setSuccess(null);
    try {
      await api<Product>("/products", {
        method: "POST",
        body: JSON.stringify({
          customer_id: form.get("customer_id"),
          sku: form.get("sku"),
          upc: form.get("upc") || null,
          ean13: form.get("ean13") || null,
          name: form.get("name"),
          description: form.get("description") || null,
          country_of_origin: form.get("country_of_origin") || null,
          tracks_lot: form.get("tracks_lot") === "on",
          tracks_expiry: form.get("tracks_expiry") === "on",
        }),
      });
      formElement.reset();
      setSuccess(t("Product created."));
      products.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create product");
    }
  }

  return (
    <>
      <PageTitle title={t("Product catalog")} description={t("Customer-owned SKUs and traceability requirements.")} />
      {error && <Notice>{error}</Notice>}
      {success && <Notice tone="success">{success}</Notice>}
      <section className="rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Add product")}</h2>
        <form className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4" onSubmit={(event) => void submit(event)}>
          <label className="text-sm">{t("Customer")}
            <select className={fieldClass} name="customer_id" defaultValue="" required>
              <option value="" disabled>{t("Select customer")}</option>
              {(customers.data ?? []).map((customer) => <option key={customer.id} value={customer.id}>{customer.name}</option>)}
            </select>
          </label>
          <label className="text-sm">SKU<input className={fieldClass} name="sku" required maxLength={50} /></label>
          <label className="text-sm">UPC<input className={fieldClass} name="upc" maxLength={30} inputMode="numeric" /></label>
          <label className="text-sm">EAN-13<input className={fieldClass} name="ean13" maxLength={30} inputMode="numeric" /></label>
          <label className="text-sm">{t("Product name")}<input className={fieldClass} name="name" required maxLength={200} /></label>
          <label className="text-sm">{t("Country of origin")}<input className={fieldClass} name="country_of_origin" maxLength={2} pattern="[A-Z]{2}" placeholder="KW" /></label>
          <label className="text-sm">{t("Description")}<input className={fieldClass} name="description" /></label>
          <div className="flex flex-wrap gap-5 text-sm md:col-span-2">
            <label className="flex items-center gap-2"><input name="tracks_lot" type="checkbox" defaultChecked /> {t("Track lot")}</label>
            <label className="flex items-center gap-2"><input name="tracks_expiry" type="checkbox" /> {t("Track expiry")}</label>
          </div>
          <div className="flex items-end"><button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white" disabled={!customers.data?.length}>{t("Create product")}</button></div>
        </form>
        {customers.error && <p className="mt-3 text-sm text-red-700">{customers.error}</p>}
      </section>

      {user?.role === "admin" && (
        <CsvImportPanel kind="products" onImported={products.reload} />
      )}

      <section className="mt-5 rounded-lg border border-ink/10 bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-display text-lg font-bold">{t("Active products")}</h2>
          <div className="flex gap-2">
            <button type="button" className="rounded border border-ink/20 px-3 py-2 text-sm" onClick={() => void exportProducts("xlsx")}>{t("Download Excel")}</button>
            <button type="button" className="rounded border border-ink/20 px-3 py-2 text-sm" onClick={() => void exportProducts("pdf")}>{t("Download PDF")}</button>
          </div>
        </div>
        {products.loading ? <p className="py-5 text-sm text-ink-soft">{t("Loading products…")}</p> : products.error ? <p className="py-5 text-sm text-red-700">{products.error}</p> : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-start text-sm">
              <thead><tr className="border-b border-ink/10 text-ink-soft"><th className="p-2">SKU</th><th className="p-2">{t("Product")}</th><th className="p-2">{t("Customer")}</th><th className="p-2">{t("Origin / tracking")}</th></tr></thead>
              <tbody>
                {(products.data ?? []).map((product) => (
                  <tr key={product.id} className="border-b border-ink/5">
                    <td className="p-2"><div className="font-semibold">{product.sku}</div>{(product.upc || product.ean13) && <div className="text-xs text-ink-soft">{[product.upc && `UPC ${product.upc}`, product.ean13 && `EAN ${product.ean13}`].filter(Boolean).join(" · ")}</div>}</td>
                    <td className="p-2">{product.name}</td>
                    <td className="p-2">{product.customer_name}</td>
                    <td className="p-2 text-ink-soft"><bdi dir="ltr">{product.country_of_origin ?? t("Origin not set")}</bdi> · {[product.tracks_lot && t("Lot / batch"), product.tracks_expiry && t("Expiry")].filter(Boolean).join(" · ") || t("Standard")}</td>
                  </tr>
                ))}
                {!products.data?.length && <tr><td className="p-3 text-ink-soft" colSpan={4}>{t("No products have been created.")}</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
