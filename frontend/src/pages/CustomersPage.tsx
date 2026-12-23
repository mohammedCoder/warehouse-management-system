import { useState, type FormEvent } from "react";

import { api, type Customer, type User } from "../api/client";
import Notice from "../components/Notice";
import PageTitle from "../components/PageTitle";
import { useApiResource } from "../components/useApiResource";
import { useLocale } from "../i18n/LocaleContext";

const fieldClass = "mt-1 w-full rounded border border-ink/20 bg-white px-3 py-2";

export default function CustomersPage() {
  const { t } = useLocale();
  const customers = useApiResource<Customer[]>("/customers");
  const warehouses = useApiResource<{ id: string; name: string; code: string }[]>("/warehouses");
  const [editingCustomer, setEditingCustomer] = useState<Customer | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  async function createCustomer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    setError(null);
    setSuccess(null);
    const warehouseIds = form.getAll("warehouse_ids").map(String);
    try {
      await api<Customer>(
        editingCustomer ? `/customers/${editingCustomer.id}` : "/customers",
        {
          method: editingCustomer ? "PUT" : "POST",
          body: JSON.stringify({
            name: form.get("name"),
            contact_email: form.get("contact_email") || null,
            time_zone: form.get("time_zone"),
            warehouse_ids: warehouseIds,
            ...(editingCustomer
              ? { is_active: form.get("is_active") === "on" }
              : { code: form.get("code") }),
          }),
        },
      );
      formElement.reset();
      setEditingCustomer(null);
      setSuccess(t(editingCustomer ? "Client account updated." : "Client account created."));
      customers.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create customer");
    }
  }

  async function createPortalUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const customerId = String(form.get("customer_id"));
    setError(null);
    setSuccess(null);
    try {
      await api<User>(`/customers/${customerId}/portal-user`, {
        method: "POST",
        body: JSON.stringify({
          email: form.get("email"),
          full_name: form.get("full_name"),
          password: form.get("password"),
        }),
      });
      formElement.reset();
      setSuccess(t("Customer portal account created. Share its credentials securely with the customer."));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create portal user");
    }
  }

  return (
    <>
      <PageTitle title={t("Customers")} description={t("Manage storers and grant secure access to their own stock.")} />
      {error && <Notice>{error}</Notice>}
      {success && <Notice tone="success">{success}</Notice>}
      <div className="grid gap-5 xl:grid-cols-2">
        <section className="rounded-lg border border-ink/10 bg-white p-5">
          <h2 className="font-display text-lg font-bold">{t(editingCustomer ? "Edit client account" : "Add client account")}</h2>
          <form key={editingCustomer?.id ?? "new-client"} className="mt-4 grid gap-3" onSubmit={(event) => void createCustomer(event)}>
            <label className="text-sm">{t("Company / client name")}<input className={fieldClass} name="name" defaultValue={editingCustomer?.name ?? ""} required maxLength={200} /></label>
            {!editingCustomer && <label className="text-sm">{t("Unique client code")}<input className={fieldClass} name="code" required pattern="[A-Z0-9_-]+" maxLength={50} /></label>}
            <label className="text-sm">{t("Contact email")}<input className={fieldClass} name="contact_email" type="email" defaultValue={editingCustomer?.contact_email ?? ""} /></label>
            <label className="text-sm">{t("Default time zone")}<input className={fieldClass} name="time_zone" defaultValue={editingCustomer?.time_zone ?? "Asia/Kuwait"} required maxLength={50} /></label>
            <fieldset className="rounded border border-ink/10 p-3">
              <legend className="px-1 text-sm font-medium">{t("Enabled facilities")}</legend>
              <div className="grid gap-2 sm:grid-cols-2">
                {(warehouses.data ?? []).map((warehouse) => (
                  <label key={warehouse.id} className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      name="warehouse_ids"
                      value={warehouse.id}
                      defaultChecked={editingCustomer?.warehouse_ids.includes(warehouse.id) ?? false}
                    />
                    {warehouse.name} ({warehouse.code})
                  </label>
                ))}
                {!warehouses.data?.length && <span className="text-sm text-ink-soft">{t("No active facilities available.")}</span>}
              </div>
            </fieldset>
            {editingCustomer && <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="is_active" defaultChecked={editingCustomer.is_active} /> {t("Client account active")}</label>}
            <div className="flex gap-2">
              <button className="justify-self-start rounded bg-ink px-4 py-2 text-sm font-medium text-white">{t(editingCustomer ? "Save client" : "Create client")}</button>
              {editingCustomer && <button type="button" className="rounded border border-ink/20 px-4 py-2 text-sm" onClick={() => setEditingCustomer(null)}>{t("Cancel")}</button>}
            </div>
          </form>
        </section>
        <section className="rounded-lg border border-ink/10 bg-white p-5">
          <h2 className="font-display text-lg font-bold">{t("Create customer portal login")}</h2>
          <p className="mt-1 text-sm text-ink-soft">{t("Portal users can view only their client’s inventory and orders.")}</p>
          <form className="mt-4 grid gap-3" onSubmit={(event) => void createPortalUser(event)}>
            <label className="text-sm">{t("Customer")}<select className={fieldClass} name="customer_id" defaultValue="" required>
              <option value="" disabled>{t("Select customer")}</option>
              {(customers.data ?? []).filter((customer) => customer.is_active).map((customer) => <option key={customer.id} value={customer.id}>{customer.name}</option>)}
            </select></label>
            <label className="text-sm">{t("Full name")}<input className={fieldClass} name="full_name" required /></label>
            <label className="text-sm">{t("Email")}<input className={fieldClass} name="email" type="email" autoComplete="off" required /></label>
            <label className="text-sm">{t("Temporary password")}<input className={fieldClass} name="password" type="password" autoComplete="new-password" minLength={12} required /></label>
            <button className="justify-self-start rounded bg-ink px-4 py-2 text-sm font-medium text-white" disabled={!customers.data?.some((customer) => customer.is_active)}>{t("Create portal user")}</button>
          </form>
        </section>
      </div>
      <section className="mt-5 rounded-lg border border-ink/10 bg-white p-5">
        <h2 className="font-display text-lg font-bold">{t("Client accounts")}</h2>
        {customers.loading ? <p className="py-5 text-sm text-ink-soft">{t("Loading customers…")}</p> : customers.error ? <p className="py-5 text-sm text-red-700">{customers.error}</p> : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-start text-sm">
              <thead><tr className="border-b border-ink/10 text-ink-soft"><th className="p-2">{t("Code")}</th><th className="p-2">{t("Client")}</th><th className="p-2">{t("Contact")}</th><th className="p-2">{t("Actions")}</th></tr></thead>
              <tbody>
                {(customers.data ?? []).map((customer) => <tr key={customer.id} className="border-b border-ink/5"><td className="p-2 font-semibold"><bdi dir="ltr">{customer.code}</bdi></td><td className="p-2">{customer.name}{!customer.is_active && <span className="ms-2 rounded bg-cream px-2 py-1 text-xs">{t("Inactive")}</span>}</td><td className="p-2 text-ink-soft">{customer.contact_email || "—"}</td><td className="p-2"><button className="text-sm font-medium underline" onClick={() => setEditingCustomer(customer)}>{t("Edit")}</button></td></tr>)}
                {!customers.data?.length && <tr><td className="p-3 text-ink-soft" colSpan={4}>{t("No client accounts yet.")}</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
