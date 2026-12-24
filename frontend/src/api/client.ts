import { enqueueOfflineAction } from "../offline/offlineQueue";

export class APIError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "APIError";
  }
}

export class OfflineQueuedError extends Error {
  constructor(readonly actionId: string) {
    super("Saved on this device; waiting for server confirmation.");
    this.name = "OfflineQueuedError";
  }
}

function isQueueableAction(path: string, method: string): boolean {
  const uuid = "[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}";
  return (
    (method === "POST" && new RegExp(`^/inbound/${uuid}/receive$`, "i").test(path)) ||
    (method === "POST" && new RegExp(`^/outbound/${uuid}/pick-scan$`, "i").test(path)) ||
    (method === "PUT" &&
      new RegExp(`^/cycle-counts/${uuid}/locations/${uuid}/items$`, "i").test(path))
  );
}

export async function apiWithOfflineQueue<T>(
  path: string,
  init: RequestInit,
  actorId: string,
): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  if (!actorId || !isQueueableAction(path, method) || typeof init.body !== "string") {
    return api<T>(path, init);
  }
  try {
    return await api<T>(path, init);
  } catch (cause) {
    if (!(cause instanceof TypeError)) throw cause;
    const action = await enqueueOfflineAction({
      actorId,
      path,
      method,
      body: init.body,
    });
    throw new OfflineQueuedError(action.id);
  }
}

function getErrorMessage(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) =>
        typeof item === "object" && item !== null && "msg" in item
          ? String((item as { msg: unknown }).msg)
          : String(item),
      )
      .join("; ");
  }
  if (typeof detail === "object" && detail !== null && "message" in detail) {
    return String((detail as { message: unknown }).message);
  }
  return fallback;
}

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || "/api/v1";

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const isFormData = typeof FormData !== "undefined" && init.body instanceof FormData;
  if (init.body && !isFormData && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const url = new URL(path, apiBaseUrl);
  const response = await fetch(url, {
    ...init,
    headers,
    credentials: "include",
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && path !== "/auth/login") {
      window.dispatchEvent(new Event("wms-session-expired"));
    }
    const detail =
      typeof body === "object" && body !== null && "detail" in body
        ? (body as { detail: unknown }).detail
        : null;
    throw new APIError(getErrorMessage(detail, `Request failed (${response.status})`), response.status);
  }

  return body as T;
}

export async function downloadFile(path: string, filename: string): Promise<void> {
  const url = new URL(path, apiBaseUrl);
  const response = await fetch(url, { credentials: "include" });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    const detail =
      typeof body === "object" && body !== null && "detail" in body
        ? (body as { detail: unknown }).detail
        : null;
    throw new APIError(getErrorMessage(detail, `Download failed (${response.status})`), response.status);
  }

  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1_000);
}

export interface User {
  id: string;
  email: string;
  full_name: string | null;
  role: "admin" | "operator" | "customer";
  customer_id: string | null;
  customer_name: string | null;
  customer_ids: string[];
  warehouse_ids: string[];
  is_active: boolean;
}

export interface Warehouse {
  id: string;
  name: string;
  code: string;
  slug: string;
  address: string | null;
  country_code: string;
  time_zone: string;
  is_active: boolean;
}

export interface Customer {
  id: string;
  name: string;
  code: string;
  contact_email: string | null;
  time_zone: string;
  warehouse_ids: string[];
  is_active: boolean;
}

export interface Product {
  id: string;
  customer_id: string;
  customer_name: string | null;
  sku: string;
  upc: string | null;
  ean13: string | null;
  country_of_origin: string | null;
  name: string;
  tracks_lot: boolean;
  tracks_expiry: boolean;
  is_active: boolean;
}

export interface Location {
  id: string;
  warehouse_id: string;
  warehouse_name: string | null;
  name: string;
  type: string;
  capacity: number;
  status: string;
}

export interface InventoryRow {
  id: string;
  warehouse_id: string;
  warehouse_name: string;
  customer_id: string;
  customer_name: string;
  product_id: string;
  sku: string;
  product_name: string;
  location_id: string;
  location_name: string;
  quantity_each: number;
  allocated_quantity: number;
  available_quantity: number;
  lot_number: string;
  expiry_date: string | null;
  status: string;
}

export interface CycleCountLine {
  id: string;
  product_id: string;
  sku: string;
  product_name: string;
  lot_number: string;
  expiry_date: string | null;
  expected_quantity: number | null;
  counted_quantity: number | null;
  variance: number | null;
}

export interface CycleCountLocation {
  id: string;
  location_id: string;
  location_code: string;
  status: "PENDING" | "COUNTED";
  recount_required: boolean;
  recount_completed: boolean;
  counted_at: string | null;
  lines: CycleCountLine[];
}

export interface CycleCountTask {
  id: string;
  warehouse_id: string;
  warehouse_code: string | null;
  warehouse_name: string | null;
  customer_id: string | null;
  customer_name: string | null;
  status: "IN_PROGRESS" | "REVIEW" | "COMPLETED" | "CANCELLED";
  blind_count: boolean;
  total_locations: number;
  completed_locations: number;
  created_at: string;
  completed_at: string | null;
  locations?: CycleCountLocation[];
}

export interface InboundOrder {
  id: string;
  warehouse_id: string;
  warehouse_name: string;
  customer_id: string;
  customer_name: string;
  po_reference: string | null;
  asn_reference: string | null;
  sender_name: string | null;
  expected_arrival: string | null;
  transport_reference: string | null;
  status: string;
  created_at: string;
  exceptions: {
    id: string;
    inbound_line_id: string | null;
    exception_type: string;
    expected_quantity: number;
    actual_quantity: number;
    disposition: string;
    reason: string | null;
    created_at: string;
    resolved_at: string | null;
  }[];
  lines: {
    id: string;
    product_id: string;
    sku: string;
    product_name: string;
    quantity_ordered: number;
    quantity_received: number;
    unit_of_measure: string;
    location_id: string | null;
    location_name: string | null;
    lot_number: string;
    expiry_date: string | null;
    status: string;
  }[];
}

export interface OutboundOrder {
  id: string;
  order_number: string;
  warehouse_id: string;
  warehouse_name: string;
  customer_id: string;
  customer_name: string;
  customer_reference: string | null;
  carrier: string | null;
  carrier_service: string | null;
  tracking_reference: string | null;
  ship_to_name: string | null;
  ship_to_address: string | null;
  ship_to_country: string | null;
  cod_amount: number | null;
  cod_currency: string | null;
  cod_status: string;
  status: string;
  priority: string;
  total_quantity: number;
  shipped_date: string | null;
  created_at: string;
  lines: {
    id: string;
    product_id: string;
    sku: string;
    product_name: string;
    quantity: number;
    quantity_picked: number;
    pick_status: string;
    allocations: {
      location_code: string | null;
      lot_number: string;
      quantity_allocated: number;
      quantity_picked: number;
    }[];
  }[];
}