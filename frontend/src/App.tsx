import { Navigate, Outlet, Route, Routes } from "react-router-dom";

import { AuthProvider, useAuth } from "./auth/AuthContext";
import AppShell from "./components/AppShell";
import AuditPage from "./pages/AuditPage";
import CustomersPage from "./pages/CustomersPage";
import DashboardPage from "./pages/DashboardPage";
import InboundPage from "./pages/InboundPage";
import InventoryPage from "./pages/InventoryPage";
import LoginPage from "./pages/auth/LoginPage";
import OutboundPage from "./pages/OutboundPage";
import ProductsPage from "./pages/ProductsPage";
import ReportsPage from "./pages/ReportsPage";
import TeamPage from "./pages/TeamPage";
import WarehousesPage from "./pages/WarehousesPage";
import CustomerPortalPage from "./pages/CustomerPortalPage";
import CycleCountsPage from "./pages/CycleCountsPage";
import { LocaleProvider, useLocale } from "./i18n/LocaleContext";
import { OfflineSyncProvider } from "./offline/OfflineSyncProvider";

function LoadingState({ error }: { error?: string }) {
  const { t } = useLocale();
  return (
    <main className="grid min-h-screen place-items-center p-6">
      <p className="text-sm text-ink-soft">
        {error ? t("Could not reach WMS: {{error}}", { error }) : t("Connecting to WMS…")}
      </p>
    </main>
  );
}

function ProtectedRoutes() {
  const { user, loading, error } = useAuth();
  if (loading) return <LoadingState />;
  if (error) return <LoadingState error={error} />;
  if (!user) return <Navigate to="/login" replace />;
  return <Outlet />;
}

function StaffRoutes() {
  const { user } = useAuth();
  if (user?.role === "customer") return <Navigate to="/portal" replace />;
  return <Outlet />;
}

function AdminRoutes() {
  const { user } = useAuth();
  if (user?.role !== "admin") return <Navigate to="/" replace />;
  return <Outlet />;
}

function CustomerRoutes() {
  const { user } = useAuth();
  if (user?.role !== "customer") return <Navigate to="/" replace />;
  return <Outlet />;
}

function HomeRedirect() {
  const { user } = useAuth();
  return <Navigate to={user?.role === "customer" ? "/portal" : "/dashboard"} replace />;
}

function RoutedApp() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedRoutes />}>
        <Route element={<AppShell />}>
          <Route path="/" element={<HomeRedirect />} />
          <Route element={<StaffRoutes />}>
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/warehouses" element={<WarehousesPage />} />
            <Route path="/customers" element={<CustomersPage />} />
            <Route path="/products" element={<ProductsPage />} />
            <Route path="/inventory" element={<InventoryPage />} />
            <Route path="/cycle-counts" element={<CycleCountsPage />} />
            <Route path="/inbound" element={<InboundPage />} />
            <Route path="/outbound" element={<OutboundPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route element={<AdminRoutes />}>
              <Route path="/team" element={<TeamPage />} />
              <Route path="/audit" element={<AuditPage />} />
            </Route>
          </Route>
          <Route element={<CustomerRoutes />}>
            <Route path="/portal" element={<CustomerPortalPage />} />
          </Route>
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <LocaleProvider>
      <AuthProvider>
        <OfflineSyncProvider>
          <RoutedApp />
        </OfflineSyncProvider>
      </AuthProvider>
    </LocaleProvider>
  );
}
