import { useState, type FormEvent } from "react";

import { api, type Customer, type User, type Warehouse } from "../api/client";
import Notice from "../components/Notice";
import PageTitle from "../components/PageTitle";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

const fieldClass = "mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2";

export default function TeamPage() {
  const { t } = useLocale();
  const users = useApiResource<User[]>("/users");
  const customers = useApiResource<Customer[]>("/customers");
  const warehouses = useApiResource<Warehouse[]>("/warehouses");
  const [editingUser, setEditingUser] = useState<User | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setError(null);
    setSuccess(null);
    try {
      await api<User>("/users", {
        method: "POST",
        body: JSON.stringify({
          email: form.get("email"),
          full_name: form.get("full_name"),
          password: form.get("password"),
          role: form.get("role"),
          customer_ids: form.getAll("customer_ids").map(String),
          warehouse_ids: form.getAll("warehouse_ids").map(String),
        }),
      });
      formElement.reset();
      setEditingUser(null);
      setSuccess(t("Team account created."));
      users.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create team account");
    }
  }

  async function updateAccess(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editingUser) return;
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setError(null);
    setSuccess(null);
    try {
      const updated = await api<User>(`/users/${editingUser.id}/access`, {
        method: "PUT",
        body: JSON.stringify({
          customer_ids: form.getAll("customer_ids").map(String),
          warehouse_ids: form.getAll("warehouse_ids").map(String),
          is_active: form.get("is_active") === "on",
        }),
      });
      setEditingUser(updated);
      setSuccess(t("User access updated."));
      users.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not update user access");
    }
  }

  return (
    <>
      <PageTitle title={t("Team & access")} description={t("Create staff accounts using warehouse operator and administrator roles.")} />
      {error && <Notice>{error}</Notice>}
      {success && <Notice tone="success">{success}</Notice>}
      <section className="rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Create staff account")}</h2>
        <form className="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-4" onSubmit={(event) => void submit(event)}>
          <label className="text-sm">{t("Full name")}<input className={fieldClass} name="full_name" required /></label>
          <label className="text-sm">{t("Email")}<input className={fieldClass} name="email" type="email" autoComplete="off" required /></label>
          <label className="text-sm">{t("Initial password")}<input className={fieldClass} name="password" type="password" minLength={12} autoComplete="new-password" required /></label>
          <label className="text-sm">{t("Role")}<select className={fieldClass} name="role"><option value="operator">{t("Warehouse operator")}</option><option value="admin">{t("Administrator")}</option></select></label>
          <label className="text-sm">{t("Client access")}<select className={fieldClass} name="customer_ids" multiple size={3}>{(customers.data ?? []).map((customer) => <option key={customer.id} value={customer.id}>{customer.name}</option>)}</select><span className="text-xs text-ink-soft">{t("Use Ctrl/Cmd to select multiple clients.")}</span></label>
          <label className="text-sm">{t("Facility access")}<select className={fieldClass} name="warehouse_ids" multiple size={3}>{(warehouses.data ?? []).map((warehouse) => <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>)}</select><span className="text-xs text-ink-soft">{t("Use Ctrl/Cmd to select multiple facilities.")}</span></label>
          <button className="justify-self-start rounded bg-ink px-4 py-2 text-sm font-medium text-white">{t("Create account")}</button>
        </form>
      </section>
      {editingUser && (
        <section className="mt-5 rounded-lg border border-ink/10 bg-white p-5">
          <h2 className="font-display text-lg font-bold">{t("Edit access")}: {editingUser.full_name || editingUser.email}</h2>
          <form key={editingUser.id} className="mt-4 grid gap-3 md:grid-cols-3" onSubmit={(event) => void updateAccess(event)}>
            <label className="text-sm">{t("Client access")}<select className={fieldClass} name="customer_ids" multiple size={5} defaultValue={editingUser.customer_ids}>{(customers.data ?? []).map((customer) => <option key={customer.id} value={customer.id}>{customer.name}</option>)}</select></label>
            <label className="text-sm">{t("Facility access")}<select className={fieldClass} name="warehouse_ids" multiple size={5} defaultValue={editingUser.warehouse_ids}>{(warehouses.data ?? []).map((warehouse) => <option key={warehouse.id} value={warehouse.id}>{warehouse.name}</option>)}</select></label>
            <div className="flex flex-col justify-between gap-3">
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="is_active" defaultChecked={editingUser.is_active} /> {t("Account active")}</label>
              <div className="flex gap-2">
                <button className="rounded bg-ink px-4 py-2 text-sm font-medium text-white">{t("Save access")}</button>
                <button type="button" className="rounded border border-ink/20 px-4 py-2 text-sm" onClick={() => setEditingUser(null)}>{t("Cancel")}</button>
              </div>
            </div>
          </form>
        </section>
      )}
      <section className="mt-5 rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Accounts")}</h2>
        {users.loading ? <p className="py-5 text-sm text-ink-soft">{t("Loading accounts…")}</p> : users.error ? <p className="py-5 text-sm text-red-700">{users.error}</p> : (
          <ul className="mt-3 divide-y divide-ink/10">
            {(users.data ?? []).map((user) => {
              const clientNames = (customers.data ?? []).filter((customer) => user.customer_ids.includes(customer.id)).map((customer) => customer.name);
              const facilityNames = (warehouses.data ?? []).filter((warehouse) => user.warehouse_ids.includes(warehouse.id)).map((warehouse) => warehouse.code);
              return <li key={user.id} className="flex flex-wrap items-center justify-between gap-2 py-3"><div><div className="font-medium">{user.full_name || user.email}{!user.is_active && <span className="ms-2 text-xs text-red-700">{t("Inactive")}</span>}</div><div className="text-sm text-ink-soft">{user.email}{user.customer_name ? ` · ${user.customer_name}` : ""}</div>{user.role !== "customer" && <div className="mt-1 text-xs text-ink-soft">{t("Clients")}: {user.role === "admin" ? t("All (administrator)") : clientNames.join(", ") || t("None")} · {t("Facilities")}: {user.role === "admin" ? t("All (administrator)") : facilityNames.join(", ") || t("None")}</div>}</div><div className="flex items-center gap-3"><span className="rounded bg-cream px-2 py-1 text-xs">{t(`role.${user.role}`)}</span>{user.role !== "customer" && <button className="text-sm font-medium underline" onClick={() => setEditingUser(user)}>{t("Edit access")}</button>}</div></li>;
            })}
          </ul>
        )}
      </section>
    </>
  );
}
