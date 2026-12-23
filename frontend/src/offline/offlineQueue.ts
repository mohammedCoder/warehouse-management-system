export type OfflineActionStatus =
  | "pending"
  | "syncing"
  | "synced"
  | "conflict"
  | "failed";

export interface OfflineAction {
  id: string;
  actorId: string;
  path: string;
  method: string;
  body: string;
  createdAt: number;
  updatedAt: number;
  status: OfflineActionStatus;
  lastError: string | null;
}

const databaseName = "wms-offline-queue";
const storeName = "actions";
const queueChangedEvent = "wms-offline-queue-changed";

function openDatabase(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(databaseName, 1);
    request.onupgradeneeded = () => {
      const store = request.result.createObjectStore(storeName, { keyPath: "id" });
      store.createIndex("actorId", "actorId");
      store.createIndex("createdAt", "createdAt");
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error("Could not open offline storage"));
  });
}

function changed() {
  window.dispatchEvent(new Event(queueChangedEvent));
}

function transactionDone(transaction: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    transaction.oncomplete = () => resolve();
    transaction.onerror = () =>
      reject(transaction.error ?? new Error("Offline storage transaction failed"));
    transaction.onabort = () =>
      reject(transaction.error ?? new Error("Offline storage transaction was aborted"));
  });
}

export async function listOfflineActions(actorId: string): Promise<OfflineAction[]> {
  const db = await openDatabase();
  try {
    const transaction = db.transaction(storeName, "readonly");
    const done = transactionDone(transaction);
    const request = transaction.objectStore(storeName).index("actorId").getAll(actorId);
    const actions = await new Promise<OfflineAction[]>((resolve, reject) => {
      request.onsuccess = () => resolve(request.result as OfflineAction[]);
      request.onerror = () =>
        reject(request.error ?? new Error("Could not read offline actions"));
    });
    await done;
    return actions.sort((left, right) => left.createdAt - right.createdAt);
  } finally {
    db.close();
  }
}

export async function enqueueOfflineAction(input: {
  actorId: string;
  path: string;
  method: string;
  body: string;
}): Promise<OfflineAction> {
  const db = await openDatabase();
  try {
    const transaction = db.transaction(storeName, "readwrite");
    const done = transactionDone(transaction);
    const store = transaction.objectStore(storeName);
    const existing = await new Promise<OfflineAction[]>((resolve, reject) => {
      const request = store.index("actorId").getAll(input.actorId);
      request.onsuccess = () => resolve(request.result as OfflineAction[]);
      request.onerror = () =>
        reject(request.error ?? new Error("Could not check the offline queue"));
    });
    const duplicate = existing.find(
      (action) =>
        action.path === input.path &&
        action.method === input.method &&
        action.body === input.body &&
        action.status === "pending",
    );
    if (duplicate) {
      await done;
      return duplicate;
    }

    const now = Date.now();
    const action: OfflineAction = {
      ...input,
      id: crypto.randomUUID(),
      createdAt: now,
      updatedAt: now,
      status: "pending",
      lastError: null,
    };
    store.add(action);
    await done;
    changed();
    return action;
  } finally {
    db.close();
  }
}

export async function updateOfflineAction(
  action: OfflineAction,
  status: OfflineActionStatus,
  lastError: string | null = null,
): Promise<void> {
  const db = await openDatabase();
  try {
    const transaction = db.transaction(storeName, "readwrite");
    const done = transactionDone(transaction);
    transaction.objectStore(storeName).put({
      ...action,
      status,
      lastError,
      updatedAt: Date.now(),
    } satisfies OfflineAction);
    await done;
    changed();
  } finally {
    db.close();
  }
}

export async function pruneOfflineActions(): Promise<void> {
  const db = await openDatabase();
  try {
    const transaction = db.transaction(storeName, "readwrite");
    const done = transactionDone(transaction);
    const store = transaction.objectStore(storeName);
    const actions = await new Promise<OfflineAction[]>((resolve, reject) => {
      const request = store.getAll();
      request.onsuccess = () => resolve(request.result as OfflineAction[]);
      request.onerror = () => reject(request.error ?? new Error("Could not prune offline actions"));
    });
    const cutoff = Date.now() - 14 * 24 * 60 * 60 * 1000;
    for (const action of actions) {
      if (action.status === "synced" && action.updatedAt < cutoff) {
        store.delete(action.id);
      } else if (action.status === "pending" && action.createdAt < cutoff) {
        store.put({
          ...action,
          status: "failed",
          lastError: "Expired after 14 days; review this action with a supervisor.",
          updatedAt: Date.now(),
        } satisfies OfflineAction);
      }
    }
    await done;
  } finally {
    db.close();
  }
}

export const offlineQueueChangedEvent = queueChangedEvent;
