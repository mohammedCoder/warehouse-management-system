import { useEffect, useRef, useState, type FormEvent } from "react";

import {
  api,
  apiWithOfflineQueue,
  OfflineQueuedError,
  type Customer,
  type CycleCountTask,
  type Warehouse,
} from "../api/client";
import { useAuth } from "../auth/AuthContext";
import Notice from "../components/Notice";
import PageTitle from "../components/PageTitle";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

const fieldClass = "mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2";

export default function CycleCountsPage() {
  const { user } = useAuth();
  const { formatDateTime, formatNumber, t } = useLocale();
  const warehouses = useApiResource<Warehouse[]>("/warehouses");
  const customers = useApiResource<Customer[]>("/customers");
  const tasks = useApiResource<CycleCountTask[]>("/cycle-counts");
  const [selectedTaskId, setSelectedTaskId] = useState("");
  const [detail, setDetail] = useState<CycleCountTask | null>(null);
  const [activeLocationId, setActiveLocationId] = useState("");
  const [detailRevision, setDetailRevision] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [pendingNotice, setPendingNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const skuInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const refreshAfterSync = () => {
      setPendingNotice(null);
      setDetailRevision((revision) => revision + 1);
      tasks.reload();
    };
    window.addEventListener("wms-offline-action-synced", refreshAfterSync);
    return () => window.removeEventListener("wms-offline-action-synced", refreshAfterSync);
  }, [tasks.reload]);

  useEffect(() => {
    if (!selectedTaskId && tasks.data?.length) {
      setSelectedTaskId(tasks.data[0].id);
    }
  }, [selectedTaskId, tasks.data]);

  useEffect(() => {
    if (!selectedTaskId) {
      setDetail(null);
      return;
    }
    let active = true;
    setError(null);
    api<CycleCountTask>(`/cycle-counts/${selectedTaskId}`)
      .then((result) => {
        if (!active) return;
        setDetail(result);
        setActiveLocationId((current) => {
          const currentLocation = result.locations?.find(
            (location) => location.location_id === current,
          );
          if (currentLocation?.status === "PENDING") return current;
          return (
            result.locations?.find((location) => location.status === "PENDING")
              ?.location_id ??
            result.locations?.[0]?.location_id ??
            ""
          );
        });
      })
      .catch((cause: unknown) => {
        if (active) setError(cause instanceof Error ? cause.message : "Could not load count task.");
      });
    return () => {
      active = false;
    };
  }, [selectedTaskId, detailRevision]);

  async function createCount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const task = await api<CycleCountTask>("/cycle-counts", {
        method: "POST",
        body: JSON.stringify({
          warehouse_id: form.get("warehouse_id"),
          customer_id: form.get("customer_id") || null,
          blind_count: form.get("blind_count") === "on",
        }),
      });
      setDetail(task);
      setSelectedTaskId(task.id);
      setActiveLocationId(task.locations?.[0]?.location_id ?? "");
      tasks.reload();
      formElement.reset();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create count task.");
    } finally {
      setBusy(false);
    }
  }

  async function saveScannedItem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detail || !activeLocationId) return;
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const sku = String(form.get("sku") ?? "").trim();
    const lotNumber = String(form.get("lot_number") ?? "").trim();
    const quantityIncrement = Number(form.get("quantity_increment"));
    const expiryDate = String(form.get("expiry_date") ?? "") || null;
    const location = detail.locations?.find(
      (item) => item.location_id === activeLocationId,
    );
    const existing = location?.lines.find(
      (line) => line.sku.toLowerCase() === sku.toLowerCase() && line.lot_number === lotNumber,
    );
    const countedQuantity = (existing?.counted_quantity ?? 0) + quantityIncrement;
    setBusy(true);
    setError(null);
    setSuccess(null);
    setPendingNotice(null);
    try {
      const requestBody = {
        sku,
        lot_number: lotNumber,
        expiry_date: expiryDate,
        counted_quantity: countedQuantity,
      };
      const updated = await apiWithOfflineQueue<CycleCountTask>(
        `/cycle-counts/${detail.id}/locations/${activeLocationId}/items`,
        {
          method: "PUT",
          body: JSON.stringify(requestBody),
        },
        user?.id ?? "",
      );
      setDetail(updated);
      setSuccess(t("counts.saved"));
      formElement.reset();
      skuInput.current?.focus();
    } catch (cause) {
      if (cause instanceof OfflineQueuedError) {
        setDetail((current) => {
          if (!current?.locations) return current;
          return {
            ...current,
            locations: current.locations.map((item) => {
              if (item.location_id !== activeLocationId) return item;
              const matching = item.lines.find(
                (line) => line.sku.toLowerCase() === sku.toLowerCase() && line.lot_number === lotNumber,
              );
              const pendingLine = matching
                ? { ...matching, counted_quantity: countedQuantity }
                : {
                    id: `offline-${crypto.randomUUID()}`,
                    product_id: "",
                    sku,
                    product_name: t("Pending server validation"),
                    lot_number: lotNumber,
                    expiry_date: expiryDate,
                    expected_quantity: null,
                    counted_quantity: countedQuantity,
                    variance: null,
                  };
              return {
                ...item,
                lines: matching
                  ? item.lines.map((line) => line.id === matching.id ? pendingLine : line)
                  : [...item.lines, pendingLine],
              };
            }),
          };
        });
        setPendingNotice(t("offline.queued"));
        formElement.reset();
        skuInput.current?.focus();
      } else {
        setError(cause instanceof Error ? cause.message : "Could not save this count.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function completeLocation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!detail || !activeLocationId) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const updated = await api<CycleCountTask>(
        `/cycle-counts/${detail.id}/locations/${activeLocationId}/complete`,
        {
          method: "POST",
          body: JSON.stringify({ confirm_empty: form.get("confirm_empty") === "on" }),
        },
      );
      setDetail(updated);
      setSuccess(t("counts.locationComplete"));
      setDetailRevision((revision) => revision + 1);
      tasks.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not complete this location.");
    } finally {
      setBusy(false);
    }
  }

  async function reconcileCount() {
    if (!detail) return;
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const result = await api<{ task: CycleCountTask }>(
        `/cycle-counts/${detail.id}/reconcile`,
        { method: "POST" },
      );
      setDetail(result.task);
      setDetailRevision((revision) => revision + 1);
      setSuccess(t("counts.reconciled"));
      tasks.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not reconcile this count.");
    } finally {
      setBusy(false);
    }
  }

  async function requestRecount() {
    if (!detail || !activeLocationId) return;
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      const updated = await api<CycleCountTask>(
        `/cycle-counts/${detail.id}/locations/${activeLocationId}/recount`,
        { method: "POST" },
      );
      setDetail(updated);
      setSuccess(t("counts.recountRequested"));
      tasks.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not request a recount.");
    } finally {
      setBusy(false);
    }
  }

  const activeLocation = detail?.locations?.find(
    (location) => location.location_id === activeLocationId,
  );
  const countable = detail?.status === "IN_PROGRESS";
  const outstandingRecount = detail?.locations?.some(
    (location) => location.recount_required && !location.recount_completed,
  );

  return (
    <>
      <PageTitle title={t("counts.title")} description={t("counts.description")} />
      {error && <Notice>{error}</Notice>}
      {success && <Notice tone="success">{success}</Notice>}
      {pendingNotice && <Notice tone="info">{pendingNotice}</Notice>}

      <section className="rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("counts.create")}</h2>
        <form className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4" onSubmit={(event) => void createCount(event)}>
          <label className="text-sm">{t("counts.warehouse")}
            <select className={fieldClass} name="warehouse_id" defaultValue="" required>
              <option value="" disabled>{t("counts.warehouse")}</option>
              {(warehouses.data ?? []).map((warehouse) => (
                <option key={warehouse.id} value={warehouse.id}>{warehouse.code} — {warehouse.name}</option>
              ))}
            </select>
          </label>
          <label className="text-sm">{t("counts.client")}
            <select className={fieldClass} name="customer_id" defaultValue="">
              <option value="">{t("counts.allClients")}</option>
              {(customers.data ?? []).map((customer) => (
                <option key={customer.id} value={customer.id}>{customer.code} — {customer.name}</option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2 self-end pb-2 text-sm">
            <input name="blind_count" type="checkbox" defaultChecked />
            {t("counts.blind")}
          </label>
          <div className="flex items-end">
            <button className="w-full rounded bg-ink px-4 py-2 text-sm font-medium text-white disabled:opacity-50" disabled={busy || !warehouses.data?.length}>
              {t("counts.create")}
            </button>
          </div>
        </form>
      </section>

      <section className="mt-5 grid gap-5 lg:grid-cols-[minmax(15rem,0.8fr)_minmax(0,2fr)]">
        <div className="rounded-lg border border-ink/10 bg-white p-5">
          <h2 className="font-display text-lg font-bold">{t("counts.tasks")}</h2>
          {tasks.loading ? <p className="py-4 text-sm text-ink-soft">{t("Loading…")}</p> : tasks.error ? (
            <p className="py-4 text-sm text-red-700">{tasks.error}</p>
          ) : (
            <div className="mt-3 grid gap-2">
              {(tasks.data ?? []).map((task) => (
                <button
                  type="button"
                  key={task.id}
                  className={`rounded border p-3 text-start ${
                    selectedTaskId === task.id ? "border-ink bg-cream" : "border-ink/10"
                  }`}
                  onClick={() => {
                    setDetail(null);
                    setSelectedTaskId(task.id);
                  }}
                >
                  <span className="block font-semibold">{task.warehouse_code} · {task.customer_name ?? t("counts.allClients")}</span>
                  <span className="mt-1 block text-xs text-ink-soft">{t(`status.${task.status}`)} · {task.completed_locations}/{task.total_locations} {t("counts.locations")}</span>
                  <span className="block text-xs text-ink-soft">{formatDateTime(task.created_at)}</span>
                </button>
              ))}
              {!tasks.data?.length && <p className="py-3 text-sm text-ink-soft">{t("counts.selectTask")}</p>}
            </div>
          )}
        </div>

        <div className="min-w-0 rounded-lg border border-ink/10 bg-white p-5">
          {!detail ? (
            <p className="text-sm text-ink-soft">{t("counts.selectTask")}</p>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="font-display text-lg font-bold">{detail.warehouse_code} · {detail.customer_name ?? t("counts.allClients")}</h2>
                  <p className="mt-1 text-sm text-ink-soft">{t(`status.${detail.status}`)} · {detail.completed_locations}/{detail.total_locations} {t("counts.locations")}</p>
                </div>
                {detail.status === "REVIEW" && user?.role === "admin" && (
                  <button type="button" className="rounded bg-ink px-4 py-2 text-sm font-medium text-white disabled:opacity-50" disabled={busy || outstandingRecount} onClick={() => void reconcileCount()}>
                    {t("counts.reconcile")}
                  </button>
                )}
              </div>
              {detail.status === "REVIEW" && user?.role === "admin" && outstandingRecount && (
                <div className="mt-4"><Notice tone="info">{t("counts.recountRequired")}</Notice></div>
              )}

              {detail.status === "REVIEW" && user?.role !== "admin" && (
                <div className="mt-4"><Notice tone="info">{t("counts.review")}</Notice></div>
              )}
              {detail.status === "REVIEW" &&
                activeLocation?.recount_required &&
                !activeLocation.recount_completed && (
                  <div className="mt-2">
                    {user?.role === "admin" && (
                      <button type="button" className="rounded border border-ink/20 px-3 py-2 text-sm" disabled={busy} onClick={() => void requestRecount()}>
                        {t("counts.requestRecount")}
                      </button>
                    )}
                  </div>
                )}

              {!!detail.locations?.length && (
                <label className="mt-4 block text-sm">{t("counts.selectLocation")}
                  <select className={fieldClass} value={activeLocationId} onChange={(event) => setActiveLocationId(event.target.value)}>
                    {detail.locations.map((location) => (
                      <option key={location.id} value={location.location_id}>
                        <bdi dir="ltr">{location.location_code}</bdi> · {location.status === "COUNTED" ? t("counts.counted") : t("counts.pending")}
                        {location.recount_required && !location.recount_completed ? ` · ${t("counts.recountPending")}` : ""}
                      </option>
                    ))}
                  </select>
                </label>
              )}

              {activeLocation && (
                <div className="mt-5">
                  <h3 className="font-semibold">{t("counts.scanTitle")}: {activeLocation.location_code}</h3>
                  {countable && (
                    <>
                      <form className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-5" onSubmit={(event) => void saveScannedItem(event)}>
                        <label className="text-sm sm:col-span-2 xl:col-span-1">{t("counts.sku")}
                          <input ref={skuInput} className={fieldClass} name="sku" autoComplete="off" autoFocus required maxLength={50} />
                        </label>
                        <label className="text-sm">{t("counts.lot")}
                          <input className={fieldClass} name="lot_number" maxLength={100} />
                        </label>
                        <label className="text-sm">{t("counts.expiry")}
                          <input className={fieldClass} name="expiry_date" type="date" />
                        </label>
                        <label className="text-sm">{t("counts.quantity")} (+)
                          <input className={fieldClass} name="quantity_increment" type="number" min="1" max="2147483647" defaultValue="1" required />
                        </label>
                        <div className="flex items-end">
                          <button className="w-full rounded border border-ink/20 px-3 py-2 text-sm font-medium disabled:opacity-50" disabled={busy}>
                            {t("counts.saveLine")}
                          </button>
                        </div>
                      </form>
                      <p className="mt-2 text-xs text-ink-soft">{t("Each scan adds the entered quantity to this SKU and lot. Keyboard-wedge scanners can submit with Enter.")}</p>
                      <form className="mt-4 flex flex-wrap items-center gap-3 border-t border-ink/10 pt-4" onSubmit={(event) => void completeLocation(event)}>
                        <label className="flex items-center gap-2 text-sm">
                          <input type="checkbox" name="confirm_empty" />
                          {t("counts.confirmEmpty")}
                        </label>
                        <button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white disabled:opacity-50" disabled={busy || activeLocation.status === "COUNTED"}>
                          {t("counts.complete")}
                        </button>
                      </form>
                    </>
                  )}
                  {!!activeLocation.lines.length ? (
                    <div className="mt-4 overflow-x-auto">
                      <table className="w-full text-start text-sm">
                        <thead><tr className="border-b border-ink/10 text-ink-soft">
                          <th className="p-2 text-start">{t("SKU / product")}</th>
                          <th className="p-2 text-start">{t("counts.lot")}</th>
                          {detail.status !== "IN_PROGRESS" && <th className="p-2 text-end">{t("counts.expected")}</th>}
                          <th className="p-2 text-end">{t("counts.countedQuantity")}</th>
                          {detail.status !== "IN_PROGRESS" && <th className="p-2 text-end">{t("counts.variance")}</th>}
                        </tr></thead>
                        <tbody>
                          {activeLocation.lines.map((line) => (
                            <tr className="border-b border-ink/5" key={line.id}>
                              <td className="p-2"><strong><bdi dir="ltr">{line.sku}</bdi></strong><span className="block text-xs text-ink-soft">{line.product_name}</span></td>
                              <td className="p-2"><bdi dir="ltr">{line.lot_number || "—"}</bdi></td>
                              {detail.status !== "IN_PROGRESS" && <td className="p-2 text-end">{line.expected_quantity === null ? "—" : formatNumber(line.expected_quantity)}</td>}
                              <td className="p-2 text-end">{line.counted_quantity === null ? "—" : formatNumber(line.counted_quantity)}</td>
                              {detail.status !== "IN_PROGRESS" && <td className="p-2 text-end">{line.variance === null ? "—" : formatNumber(line.variance)}</td>}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : <p className="mt-4 text-sm text-ink-soft">{t("counts.noLines")}</p>}
                </div>
              )}

              {detail.status === "COMPLETED" && (
                <p className="mt-4 text-sm text-ink-soft">{t("counts.reconciled")} · {formatDateTime(detail.completed_at)}</p>
              )}
            </>
          )}
        </div>
      </section>
    </>
  );
}
