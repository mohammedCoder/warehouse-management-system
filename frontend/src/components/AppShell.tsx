import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "../auth/AuthContext";
import { useLocale } from "../i18n/LocaleContext";
import { useOfflineQueue } from "../offline/OfflineSyncProvider";

const staffLinks = [
  { to: "/", label: "nav.overview" },
  { to: "/warehouses", label: "nav.warehouses" },
  { to: "/customers", label: "nav.customers" },
  { to: "/products", label: "nav.products" },
  { to: "/inventory", label: "nav.inventory" },
  { to: "/inbound", label: "nav.inbound" },
  { to: "/outbound", label: "nav.outbound" },
  { to: "/reports", label: "nav.reports" },
  { to: "/cycle-counts", label: "nav.cycleCounts" },
];

export default function AppShell() {
  const { user, logout } = useAuth();
  const { language, setLanguage, t } = useLocale();
  const { actions, online, syncing, syncError, sync } = useOfflineQueue();
  const navigate = useNavigate();
  const [logoutError, setLogoutError] = useState<string | null>(null);
  const links =
    user?.role === "customer"
      ? [{ to: "/portal", label: "nav.myStock" }]
      : [
          ...staffLinks,
          ...(user?.role === "admin"
            ? [
                { to: "/team", label: "nav.team" },
                { to: "/audit", label: "nav.audit" },
              ]
            : []),
        ];

  function offlineErrorText(error: string | null) {
    if (!error) return "";
    if (error === "offline.reauthenticate") return t(error);
    const retryable = /^offline\.retryable:(\d+)$/.exec(error);
    if (retryable) return t("offline.retryable", { status: retryable[1] });
    return error;
  }

  async function handleLogout() {
    setLogoutError(null);
    try {
      await logout();
      navigate("/login", { replace: true });
    } catch (cause) {
      setLogoutError(cause instanceof Error ? cause.message : t("Could not sign out"));
    }
  }

  return (
    <div className="min-h-screen bg-cream md:flex">
      <aside className="bg-ink text-white md:flex md:w-60 md:flex-col">
        <div className="border-b border-white/10 px-6 py-5">
          <div className="text-xl font-display font-bold">WMS</div>
          <div className="text-xs text-white/60">{t("app.operations")}</div>
        </div>
        <nav className="flex gap-1 overflow-x-auto p-3 md:flex-1 md:flex-col md:overflow-visible">
          {links.map((link) => (
            <NavLink
              key={link.to}
              to={link.to}
              end={link.to === "/"}
              className={({ isActive }) =>
                `shrink-0 rounded px-3 py-2 text-sm transition ${
                  isActive ? "bg-yellow text-ink" : "text-white/75 hover:bg-white/10 hover:text-white"
                }`
              }
            >
              {t(link.label)}
            </NavLink>
          ))}
        </nav>
        <div className="hidden border-t border-white/10 p-4 md:block">
          <p className="truncate text-sm font-medium">{user?.full_name || user?.email}</p>
          <p className="mb-3 text-xs text-white/60">{user ? t(`role.${user.role}`) : ""}</p>
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <header className="flex items-center justify-between border-b border-ink/10 bg-white px-5 py-3">
          <span className="truncate text-sm font-medium">{user?.full_name || user?.email}</span>
          <div className="flex shrink-0 items-center gap-4">
            <button
              type="button"
              className="text-sm underline"
              onClick={() => setLanguage(language === "en" ? "ar" : "en")}
              aria-label={t(language === "en" ? "Switch to Arabic" : "Switch to English")}
            >
              {t("app.language")}
            </button>
            <button type="button" className="text-sm underline" onClick={() => void handleLogout()}>
              {t("app.signOut")}
            </button>
          </div>
        </header>
        <main className="mx-auto max-w-7xl p-4 md:p-8">
          {(!online || actions.some((action) => action.status !== "synced") || syncError) && (
            <section className="mb-4 rounded border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950" role="status">
              {!online && <p>{t("offline.disconnected")}</p>}
              {!!actions.filter((action) => action.status === "pending" || action.status === "syncing").length && (
                <p>{t("offline.pending", { count: actions.filter((action) => action.status === "pending" || action.status === "syncing").length })}</p>
              )}
              {!!actions.filter((action) => action.status === "conflict" || action.status === "failed").length && (
                <p>{t("offline.review", { count: actions.filter((action) => action.status === "conflict" || action.status === "failed").length })}</p>
              )}
              {syncError && <p>{t("offline.storageError")}: {syncError}</p>}
              <ul className="mt-2 space-y-1">
                {actions.filter((action) => action.lastError).map((action) => (
                  <li key={action.id}>{t(`offline.status.${action.status}`)}: {offlineErrorText(action.lastError)}</li>
                ))}
              </ul>
              <div className="mt-2 flex items-center gap-3">
                <span>{syncing ? t("offline.syncing") : ""}</span>
                <button
                  type="button"
                  className="underline disabled:opacity-50"
                  disabled={!online || syncing || !actions.some((action) => action.status === "pending")}
                  onClick={() => void sync()}
                >
                  {t("offline.syncNow")}
                </button>
              </div>
            </section>
          )}
          {logoutError && <p className="mb-4 rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800" role="alert">{logoutError}</p>}
          <Outlet />
        </main>
      </div>
    </div>
  );
}
