import { Link } from "react-router-dom";

import PageTitle from "../components/PageTitle";
import Notice from "../components/Notice";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

interface DashboardSummary {
  warehouses: number;
  customers: number;
  products: number;
  total_units: number;
  available_units: number;
  allocated_units: number;
  inbound_open: number;
  outbound_open: number;
}

const cards: { key: keyof DashboardSummary; label: string; format?: (value: number) => string }[] = [
  { key: "total_units", label: "Units on hand", format: (value) => value.toLocaleString() },
  { key: "available_units", label: "Available to promise", format: (value) => value.toLocaleString() },
  { key: "inbound_open", label: "Open receipts" },
  { key: "outbound_open", label: "Open outbound orders" },
  { key: "warehouses", label: "Active warehouses" },
  { key: "customers", label: "Active customers" },
  { key: "products", label: "Active products" },
  { key: "allocated_units", label: "Allocated units", format: (value) => value.toLocaleString() },
];

export default function DashboardPage() {
  const { data, loading, error, reload } = useApiResource<DashboardSummary>("/dashboard/kpi");
  const { t } = useLocale();

  return (
    <>
      <PageTitle
        title={t("Operations overview")}
        description={t("Live warehouse balances and open work, updated from your inventory ledger.")}
        actions={
          <div className="flex flex-wrap gap-2">
            <Link to="/inbound" className="rounded bg-ink px-4 py-2 text-sm font-medium text-white">
              {t("Receive stock")}
            </Link>
            <Link to="/outbound" className="rounded border border-ink/20 bg-white px-4 py-2 text-sm font-medium">
              {t("Create dispatch")}
            </Link>
          </div>
        }
      />
      {error && (
        <Notice>
          {error}
          <button type="button" className="ms-3 underline" onClick={reload}>{t("Retry")}</button>
        </Notice>
      )}
      {!loading && data && (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {cards.map(({ key, label, format }) => (
            <article key={key} className="rounded-lg border border-ink/10 bg-white p-5 shadow-sm">
              <p className="text-sm text-ink-soft">{t(label)}</p>
              <p className="mt-2 text-3xl font-display font-bold">
                {format ? format(data[key]) : data[key]}
              </p>
            </article>
          ))}
        </div>
      )}
      {loading && <p className="text-sm text-ink-soft">{t("Loading live operations data…")}</p>}
      <section className="mt-8 rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Start a workflow")}</h2>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[
            ["/warehouses", "Set up storage", "Add warehouses and bin locations."],
            ["/customers", "Add a customer", "Create a storer and portal account."],
            ["/products", "Register products", "Set customer SKU and tracking rules."],
            ["/inventory", "Review stock", "Search balances and make controlled adjustments."],
          ].map(([to, label, description]) => (
            <Link key={to} to={to} className="rounded border border-ink/10 p-4 hover:border-ink/40">
              <span className="font-semibold">{t(label)}</span>
              <p className="mt-1 text-sm text-ink-soft">{t(description)}</p>
            </Link>
          ))}
        </div>
      </section>
    </>
  );
}
