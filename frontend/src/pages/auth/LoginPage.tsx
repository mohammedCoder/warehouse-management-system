import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";

import { useAuth } from "../../auth/AuthContext";
import { useLocale } from "../../i18n/LocaleContext";

export default function LoginPage() {
  const { user, loading, login } = useAuth();
  const { language, setLanguage, t } = useLocale();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (loading) return <main className="grid min-h-screen place-items-center">{t("Loading…")}</main>;
  if (user) return <Navigate to={user.role === "customer" ? "/portal" : "/dashboard"} replace />;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const signedInUser = await login(email, password);
      navigate(signedInUser.role === "customer" ? "/portal" : "/dashboard", {
        replace: true,
      });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Sign-in failed");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-cream px-4 py-10">
      <div className="w-full max-w-md rounded-xl border border-ink/10 bg-white p-8 shadow-sm">
        <div className="mb-8">
          <div className="mb-4 flex justify-end">
            <button type="button" className="text-sm underline" onClick={() => setLanguage(language === "en" ? "ar" : "en")}>
              {t("app.language")}
            </button>
          </div>
          <div className="mb-2 text-sm font-semibold uppercase tracking-widest text-yellow-deep">
            {t("Warehouse operations")}
          </div>
          <h1 className="text-3xl font-display font-bold">{t("Sign in to WMS")}</h1>
          <p className="mt-2 text-sm text-ink-soft">
            {t("Use your administrator, warehouse, or customer portal account.")}
          </p>
        </div>
        <form className="space-y-4" onSubmit={(event) => void submit(event)}>
          <label className="block text-sm font-medium">
            {t("Email")}
            <input
              autoComplete="username"
              className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2"
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
          </label>
          <label className="block text-sm font-medium">
            {t("Password")}
            <input
              autoComplete="current-password"
              className="mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2"
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
          </label>
          {error && (
            <p className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800" role="alert">
              {error}
            </p>
          )}
          <button
            className="w-full rounded bg-ink px-4 py-3 font-semibold text-white disabled:opacity-50"
            type="submit"
            disabled={submitting}
          >
            {submitting ? t("Signing in…") : t("Sign in")}
          </button>
        </form>
      </div>
    </main>
  );
}
