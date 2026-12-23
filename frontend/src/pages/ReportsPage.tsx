import PageTitle from "../components/PageTitle";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

interface InventoryReport {
  customers: {
    customer_id: string;
    customer_name: string;
    product_count: number;
    on_hand: number;
    available: number;
  }[];
}

export default function ReportsPage() {
  const { t } = useLocale();
  const { data, loading, error } = useApiResource<InventoryReport>("/reports/inventory");
  return (
    <>
      <PageTitle title={t("Operational reports")} description={t("Customer stock position calculated from the live inventory ledger.")} />
      <section className="rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Inventory by customer")}</h2>
        {loading ? <p className="py-5 text-sm text-ink-soft">{t("Preparing report…")}</p> : error ? <p className="py-5 text-sm text-red-700">{error}</p> : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-start text-sm">
              <thead><tr className="border-b border-ink/10 text-ink-soft"><th className="p-2">{t("Customer")}</th><th className="p-2">{t("Products")}</th><th className="p-2">{t("On hand")}</th><th className="p-2">{t("Available")}</th><th className="p-2">{t("Allocated")}</th></tr></thead>
              <tbody>
                {(data?.customers ?? []).map((customer) => <tr key={customer.customer_id} className="border-b border-ink/5"><td className="p-2 font-semibold">{customer.customer_name}</td><td className="p-2">{customer.product_count}</td><td className="p-2">{customer.on_hand.toLocaleString()}</td><td className="p-2">{customer.available.toLocaleString()}</td><td className="p-2">{(customer.on_hand - customer.available).toLocaleString()}</td></tr>)}
                {!data?.customers.length && <tr><td className="p-3 text-ink-soft" colSpan={5}>{t("There is no inventory to report yet.")}</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
