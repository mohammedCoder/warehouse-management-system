import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { APIError, api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import {
  listOfflineActions,
  offlineQueueChangedEvent,
  pruneOfflineActions,
  updateOfflineAction,
  type OfflineAction,
} from "./offlineQueue";

interface OfflineQueueContextValue {
  actions: OfflineAction[];
  online: boolean;
  syncing: boolean;
  syncError: string | null;
  sync: () => Promise<void>;
}

const OfflineQueueContext = createContext<OfflineQueueContextValue | null>(null);

export function OfflineSyncProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [actions, setActions] = useState<OfflineAction[]>([]);
  const [online, setOnline] = useState(navigator.onLine);
  const [syncing, setSyncing] = useState(false);
  const [syncError, setSyncError] = useState<string | null>(null);
  const syncLock = useRef(false);

  const refresh = useCallback(async () => {
    if (!user) {
      setActions([]);
      return;
    }
    try {
      await pruneOfflineActions();
      setActions(await listOfflineActions(user.id));
      setSyncError(null);
    } catch (cause) {
      setSyncError(cause instanceof Error ? cause.message : "Could not read the offline queue.");
    }
  }, [user]);

  const sync = useCallback(async () => {
    if (!user || !navigator.onLine || syncLock.current) return;
    syncLock.current = true;
    setSyncing(true);
    setSyncError(null);
    try {
      const queued = await listOfflineActions(user.id);
      for (const action of queued) {
        if (action.status !== "pending" && action.status !== "syncing") continue;
        await updateOfflineAction(action, "syncing");
        try {
          await api(action.path, {
            method: action.method,
            body: action.body,
          });
          await updateOfflineAction(action, "synced");
          window.dispatchEvent(new Event("wms-offline-action-synced"));
        } catch (cause) {
          if (!navigator.onLine || cause instanceof TypeError) {
            await updateOfflineAction(action, "pending");
            break;
          }
          if (cause instanceof APIError) {
            if (
              cause.status === 401 ||
              cause.status === 408 ||
              cause.status === 425 ||
              cause.status === 429 ||
              cause.status >= 500
            ) {
              const message =
                cause.status === 401
                  ? "offline.reauthenticate"
                  : `offline.retryable:${cause.status}`;
              await updateOfflineAction(action, "pending", message);
              break;
            }
            const status = cause.status === 409 ? "conflict" : "failed";
            await updateOfflineAction(action, status, cause.message);
          } else {
            const message =
              cause instanceof Error ? cause.message : "Unexpected synchronization failure.";
            await updateOfflineAction(action, "failed", message);
          }
        }
      }
      await refresh();
    } catch (cause) {
      setSyncError(cause instanceof Error ? cause.message : "Could not synchronize offline actions.");
    } finally {
      setSyncing(false);
      syncLock.current = false;
    }
  }, [refresh, user]);

  useEffect(() => {
    void refresh();
    const onChanged = () => void refresh();
    const onOnline = () => {
      setOnline(true);
      void sync();
    };
    const onOffline = () => setOnline(false);
    window.addEventListener(offlineQueueChangedEvent, onChanged);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener(offlineQueueChangedEvent, onChanged);
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, [refresh, sync]);

  useEffect(() => {
    if (user && online) void sync();
  }, [online, sync, user]);

  return (
    <OfflineQueueContext.Provider value={{ actions, online, syncing, syncError, sync }}>
      {children}
    </OfflineQueueContext.Provider>
  );
}

export function useOfflineQueue() {
  const context = useContext(OfflineQueueContext);
  if (!context) throw new Error("useOfflineQueue must be used within OfflineSyncProvider");
  return context;
}
