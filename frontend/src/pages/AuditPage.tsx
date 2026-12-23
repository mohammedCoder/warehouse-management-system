import PageTitle from "../components/PageTitle";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

interface AuditEvent {
  id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  changes: string | null;
  performed_by: string | null;
  performed_at: string;
  ip_address: string | null;
}

export default function AuditPage() {
  const { t, formatDateTime } = useLocale();
  const { data, loading, error, reload } = useApiResource<AuditEvent[]>("/audit?limit=200");
  return (
    <>
      <PageTitle title={t("Audit history")} description={t("Recent authenticated changes and inventory actions.")} actions={<button className="rounded border border-ink/20 bg-white px-3 py-2 text-sm" onClick={reload}>{t("Refresh")}</button>} />
      {loading ? <p className="text-sm text-ink-soft">{t("Loading audit history…")}</p> : error ? <p className="text-sm text-red-700">{error}</p> : (
        <section className="overflow-x-auto rounded-lg border border-ink/10 bg-white p-5">
          <table className="w-full text-start text-sm">
            <thead><tr className="border-b border-ink/10 text-ink-soft"><th className="p-2">{t("When")}</th><th className="p-2">{t("Actor")}</th><th className="p-2">{t("Action")}</th><th className="p-2">{t("Entity")}</th><th className="p-2">{t("Details")}</th></tr></thead>
            <tbody>
              {(data ?? []).map((event) => <tr key={event.id} className="border-b border-ink/5 align-top"><td className="whitespace-nowrap p-2">{formatDateTime(event.performed_at)}</td><td className="p-2">{event.performed_by || t("System")}</td><td className="p-2 font-medium">{event.action}</td><td className="p-2">{event.entity_type}<div className="max-w-40 truncate text-xs text-ink-soft"><bdi dir="ltr">{event.entity_id}</bdi></div></td><td className="max-w-lg p-2 text-xs text-ink-soft">{event.changes || "—"}</td></tr>)}
              {!data?.length && <tr><td className="p-3 text-ink-soft" colSpan={5}>{t("No audit events have been recorded.")}</td></tr>}
            </tbody>
          </table>
        </section>
      )}
    </>
  );
}
