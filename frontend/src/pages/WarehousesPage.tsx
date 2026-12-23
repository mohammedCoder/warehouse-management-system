import { useState, type FormEvent } from "react";

import { api, downloadFile, type Location, type Warehouse } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import Notice from "../components/Notice";
import PageTitle from "../components/PageTitle";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

const fieldClass = "mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2";

interface LocationRangePayload {
  warehouse_code: string;
  aisle_start: string;
  aisle_end: string;
  bay_start: number;
  bay_end: number;
  level_start: number;
  level_end: number;
  pallet_start: number;
  pallet_end: number;
}

interface LocationRangePreview {
  warehouse_code: string;
  total_count: number;
  create_count: number;
  existing_count: number;
  sample_codes: string[];
}

export default function WarehousesPage() {
  const { user } = useAuth();
  const { t, formatNumber } = useLocale();
  const warehouses = useApiResource<Warehouse[]>("/warehouses");
  const locations = useApiResource<Location[]>("/locations");
  const [selectedWarehouse, setSelectedWarehouse] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [locationPreview, setLocationPreview] = useState<LocationRangePreview | null>(null);
  const [rangePayload, setRangePayload] = useState<LocationRangePayload | null>(null);
  const [rangeBusy, setRangeBusy] = useState(false);

  async function printLocationLabels(warehouse: Warehouse) {
    setError(null);
    try {
      await downloadFile(
        `/locations/labels?warehouse_id=${encodeURIComponent(warehouse.id)}`,
        `${warehouse.code.toLowerCase()}-location-labels.pdf`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create location labels.");
    }
  }

  async function createWarehouse(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setError(null);
    setSuccess(null);
    try {
      await api<Warehouse>("/warehouses", {
        method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          code: form.get("code"),
          slug: form.get("slug"),
          address: form.get("address") || null,
          country_code: form.get("country_code"),
          time_zone: form.get("time_zone") || "Asia/Kuwait",
        }),
      });
      formElement.reset();
      setSuccess(t("Warehouse created."));
      warehouses.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create warehouse");
    }
  }

  function readLocationRange(form: FormData): LocationRangePayload {
    return {
      warehouse_code: String(form.get("warehouse_code")),
      aisle_start: String(form.get("aisle_start")),
      aisle_end: String(form.get("aisle_end")),
      bay_start: Number(form.get("bay_start")),
      bay_end: Number(form.get("bay_end")),
      level_start: Number(form.get("level_start")),
      level_end: Number(form.get("level_end")),
      pallet_start: Number(form.get("pallet_start")),
      pallet_end: Number(form.get("pallet_end")),
    };
  }

  async function previewLocationRange(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const payload = readLocationRange(new FormData(event.currentTarget));
    setRangeBusy(true);
    setError(null);
    setSuccess(null);
    setLocationPreview(null);
    setRangePayload(null);
    try {
      setLocationPreview(
        await api<LocationRangePreview>("/locations/bulk-generate/preview", {
          method: "POST",
          body: JSON.stringify(payload),
        }),
      );
      setRangePayload(payload);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not preview locations.");
    } finally {
      setRangeBusy(false);
    }
  }

  async function createLocationRange() {
    if (!rangePayload) return;
    setRangeBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const result = await api<{ created_count: number; skipped_count: number }>(
        "/locations/bulk-generate",
        { method: "POST", body: JSON.stringify(rangePayload) },
      );
      setSuccess(t("Created {{created}} locations; skipped {{skipped}} that already existed.", {
        created: result.created_count,
        skipped: result.skipped_count,
      }));
      setLocationPreview(null);
      setRangePayload(null);
      locations.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create locations.");
    } finally {
      setRangeBusy(false);
    }
  }

  async function createLocation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setError(null);
    setSuccess(null);
    try {
      await api<Location>("/locations", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: form.get("warehouse_id"),
          name: form.get("name"),
          type: form.get("type"),
          capacity: Number(form.get("capacity")),
        }),
      });
      formElement.reset();
      setSuccess(t("Storage location created."));
      locations.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create location");
    }
  }

  return (
    <>
      <PageTitle title={t("Warehouses & locations")} description={t("Configure facilities and their storage bins.")} />
      {error && <Notice>{error}</Notice>}
      {success && <Notice tone="success">{success}</Notice>}
      <div className="grid gap-5 xl:grid-cols-2">
        {user?.role === "admin" && <section className="rounded-lg border border-ink/10 bg-white p-5">
          <h2 className="font-display text-lg font-bold">{t("Add warehouse")}</h2>
          <form className="mt-4 grid gap-3 sm:grid-cols-2" onSubmit={(event) => void createWarehouse(event)}>
            <label className="text-sm">{t("Name")}<input className={fieldClass} name="name" required maxLength={200} /></label>
            <label className="text-sm">{t("Warehouse code")}<input className={fieldClass} name="code" required minLength={2} maxLength={120} pattern="[A-Za-z0-9_-]+" placeholder="WH-01" /></label>
            <label className="text-sm">{t("Slug (unique)")}<input className={fieldClass} name="slug" required pattern="[a-z0-9_-]+" /></label>
            <label className="text-sm sm:col-span-2">{t("Address")}<input className={fieldClass} name="address" maxLength={500} /></label>
            <label className="text-sm">{t("Time zone")}<input className={fieldClass} name="time_zone" defaultValue="Asia/Kuwait" required /></label>
            <label className="text-sm">{t("Country code")}<input className={fieldClass} name="country_code" defaultValue="KW" required minLength={2} maxLength={2} pattern="[A-Z]{2}" /></label>
            <div className="flex items-end"><button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white">{t("Create warehouse")}</button></div>
          </form>
        </section>}

        <section className="rounded-lg border border-ink/10 bg-white p-5">
          <h2 className="font-display text-lg font-bold">{t("Add storage location")}</h2>
          <form className="mt-4 grid gap-3 sm:grid-cols-2" onSubmit={(event) => void createLocation(event)}>
            <label className="text-sm sm:col-span-2">{t("Warehouse")}
              <select className={fieldClass} name="warehouse_id" required defaultValue="">
                <option value="" disabled>{t("Select a warehouse")}</option>
                {(warehouses.data ?? []).map((warehouse) => <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>)}
              </select>
            </label>
            <label className="text-sm">{t("Location code")}<input className={fieldClass} name="name" placeholder="A-01-01" required maxLength={100} /></label>
            <label className="text-sm">{t("Type")}
              <select className={fieldClass} name="type"><option value="BIN">{t("location.BIN")}</option><option value="RACK">{t("location.RACK")}</option><option value="SHELF">{t("location.SHELF")}</option><option value="DOCK">{t("location.DOCK")}</option></select>
            </label>
            <label className="text-sm">{t("Capacity (units)")}<input className={fieldClass} name="capacity" type="number" min="1" defaultValue="100" required /></label>
            <div className="flex items-end"><button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white" disabled={!warehouses.data?.length}>{t("Create location")}</button></div>
          </form>
          {warehouses.error && <p className="mt-3 text-sm text-red-700">{warehouses.error}</p>}
        </section>
      </div>

      {user?.role === "admin" && <section className="mt-5 rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Generate locations in bulk")}</h2>
        <p className="mt-1 text-sm text-ink-soft">{t("Inclusive ranges generate pallet locations as WAREHOUSE-AISLE-BAY-LEVEL-PALLET. Existing codes are skipped.")}</p>
        <form className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5" onSubmit={(event) => void previewLocationRange(event)} onChange={() => { setLocationPreview(null); setRangePayload(null); }}>
          <label className="text-sm lg:col-span-2">{t("Warehouse")}
            <select className={fieldClass} name="warehouse_code" required defaultValue="">
              <option value="" disabled>{t("Select warehouse")}</option>
              {(warehouses.data ?? []).map((warehouse) => <option key={warehouse.id} value={warehouse.code}>{warehouse.code} — {warehouse.name}</option>)}
            </select>
          </label>
          <label className="text-sm">{t("Aisle start")}<input className={fieldClass} name="aisle_start" required defaultValue="A" pattern="[A-Za-z]" /></label>
          <label className="text-sm">{t("Aisle end")}<input className={fieldClass} name="aisle_end" required defaultValue="D" pattern="[A-Za-z]" /></label>
          <span className="hidden lg:block" />
          {(["bay", "level", "pallet"] as const).map((range) => (
            <div className="grid grid-cols-2 gap-2" key={range}>
              <label className="text-sm capitalize">{t(`${range} start`)}<input className={fieldClass} name={`${range}_start`} type="number" min="0" max="999" defaultValue={range === "bay" ? 0 : range === "level" ? 0 : 0} required /></label>
              <label className="text-sm capitalize">{t(`${range} end`)}<input className={fieldClass} name={`${range}_end`} type="number" min="0" max="999" defaultValue={range === "bay" ? 5 : range === "level" ? 4 : 1} required /></label>
            </div>
          ))}
          <div className="flex items-end"><button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white disabled:opacity-50" disabled={!warehouses.data?.length || rangeBusy}>{rangeBusy ? t("Working…") : t("Preview range")}</button></div>
        </form>
        {locationPreview && (
          <div className="mt-4 rounded border border-ink/10 bg-cream/60 p-4 text-sm">
            <p>{t("{{created}} new locations will be created from {{total}} positions; {{existing}} already exist.", { created: locationPreview.create_count, total: locationPreview.total_count, existing: locationPreview.existing_count })}</p>
            <p className="mt-1 text-ink-soft">{t("Examples:")} <bdi dir="ltr">{locationPreview.sample_codes.join(", ")}</bdi></p>
            <button type="button" className="mt-3 rounded bg-ink px-4 py-2 font-medium text-white disabled:opacity-50" disabled={rangeBusy || locationPreview.create_count === 0} onClick={() => void createLocationRange()}>
              {t("Create {{count}} locations", { count: locationPreview.create_count })}
            </button>
          </div>
        )}
      </section>}

      <section className="mt-5 rounded-lg border border-ink/10 bg-white p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-display text-lg font-bold">{t("Facilities")}</h2>
          <label className="text-sm">{t("Filter locations")}
            <select className="ms-2 rounded border border-ink/20 bg-white px-2 py-1" value={selectedWarehouse} onChange={(event) => setSelectedWarehouse(event.target.value)}>
              <option value="">{t("All warehouses")}</option>
              {(warehouses.data ?? []).map((warehouse) => <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>)}
            </select>
          </label>
        </div>
        {warehouses.loading || locations.loading ? <p className="py-6 text-sm text-ink-soft">{t("Loading facilities…")}</p> : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-start text-sm">
              <thead><tr className="border-b border-ink/10 text-ink-soft"><th className="p-2">{t("Warehouse / location")}</th><th className="p-2">{t("Address / type")}</th><th className="p-2">{t("Capacity")}</th><th className="p-2">{t("Labels")}</th></tr></thead>
              <tbody>
                {(warehouses.data ?? []).map((warehouse) => (
                  <tr key={warehouse.id} className="border-b border-ink/5">
                    <td className="p-2 font-medium">{warehouse.name}<span className="ms-2 text-xs text-ink-soft"><bdi dir="ltr">{warehouse.code} · {warehouse.country_code} · {warehouse.slug}</bdi></span></td>
                    <td className="p-2 text-ink-soft">{warehouse.address || "—"}</td>
                    <td className="p-2 text-ink-soft">{warehouse.time_zone}</td>
                    <td className="p-2"><button type="button" className="rounded border border-ink/20 px-2 py-1 text-xs" onClick={() => void printLocationLabels(warehouse)}>{t("Print A4 labels")}</button></td>
                  </tr>
                ))}
                {(locations.data ?? []).filter((item) => !selectedWarehouse || item.warehouse_id === selectedWarehouse).map((location) => (
                  <tr key={location.id} className="border-b border-ink/5 bg-cream/60">
                    <td className="p-2 ps-6"><bdi dir="ltr">{location.name}</bdi><span className="ms-2 text-xs text-ink-soft">{location.warehouse_name}</span></td>
                    <td className="p-2 text-ink-soft">{t(`location.${location.type}`)}</td>
                    <td className="p-2 text-ink-soft">{formatNumber(location.capacity)} {t("units")}</td>
                    <td />
                  </tr>
                ))}
                {!warehouses.data?.length && <tr><td className="p-3 text-ink-soft" colSpan={4}>{t("No warehouses yet. Create one above.")}</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
