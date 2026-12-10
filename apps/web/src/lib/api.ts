import {
  getDesktopEngineConnection,
  type DesktopEngineConnection,
} from "@/lib/desktop-bridge";
import type {
  AttemptSubmissionResponse,
  AuthTokenResponse,
  BackupImportSummaryResponse,
  ConfidenceLevel,
  DeviceType,
  DoubtListResponse,
  DoubtStatus,
  EvaluateSummaryResponse,
  ExperienceLevel,
  FSRSRating,
  LearnerDoubtRead,
  NodeStudyCycleResponse,
  PortableBackupPayload,
  PretestAnchorResponse,
  PretestGenerateResponse,
  PythonSandboxResponse,
  RetentionDashboardResponse,
  ReviewEvaluateAnswerResponse,
  ReviewEvaluateObjectiveResponse,
  ReviewGradeResponse,
  ReviewQueueResponse,
  RoadmapGraphResponse,
  RuntimeConfigRead,
  RuntimeConfigUpdateRequest,
  ScienceRef,
  SqlSandboxResponse,
  StudyCalendarResponse,
  StudyTimeLogRead,
  StudyTimeSource,
  SummaryJobStatusResponse,
  TutorChatResponse,
  TutorChatTurn,
  TutorCitationRead,
  TutorProvider,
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

let resolvedDesktopConn: DesktopEngineConnection | null = null;

export function getApiBaseUrl(): string {
  if (resolvedDesktopConn?.baseUrl) {
    return resolvedDesktopConn.baseUrl;
  }
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim();
  return configured ? configured.replace(/\/+$/, "") : DEFAULT_API_URL;
}

async function resolveApiConnection(): Promise<DesktopEngineConnection> {
  if (resolvedDesktopConn) {
    return resolvedDesktopConn;
  }
  const desktopConn = await getDesktopEngineConnection();
  if (desktopConn) {
    resolvedDesktopConn = desktopConn;
    return desktopConn;
  }
  return {
    baseUrl: getApiBaseUrl(),
    token: "",
  };
}

function buildHeaders(
  ipcToken: string,
  authToken?: string | null,
  includeJsonContentType = true
): Record<string, string> {
  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  if (includeJsonContentType) {
    headers["Content-Type"] = "application/json";
  }
  if (ipcToken) {
    headers["X-BCL-Desktop-Token"] = ipcToken;
  }
  if (authToken && authToken !== "local-single-user") {
    headers.Authorization = `Bearer ${authToken}`;
  }
  return headers;
}

async function apiFetch(
  path: string,
  options: {
    method?: string;
    token?: string | null;
    body?: unknown;
    cache?: RequestCache;
    signal?: AbortSignal;
  } = {}
): Promise<Response> {
  const conn = await resolveApiConnection();
  const hasBody = options.body !== undefined;
  return fetch(`${conn.baseUrl}${path}`, {
    method: options.method ?? "GET",
    headers: buildHeaders(conn.token, options.token, hasBody),
    body: hasBody ? JSON.stringify(options.body) : undefined,
    cache: options.cache,
    signal: options.signal,
  });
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
  const startedAt = performance.now();

  const [healthRes, roadmapRes, scienceRes] = await Promise.all([
    apiFetch("/health", { cache: "no-store", signal }),
    apiFetch("/api/v1/roadmap", { cache: "no-store", signal }),
    apiFetch("/api/v1/science", { cache: "no-store", signal }),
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
  const res = await apiFetch("/api/v1/auth/register", {
    method: "POST",
    body: payload,
  });
  return parseOrThrow<AuthTokenResponse>(res);
}

export async function updateOnboardingLevel(params: {
  token: string;
  experienceLevel: ExperienceLevel;
  name?: string;
}): Promise<UserOnboardingResponse> {
  const res = await apiFetch("/api/v1/auth/me/onboarding", {
    method: "PATCH",
    token: params.token,
    body: {
      experience_level: params.experienceLevel,
      ...(params.name ? { name: params.name } : {}),
    },
  });
  return parseOrThrow<UserOnboardingResponse>(res);
}

export async function loginLearner(payload: {
  email: string;
  password: string;
}): Promise<AuthTokenResponse> {
  const res = await apiFetch("/api/v1/auth/login", {
    method: "POST",
    body: payload,
  });
  return parseOrThrow<AuthTokenResponse>(res);
}

export async function fetchCurrentUser(token: string): Promise<UserProfile> {
  const res = await apiFetch("/api/v1/auth/me", {
    token,
    cache: "no-store",
  });
  return parseOrThrow<UserProfile>(res);
}

export async function resetCurrentUserProfile(
  token?: string | null
): Promise<UserProfile> {
  const res = await apiFetch("/api/v1/auth/me/reset", {
    method: "POST",
    token,
  });
  return parseOrThrow<UserProfile>(res);
}

export async function fetchRoadmapGraph(
  token?: string | null,
  signal?: AbortSignal
): Promise<RoadmapGraphResponse> {
  const res = await apiFetch("/api/v1/roadmap", {
    token,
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
  const res = await apiFetch(
    `/api/v1/study/${encodeURIComponent(slug)}/units`,
    {
      token,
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
  const res = await apiFetch(
    `/api/v1/study/units/${encodeURIComponent(params.unitId)}/attempts`,
    {
      method: "POST",
      token: params.token,
      body: {
        user_answer: params.userAnswer,
        confidence_level: params.confidenceLevel,
        device_type: params.deviceType ?? detectDeviceType(),
      },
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
  const res = await apiFetch("/api/v1/study/evaluate-summary", {
    method: "POST",
    token: params.token,
    body: {
      unit_id: params.unitId,
      node_slug: params.nodeSlug,
      summary_text: params.summaryText,
      confidence_level: params.confidenceLevel,
      device_type: params.deviceType ?? detectDeviceType(),
    },
  });
  return parseOrThrow<EvaluateSummaryResponse>(res);
}

export async function requestPretestAnchor(params: {
  unitId: string;
  questionId: string;
  questionPrompt?: string;
  token?: string | null;
}): Promise<PretestAnchorResponse> {
  const res = await apiFetch("/api/v1/study/pretest-anchor", {
    method: "POST",
    token: params.token,
    body: {
      unit_id: params.unitId,
      question_id: params.questionId,
      question_prompt: params.questionPrompt ?? null,
    },
  });
  return parseOrThrow<PretestAnchorResponse>(res);
}

export async function generatePretestVariant(params: {
  unitId: string;
  token?: string | null;
  avoidPrompts?: string[];
}): Promise<PretestGenerateResponse> {
  const res = await apiFetch("/api/v1/study/pretest/generate", {
    method: "POST",
    token: params.token,
    body: {
      unit_id: params.unitId,
      avoid_prompts: params.avoidPrompts ?? [],
    },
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
  const res = await apiFetch(`/api/v1/review/queue?${search.toString()}`, {
    token: params.token,
    cache: "no-store",
    signal: params.signal,
  });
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
  const res = await apiFetch("/api/v1/review/grade", {
    method: "POST",
    token: params.token,
    body: {
      unit_id: params.unitId,
      rating: params.rating,
      confidence_level: params.confidenceLevel,
      user_answer: params.userAnswer ?? {},
      device_type: params.deviceType ?? detectDeviceType(),
    },
  });
  return parseOrThrow<ReviewGradeResponse>(res);
}

export async function evaluateObjectiveReviewCard(params: {
  token: string;
  unitId: string;
  confidenceLevel: ConfidenceLevel;
  questionId?: string | null;
  selectedOptionId?: string | null;
  blanks?: Record<string, string>;
  deviceType?: DeviceType;
}): Promise<ReviewEvaluateObjectiveResponse> {
  const res = await apiFetch("/api/v1/review/evaluate-objective", {
    method: "POST",
    token: params.token,
    body: {
      unit_id: params.unitId,
      confidence_level: params.confidenceLevel,
      question_id: params.questionId ?? null,
      selected_option_id: params.selectedOptionId ?? null,
      blanks: params.blanks ?? {},
      device_type: params.deviceType ?? detectDeviceType(),
    },
  });
  return parseOrThrow<ReviewEvaluateObjectiveResponse>(res);
}

export async function evaluateDiscursiveReviewAnswer(params: {
  token: string;
  unitId: string;
  userAnswerText: string;
  confidenceLevel: ConfidenceLevel;
  deviceType?: DeviceType;
}): Promise<ReviewEvaluateAnswerResponse> {
  const res = await apiFetch("/api/v1/review/evaluate-answer", {
    method: "POST",
    token: params.token,
    body: {
      unit_id: params.unitId,
      user_answer_text: params.userAnswerText,
      confidence_level: params.confidenceLevel,
      device_type: params.deviceType ?? detectDeviceType(),
    },
  });
  return parseOrThrow<ReviewEvaluateAnswerResponse>(res);
}

export async function fetchRetentionDashboard(
  token: string,
  signal?: AbortSignal
): Promise<RetentionDashboardResponse> {
  const res = await apiFetch("/api/v1/dashboard/retention", {
    token,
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
  const res = await apiFetch(`/api/v1/calendar${qs ? `?${qs}` : ""}`, {
    token: params.token,
    cache: "no-store",
    signal: params.signal,
  });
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
  const res = await apiFetch("/api/v1/calendar/sessions", {
    method: "POST",
    token: params.token,
    body: {
      study_date: params.studyDate,
      duration_minutes: params.durationMinutes,
      source: params.source ?? "manual",
      node_slug: params.nodeSlug?.trim() || null,
      notes: params.notes?.trim() || null,
    },
  });
  return parseOrThrow<StudyTimeLogRead>(res);
}

export async function deleteStudySessionLog(params: {
  token: string;
  sessionId: string;
}): Promise<void> {
  const res = await apiFetch(`/api/v1/calendar/sessions/${params.sessionId}`, {
    method: "DELETE",
    token: params.token,
  });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
}

export async function fetchTutorStatus(
  signal?: AbortSignal
): Promise<TutorRuntimeStatusResponse> {
  const res = await apiFetch("/api/v1/tutor/status", {
    cache: "no-store",
    signal,
  });
  return parseOrThrow<TutorRuntimeStatusResponse>(res);
}

export interface TutorStreamMeta {
  provider: TutorProvider;
  model_used: string;
  socratic_mode: boolean;
  mcp_tools_used: string[];
  citations: TutorCitationRead[];
  follow_up_suggestions: string[];
}

export async function askConceptTutor(params: {
  token?: string | null;
  nodeSlug: string;
  unitType: string;
  focusTerm?: string | null;
  question: string;
  history: TutorChatTurn[];
}): Promise<TutorChatResponse> {
  const res = await apiFetch("/api/v1/tutor/chat", {
    method: "POST",
    token: params.token,
    body: {
      node_slug: params.nodeSlug,
      unit_type: params.unitType,
      focus_term: params.focusTerm ?? null,
      question: params.question,
      history: params.history,
    },
  });
  return parseOrThrow<TutorChatResponse>(res);
}

export async function askConceptTutorStream(params: {
  token?: string | null;
  nodeSlug: string;
  unitType: string;
  focusTerm?: string | null;
  question: string;
  history: TutorChatTurn[];
  signal?: AbortSignal;
  onMeta?: (meta: TutorStreamMeta) => void;
  onDelta?: (delta: string) => void;
}): Promise<TutorChatResponse> {
  const res = await apiFetch("/api/v1/tutor/chat/stream", {
    method: "POST",
    token: params.token,
    signal: params.signal,
    body: {
      node_slug: params.nodeSlug,
      unit_type: params.unitType,
      focus_term: params.focusTerm ?? null,
      question: params.question,
      history: params.history,
    },
  });

  if (!res.ok) {
    return parseOrThrow<TutorChatResponse>(res);
  }
  if (!res.body) {
    return askConceptTutor(params);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let accumulated = "";
  let latestMeta = null as TutorStreamMeta | null;
  let finalPayload = null as TutorChatResponse | null;

  const processBlock = (block: string) => {
    const lines = block.split("\n");
    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line.startsWith("data:")) continue;
      const jsonStr = line.slice(5).trim();
      if (!jsonStr) continue;
      const parsed = JSON.parse(jsonStr) as Record<string, unknown>;
      if (parsed.type === "meta") {
        latestMeta = {
          provider: parsed.provider as TutorProvider,
          model_used: String(parsed.model_used ?? ""),
          socratic_mode: Boolean(parsed.socratic_mode),
          mcp_tools_used: (parsed.mcp_tools_used as string[]) ?? [],
          citations: (parsed.citations as TutorCitationRead[]) ?? [],
          follow_up_suggestions:
            (parsed.follow_up_suggestions as string[]) ?? [],
        };
        params.onMeta?.(latestMeta);
      } else if (parsed.type === "delta") {
        const piece = String(parsed.content ?? "");
        if (piece) {
          accumulated += piece;
          params.onDelta?.(piece);
        }
      } else if (parsed.type === "done") {
        finalPayload = {
          answer: String(parsed.answer ?? accumulated),
          provider: (parsed.provider as TutorProvider) ??
            latestMeta?.provider ??
            "deterministic_rag",
          model_used: String(
            parsed.model_used ?? latestMeta?.model_used ?? ""
          ),
          socratic_mode: Boolean(
            parsed.socratic_mode ?? latestMeta?.socratic_mode
          ),
          mcp_tools_used:
            (parsed.mcp_tools_used as string[]) ??
            latestMeta?.mcp_tools_used ??
            [],
          citations:
            (parsed.citations as TutorCitationRead[]) ??
            latestMeta?.citations ??
            [],
          follow_up_suggestions:
            (parsed.follow_up_suggestions as string[]) ??
            latestMeta?.follow_up_suggestions ??
            [],
        };
      }
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";
    for (const part of parts) {
      if (part.trim()) processBlock(part);
    }
  }
  buffer += decoder.decode();
  if (buffer.trim()) {
    processBlock(buffer);
  }

  if (finalPayload) {
    return finalPayload;
  }

  return {
    answer: accumulated.trim(),
    provider: latestMeta?.provider ?? "deterministic_rag",
    model_used: latestMeta?.model_used ?? "pgvector-grounded-synthesis",
    socratic_mode: latestMeta?.socratic_mode ?? false,
    mcp_tools_used: latestMeta?.mcp_tools_used ?? [],
    citations: latestMeta?.citations ?? [],
    follow_up_suggestions: latestMeta?.follow_up_suggestions ?? [],
  };
}

export async function fetchRuntimeConfig(
  signal?: AbortSignal
): Promise<RuntimeConfigRead> {
  const res = await apiFetch("/api/v1/system/runtime-config", {
    cache: "no-store",
    signal,
  });
  return parseOrThrow<RuntimeConfigRead>(res);
}

export async function updateRuntimeConfig(
  payload: RuntimeConfigUpdateRequest
): Promise<RuntimeConfigRead> {
  const res = await apiFetch("/api/v1/system/runtime-config", {
    method: "PATCH",
    body: payload,
  });
  return parseOrThrow<RuntimeConfigRead>(res);
}

export async function exportPortableBackup(
  token?: string | null
): Promise<PortableBackupPayload> {
  const res = await apiFetch("/api/v1/system/backup/export", {
    token,
    cache: "no-store",
  });
  return parseOrThrow<PortableBackupPayload>(res);
}

export async function importPortableBackup(
  payload: PortableBackupPayload,
  token?: string | null
): Promise<BackupImportSummaryResponse> {
  const res = await apiFetch("/api/v1/system/backup/import", {
    method: "POST",
    token,
    body: payload,
  });
  return parseOrThrow<BackupImportSummaryResponse>(res);
}

export async function fetchLearnerDoubts(
  token: string,
  signal?: AbortSignal
): Promise<DoubtListResponse> {
  const res = await apiFetch("/api/v1/doubts", {
    token,
    cache: "no-store",
    signal,
  });
  return parseOrThrow<DoubtListResponse>(res);
}

export async function createManualDoubt(params: {
  token: string;
  nodeSlug: string;
  unitType: string;
  conceptLabel: string;
  detail: string;
  personalNote?: string | null;
}): Promise<LearnerDoubtRead> {
  const res = await apiFetch("/api/v1/doubts", {
    method: "POST",
    token: params.token,
    body: {
      node_slug: params.nodeSlug,
      unit_type: params.unitType,
      concept_label: params.conceptLabel,
      detail: params.detail,
      personal_note: params.personalNote ?? null,
    },
  });
  return parseOrThrow<LearnerDoubtRead>(res);
}

export async function updateLearnerDoubt(params: {
  token: string;
  doubtId: string;
  status?: DoubtStatus;
  personalNote?: string | null;
}): Promise<LearnerDoubtRead> {
  const body: Record<string, unknown> = {};
  if (params.status !== undefined) body.status = params.status;
  if (params.personalNote !== undefined) body.personal_note = params.personalNote;

  const res = await apiFetch(
    `/api/v1/doubts/${encodeURIComponent(params.doubtId)}`,
    {
      method: "PATCH",
      token: params.token,
      body,
    }
  );
  return parseOrThrow<LearnerDoubtRead>(res);
}

export async function deleteLearnerDoubt(params: {
  token: string;
  doubtId: string;
}): Promise<void> {
  const res = await apiFetch(
    `/api/v1/doubts/${encodeURIComponent(params.doubtId)}`,
    {
      method: "DELETE",
      token: params.token,
    }
  );
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
}

export async function startSummaryGeneration(params: {
  token?: string | null;
  files: File[];
  discipline: string;
  examName: string;
  themesHint?: string;
  institution?: string;
  authorName?: string;
  authorGroup?: string;
  orderedBy?: string;
  questionsPerSection?: number;
  provider?: "ollama" | "openrouter";
}): Promise<SummaryJobStatusResponse> {
  const conn = await resolveApiConnection();
  const form = new FormData();
  for (const file of params.files) {
    form.append("files", file);
  }
  form.append("discipline", params.discipline);
  form.append("exam_name", params.examName);
  form.append("themes_hint", params.themesHint ?? "");
  form.append("institution", params.institution ?? "Faculdade de Medicina");
  form.append("author_name", params.authorName ?? "Pedro Paulo");
  form.append("author_group", params.authorGroup ?? "Turma 34");
  form.append("ordered_by", params.orderedBy ?? "");
  form.append("questions_per_section", String(params.questionsPerSection ?? 3));
  form.append("provider", params.provider ?? "openrouter");

  const res = await fetch(`${conn.baseUrl}/api/v1/summaries/generate`, {
    method: "POST",
    headers: buildHeaders(conn.token, params.token, false),
    body: form,
  });
  return parseOrThrow<SummaryJobStatusResponse>(res);
}

export async function fetchSummaryJobStatus(
  jobId: string,
  token?: string | null,
  signal?: AbortSignal
): Promise<SummaryJobStatusResponse> {
  const res = await apiFetch(`/api/v1/summaries/jobs/${encodeURIComponent(jobId)}`, {
    token,
    cache: "no-store",
    signal,
  });
  return parseOrThrow<SummaryJobStatusResponse>(res);
}

export async function fetchSummaryArtifactBlob(
  jobId: string,
  kind: "pdf" | "html",
  token?: string | null
): Promise<Blob> {
  const res = await apiFetch(
    `/api/v1/summaries/jobs/${encodeURIComponent(jobId)}/${kind}`,
    {
      token,
      cache: "no-store",
    }
  );
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  return res.blob();
}

export async function saveSummaryArtifactToPath(
  jobId: string,
  kind: "pdf" | "html",
  path: string,
  token?: string | null
): Promise<string> {
  const res = await apiFetch(
    `/api/v1/summaries/jobs/${encodeURIComponent(jobId)}/save`,
    {
      method: "POST",
      token,
      body: { kind, path },
    }
  );
  const data = await parseOrThrow<{ saved_path: string }>(res);
  return data.saved_path;
}

export async function runPythonSandbox(
  code: string,
  unitId?: string | null
): Promise<PythonSandboxResponse> {
  const res = await apiFetch("/api/v1/study/run-python", {
    method: "POST",
    body: { code, unit_id: unitId ?? null },
  });
  return parseOrThrow<PythonSandboxResponse>(res);
}

export async function runSqlSandbox(
  sql: string
): Promise<SqlSandboxResponse> {
  const res = await apiFetch("/api/v1/study/run-sql", {
    method: "POST",
    body: { sql },
  });
  return parseOrThrow<SqlSandboxResponse>(res);
}

export async function exportStudyNotebook(
  format: "markdown" | "pdf",
  token?: string | null
): Promise<{ blob: Blob; filename: string }> {
  const res = await apiFetch(
    `/api/v1/study/notebook/export?format=${encodeURIComponent(format)}`,
    {
      token,
      cache: "no-store",
    }
  );
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  const disp = res.headers.get("Content-Disposition") ?? "";
  const match = /filename="?([^";]+)"?/i.exec(disp);
  const ext = format === "pdf" ? "pdf" : "md";
  const fallbackName = `caderno-estudos-bcl-${new Date().toISOString().slice(0, 10)}.${ext}`;
  return {
    blob: await res.blob(),
    filename: match?.[1] ?? fallbackName,
  };
}
