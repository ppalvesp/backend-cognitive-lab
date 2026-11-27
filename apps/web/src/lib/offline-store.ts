import { del, get, set } from "idb-keyval";
import type {
  PersistedClient,
  Persister,
} from "@tanstack/react-query-persist-client";
import { submitReviewGrade } from "@/lib/api";
import type {
  ConfidenceLevel,
  DeviceType,
  FSRSRating,
  ReviewQueueResponse,
} from "@/lib/types";

const QUERY_CACHE_IDB_KEY = "backend_lab_tanstack_query_cache_v1";
const REVIEW_QUEUE_IDB_KEY = "backend_lab_cached_review_queue_v1";
const REVIEW_OUTBOX_IDB_KEY = "backend_lab_offline_review_outbox_v1";

export interface PendingOfflineGrade {
  id: string;
  unitId: string;
  nodeSlug: string;
  rating: FSRSRating;
  confidenceLevel: ConfidenceLevel;
  userAnswer: Record<string, unknown>;
  deviceType: DeviceType;
  queuedAt: string;
}

export function createIdbQueryPersister(): Persister {
  return {
    persistClient: async (client: PersistedClient) => {
      try {
        await set(QUERY_CACHE_IDB_KEY, client);
      } catch {
        // Ignore IndexedDB quota/private mode errors
      }
    },
    restoreClient: async () => {
      try {
        return await get<PersistedClient>(QUERY_CACHE_IDB_KEY);
      } catch {
        return undefined;
      }
    },
    removeClient: async () => {
      try {
        await del(QUERY_CACHE_IDB_KEY);
      } catch {
        // Ignore
      }
    },
  };
}

export async function saveCachedReviewQueue(
  queue: ReviewQueueResponse
): Promise<void> {
  try {
    await set(REVIEW_QUEUE_IDB_KEY, queue);
  } catch {
    // Ignore
  }
}

export async function loadCachedReviewQueue(): Promise<ReviewQueueResponse | null> {
  try {
    const cached = await get<ReviewQueueResponse>(REVIEW_QUEUE_IDB_KEY);
    return cached ?? null;
  } catch {
    return null;
  }
}

export async function getPendingOfflineGrades(): Promise<
  PendingOfflineGrade[]
> {
  try {
    const list = await get<PendingOfflineGrade[]>(REVIEW_OUTBOX_IDB_KEY);
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

export async function enqueueOfflineReviewGrade(
  entry: Omit<PendingOfflineGrade, "id" | "queuedAt">
): Promise<PendingOfflineGrade> {
  const existing = await getPendingOfflineGrades();
  const created: PendingOfflineGrade = {
    ...entry,
    id: `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    queuedAt: new Date().toISOString(),
  };
  await set(REVIEW_OUTBOX_IDB_KEY, [...existing, created]);
  return created;
}

export async function flushOfflineReviewOutbox(
  token: string
): Promise<{ synced: number; remaining: number }> {
  const pending = await getPendingOfflineGrades();
  if (pending.length === 0) {
    return { synced: 0, remaining: 0 };
  }

  const unsynced: PendingOfflineGrade[] = [];
  let synced = 0;

  for (const item of pending) {
    try {
      await submitReviewGrade({
        token,
        unitId: item.unitId,
        rating: item.rating,
        confidenceLevel: item.confidenceLevel,
        userAnswer: item.userAnswer,
        deviceType: item.deviceType,
      });
      synced += 1;
    } catch {
      unsynced.push(item);
    }
  }

  await set(REVIEW_OUTBOX_IDB_KEY, unsynced);
  return { synced, remaining: unsynced.length };
}
