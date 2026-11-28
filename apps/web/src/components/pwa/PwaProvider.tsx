"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { QueryClient } from "@tanstack/react-query";
import { PersistQueryClientProvider } from "@tanstack/react-query-persist-client";
import { useAuth } from "@/lib/auth-context";
import { isTauriDesktop } from "@/lib/desktop-bridge";
import {
  createIdbQueryPersister,
  flushOfflineReviewOutbox,
  getPendingOfflineGrades,
} from "@/lib/offline-store";

interface PwaContextValue {
  swRegistered: boolean;
  pendingSyncCount: number;
  isSyncing: boolean;
  refreshPendingCount: () => Promise<void>;
  syncOfflineGrades: () => Promise<number>;
}

const PwaContext = createContext<PwaContextValue>({
  swRegistered: false,
  pendingSyncCount: 0,
  isSyncing: false,
  refreshPendingCount: async () => {},
  syncOfflineGrades: async () => 0,
});

function PwaSyncController({ children }: { children: React.ReactNode }) {
  const { token } = useAuth();
  const [swRegistered, setSwRegistered] = useState(false);
  const [pendingSyncCount, setPendingSyncCount] = useState(0);
  const [isSyncing, setIsSyncing] = useState(false);

  const refreshPendingCount = useCallback(async () => {
    const list = await getPendingOfflineGrades();
    setPendingSyncCount(list.length);
  }, []);

  const syncOfflineGrades = useCallback(async (): Promise<number> => {
    if (!token || typeof navigator === "undefined" || !navigator.onLine) {
      await refreshPendingCount();
      return 0;
    }
    setIsSyncing(true);
    try {
      const { synced, remaining } = await flushOfflineReviewOutbox(token);
      setPendingSyncCount(remaining);
      return synced;
    } finally {
      setIsSyncing(false);
    }
  }, [token, refreshPendingCount]);

  useEffect(() => {
    if (typeof window === "undefined") return;

    if (isTauriDesktop()) {
      // Native desktop shell serves embedded assets directly from Rust; disable web SW
      if ("serviceWorker" in navigator) {
        navigator.serviceWorker
          .getRegistrations()
          .then((regs) => {
            regs.forEach((reg) => void reg.unregister());
          })
          .catch(() => {});
      }
      setSwRegistered(false);
    } else if ("serviceWorker" in navigator) {
      navigator.serviceWorker
        .register("/sw.js", { scope: "/" })
        .then((registration) => {
          setSwRegistered(true);
          void registration.update();
        })
        .catch(() => setSwRegistered(false));
    }

    void refreshPendingCount();
  }, [refreshPendingCount]);

  useEffect(() => {
    if (!token) return;
    void syncOfflineGrades();

    const handleOnline = () => {
      void syncOfflineGrades();
    };
    window.addEventListener("online", handleOnline);
    return () => window.removeEventListener("online", handleOnline);
  }, [token, syncOfflineGrades]);

  const value = useMemo<PwaContextValue>(
    () => ({
      swRegistered,
      pendingSyncCount,
      isSyncing,
      refreshPendingCount,
      syncOfflineGrades,
    }),
    [
      swRegistered,
      pendingSyncCount,
      isSyncing,
      refreshPendingCount,
      syncOfflineGrades,
    ]
  );

  return <PwaContext.Provider value={value}>{children}</PwaContext.Provider>;
}

export function PwaProvider({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            gcTime: 1000 * 60 * 60 * 24,
            staleTime: 1000 * 30,
            retry: 1,
          },
        },
      })
  );

  const [persister] = useState(() => createIdbQueryPersister());

  return (
    <PersistQueryClientProvider
      client={queryClient}
      persistOptions={{
        persister,
        maxAge: 1000 * 60 * 60 * 24,
      }}
    >
      <PwaSyncController>{children}</PwaSyncController>
    </PersistQueryClientProvider>
  );
}

export function usePwaStatus(): PwaContextValue {
  return useContext(PwaContext);
}
