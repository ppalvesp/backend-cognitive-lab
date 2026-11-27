import type {
  AttemptSubmissionResponse,
  AuthTokenResponse,
  ConfidenceLevel,
  DeviceType,
  EvaluateSummaryResponse,
  ExperienceLevel,
  FSRSRating,
  NodeStudyCycleResponse,
  PretestAnchorResponse,
  PretestGenerateResponse,
  RetentionDashboardResponse,
  ReviewGradeResponse,
  ReviewQueueResponse,
  RoadmapGraphResponse,
  ScienceRef,
  StudyCalendarResponse,
  StudyTimeLogRead,
  StudyTimeSource,
  TutorChatResponse,
  TutorChatTurn,
  TutorRuntimeStatusResponse,
  UserOnboardingResponse,
  UserProfile,
} from "@/lib/types";

export interface HealthStatusPayload {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  database: "connected" | "disconnected";
  pgvector_enabled: boolean;
  timestamp: string;
}

export interface RoadmapSummaryStats {
  total_nodes: number;
  total_seeded_units: number;
  phases_count: number;
  science_refs_count: number;
}

const DEFAULT_API_URL = "http://localhost:8000";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim();
  return configured ? configured.replace(/\/+$/, "") : DEFAULT_API_URL;
}

function authHeaders(token?: string | null): HeadersInit {
  const headers: Record<string, string> = {
    Accept: "application/json",
    "Content-Type": "application/json",
  };
  if (token && token !== "local-single-user") {
    headers.Authorization = `Bearer ${token}`;
  }
  return headers;
}

async function parseOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = `HTTP ${response.status}`;
    try {
      const errJson = (await response.json()) as { detail?: string };
      if (typeof errJson.detail === "string") {
        detail = errJson.detail;
      }
    } catch {
      // Keep fallback status detail
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export function detectDeviceType(): DeviceType {
  if (typeof window !== "undefined" && window.innerWidth < 768) {
    return "mobile";
  }
  return "desktop";
}

export async function fetchPlatformTelemetry(signal?: AbortSignal): Promise<{
  health: HealthStatusPayload;
  stats: RoadmapSummaryStats;
  latencyMs: number;
}> {
  const baseUrl = getApiBaseUrl();
  const startedAt = performance.now();

  const [healthRes, roadmapRes, scienceRes] = await Promise.all([
    fetch(`${baseUrl}/health`, {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal,
    }),
    fetch(`${baseUrl}/api/v1/roadmap`, {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal,
    }),
    fetch(`${baseUrl}/api/v1/science`, {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal,
    }),
  ]);

  const health = await parseOrThrow<HealthStatusPayload>(healthRes);
  const roadmap = await parseOrThrow<RoadmapGraphResponse>(roadmapRes);
  const science = await parseOrThrow<ScienceRef[]>(scienceRes);

  const latencyMs = Math.max(1, Math.round(performance.now() - startedAt));
  return {
    health,
    stats: {
      total_nodes: roadmap.total_nodes,
      total_seeded_units: roadmap.total_seeded_units,
      phases_count: roadmap.phases.length,
      science_refs_count: science.length,
    },
    latencyMs,
  };
}

export async function registerLearner(payload: {
  email: string;
  password: string;
  name: string;
  experience_level?: ExperienceLevel;
  onboarding_completed?: boolean;
}): Promise<AuthTokenResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/auth/register`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify(payload),
  });
  return parseOrThrow<AuthTokenResponse>(res);
}

export async function updateOnboardingLevel(params: {
  token: string;
  experienceLevel: ExperienceLevel;
  name?: string;
}): Promise<UserOnboardingResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/auth/me/onboarding`, {
    method: "PATCH",
    headers: authHeaders(params.token),
    body: JSON.stringify({
      experience_level: params.experienceLevel,
      ...(params.name ? { name: params.name } : {}),
    }),
  });
  return parseOrThrow<UserOnboardingResponse>(res);
}

export async function loginLearner(payload: {
  email: string;
  password: string;
}): Promise<AuthTokenResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/auth/login`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify(payload),
  });
  return parseOrThrow<AuthTokenResponse>(res);
}

export async function fetchCurrentUser(token: string): Promise<UserProfile> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/auth/me`, {
    method: "GET",
    headers: authHeaders(token),
    cache: "no-store",
  });
  return parseOrThrow<UserProfile>(res);
}

export async function resetCurrentUserProfile(
  token?: string | null
): Promise<UserProfile> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/auth/me/reset`, {
    method: "POST",
    headers: authHeaders(token),
  });
  return parseOrThrow<UserProfile>(res);
}

export async function fetchRoadmapGraph(
  token?: string | null,
  signal?: AbortSignal
): Promise<RoadmapGraphResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/roadmap`, {
    method: "GET",
    headers: authHeaders(token),
    cache: "no-store",
    signal,
  });
  return parseOrThrow<RoadmapGraphResponse>(res);
}

export async function fetchNodeStudyCycle(
  slug: string,
  token?: string | null,
  signal?: AbortSignal
): Promise<NodeStudyCycleResponse> {
  const res = await fetch(
    `${getApiBaseUrl()}/api/v1/study/${encodeURIComponent(slug)}/units`,
    {
      method: "GET",
      headers: authHeaders(token),
      cache: "no-store",
      signal,
    }
  );
  return parseOrThrow<NodeStudyCycleResponse>(res);
}

export async function submitStudyAttempt(params: {
  unitId: string;
  token: string;
  userAnswer: Record<string, unknown>;
  confidenceLevel: ConfidenceLevel;
  deviceType?: DeviceType;
}): Promise<AttemptSubmissionResponse> {
  const res = await fetch(
    `${getApiBaseUrl()}/api/v1/study/units/${encodeURIComponent(params.unitId)}/attempts`,
    {
      method: "POST",
      headers: authHeaders(params.token),
      body: JSON.stringify({
        user_answer: params.userAnswer,
        confidence_level: params.confidenceLevel,
        device_type: params.deviceType ?? detectDeviceType(),
      }),
    }
  );
  return parseOrThrow<AttemptSubmissionResponse>(res);
}

export async function evaluateBlindSummary(params: {
  unitId: string;
  nodeSlug: string;
  summaryText: string;
  confidenceLevel: ConfidenceLevel;
  token: string;
  deviceType?: DeviceType;
}): Promise<EvaluateSummaryResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/study/evaluate-summary`, {
    method: "POST",
    headers: authHeaders(params.token),
    body: JSON.stringify({
      unit_id: params.unitId,
      node_slug: params.nodeSlug,
      summary_text: params.summaryText,
      confidence_level: params.confidenceLevel,
      device_type: params.deviceType ?? detectDeviceType(),
    }),
  });
  return parseOrThrow<EvaluateSummaryResponse>(res);
}

export async function requestPretestAnchor(params: {
  unitId: string;
  questionId: string;
  questionPrompt?: string;
}): Promise<PretestAnchorResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/study/pretest-anchor`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({
      unit_id: params.unitId,
      question_id: params.questionId,
      question_prompt: params.questionPrompt ?? null,
    }),
  });
  return parseOrThrow<PretestAnchorResponse>(res);
}

export async function generatePretestVariant(params: {
  unitId: string;
  token?: string | null;
  avoidPrompts?: string[];
}): Promise<PretestGenerateResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/study/pretest/generate`, {
    method: "POST",
    headers: authHeaders(params.token),
    body: JSON.stringify({
      unit_id: params.unitId,
      avoid_prompts: params.avoidPrompts ?? [],
    }),
  });
  return parseOrThrow<PretestGenerateResponse>(res);
}

export async function fetchReviewQueue(params: {
  token: string;
  includeNew?: boolean;
  limit?: number;
  signal?: AbortSignal;
}): Promise<ReviewQueueResponse> {
  const search = new URLSearchParams({
    limit: String(params.limit ?? 20),
    include_new: String(Boolean(params.includeNew)),
  });
  const res = await fetch(
    `${getApiBaseUrl()}/api/v1/review/queue?${search.toString()}`,
    {
      method: "GET",
      headers: authHeaders(params.token),
      cache: "no-store",
      signal: params.signal,
    }
  );
  return parseOrThrow<ReviewQueueResponse>(res);
}

export async function submitReviewGrade(params: {
  token: string;
  unitId: string;
  rating: FSRSRating;
  confidenceLevel: ConfidenceLevel;
  userAnswer?: Record<string, unknown>;
  deviceType?: DeviceType;
}): Promise<ReviewGradeResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/review/grade`, {
    method: "POST",
    headers: authHeaders(params.token),
    body: JSON.stringify({
      unit_id: params.unitId,
      rating: params.rating,
      confidence_level: params.confidenceLevel,
      user_answer: params.userAnswer ?? {},
      device_type: params.deviceType ?? detectDeviceType(),
    }),
  });
  return parseOrThrow<ReviewGradeResponse>(res);
}

export async function fetchRetentionDashboard(
  token: string,
  signal?: AbortSignal
): Promise<RetentionDashboardResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/dashboard/retention`, {
    method: "GET",
    headers: authHeaders(token),
    cache: "no-store",
    signal,
  });
  return parseOrThrow<RetentionDashboardResponse>(res);
}

export async function fetchStudyCalendar(params: {
  token: string;
  year?: number;
  month?: number;
  signal?: AbortSignal;
}): Promise<StudyCalendarResponse> {
  const search = new URLSearchParams();
  if (params.year) search.set("year", String(params.year));
  if (params.month) search.set("month", String(params.month));
  const qs = search.toString();
  const res = await fetch(
    `${getApiBaseUrl()}/api/v1/calendar${qs ? `?${qs}` : ""}`,
    {
      method: "GET",
      headers: authHeaders(params.token),
      cache: "no-store",
      signal: params.signal,
    }
  );
  return parseOrThrow<StudyCalendarResponse>(res);
}

export async function createStudySessionLog(params: {
  token: string;
  studyDate: string;
  durationMinutes: number;
  source?: StudyTimeSource;
  nodeSlug?: string;
  notes?: string;
}): Promise<StudyTimeLogRead> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/calendar/sessions`, {
    method: "POST",
    headers: authHeaders(params.token),
    body: JSON.stringify({
      study_date: params.studyDate,
      duration_minutes: params.durationMinutes,
      source: params.source ?? "manual",
      node_slug: params.nodeSlug?.trim() || null,
      notes: params.notes?.trim() || null,
    }),
  });
  return parseOrThrow<StudyTimeLogRead>(res);
}

export async function deleteStudySessionLog(params: {
  token: string;
  sessionId: string;
}): Promise<void> {
  const res = await fetch(
    `${getApiBaseUrl()}/api/v1/calendar/sessions/${params.sessionId}`,
    {
      method: "DELETE",
      headers: authHeaders(params.token),
    }
  );
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
}

export async function fetchTutorStatus(
  signal?: AbortSignal
): Promise<TutorRuntimeStatusResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/tutor/status`, {
    method: "GET",
    cache: "no-store",
    signal,
  });
  return parseOrThrow<TutorRuntimeStatusResponse>(res);
}

export async function askConceptTutor(params: {
  token?: string | null;
  nodeSlug: string;
  unitType: string;
  focusTerm?: string | null;
  question: string;
  history: TutorChatTurn[];
}): Promise<TutorChatResponse> {
  const res = await fetch(`${getApiBaseUrl()}/api/v1/tutor/chat`, {
    method: "POST",
    headers: authHeaders(params.token),
    body: JSON.stringify({
      node_slug: params.nodeSlug,
      unit_type: params.unitType,
      focus_term: params.focusTerm ?? null,
      question: params.question,
      history: params.history,
    }),
  });
  return parseOrThrow<TutorChatResponse>(res);
}
