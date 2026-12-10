export type UnitType =
  | "pretest"
  | "worked_example"
  | "faded_example"
  | "blind_summary"
  | "debug_challenge";

export type ConfidenceLevel = "low" | "medium" | "high";
export type DeviceType = "desktop" | "mobile";
export type ExperienceLevel = "zero" | "beginner" | "intermediate";
export type FSRSRating = 1 | 2 | 3 | 4;
export type CardStateName = "new" | "learning" | "review" | "relearning";
export type MasteryStatus = "locked" | "available" | "in_progress" | "mastered";
export type CalibrationStatus =
  | "well_calibrated"
  | "illusion_of_competence"
  | "underconfident";

export interface UserProfile {
  id: string;
  email: string;
  name: string;
  experience_level: ExperienceLevel;
  onboarding_completed: boolean;
  created_at: string;
}

export interface UserOnboardingResponse {
  user: UserProfile;
  recommended_phase: number;
  recommended_start_slug: string;
  phase_0_unlocked: boolean;
  guidance_message: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  user: UserProfile;
}

export interface ScienceRef {
  id: string;
  authors: string;
  year: number;
  title: string;
  principle_tag: string;
  summary: string;
  ui_tip: string;
}

export interface RoadmapEdge {
  id: string;
  source: string;
  target: string;
}

export interface PhaseSummary {
  phase: number;
  title: string;
  total_nodes: number;
  seeded_nodes: number;
}

export interface RoadmapNodeSummary {
  id: string;
  slug: string;
  title: string;
  phase: number;
  description: string;
  prerequisites: string[];
  is_core: boolean;
  position_x: number;
  position_y: number;
  available_units_count: number;
  is_recommended_start: boolean;
  mastery_status: MasteryStatus;
}

export interface RoadmapGraphResponse {
  total_nodes: number;
  total_seeded_units: number;
  recommended_phase: number;
  recommended_start_slug: string;
  phase_0_unlocked: boolean;
  phases: PhaseSummary[];
  nodes: RoadmapNodeSummary[];
  edges: RoadmapEdge[];
}

export interface PretestOption {
  id: string;
  text: string;
}

export interface PretestQuestion {
  id: string;
  prompt: string;
  options: PretestOption[];
  correct_option_id: string;
  explanation: string;
}

export interface LineAnnotation {
  lines: string;
  note: string;
}

export interface FoundationLesson {
  concept: string;
  what_is_it: string;
  everyday_analogy?: string;
  why_it_matters?: string;
}

export interface ConceptGlossaryItem {
  term: string;
  title: string;
  match?: string;
  explanation: string;
  analogy?: string;
}

export interface FadedBlank {
  id: string;
  placeholder: string;
  expected_answers: string[];
  hint: string;
}

export interface DebugOption {
  id: string;
  diagnosis: string;
}

export interface LearningUnitRead {
  id: string;
  node_id: string;
  unit_type: UnitType;
  order_index: number;
  content_json: Record<string, unknown>;
  rubric_json: Record<string, unknown>;
  science_ref: ScienceRef | null;
}

export interface NodeStudyCycleResponse {
  node_id: string;
  slug: string;
  title: string;
  phase: number;
  description: string;
  pretest_completed: boolean;
  total_units: number;
  units: LearningUnitRead[];
}

export interface AttemptSubmissionResponse {
  attempt_id: string;
  unit_id: string;
  unit_type: UnitType;
  is_correct: boolean;
  score: number;
  confidence_level: ConfidenceLevel;
  calibration_alert: string | null;
  fsrs_state: CardStateName;
  due_date: string;
  feedback: Record<string, unknown>;
  created_at: string;
}

export interface ConceptBreakdownItem {
  concept_id: string;
  label: string;
  covered: boolean;
  evidence_or_gap: string;
}

export interface EvaluateSummaryResponse {
  attempt_id: string;
  unit_id: string;
  node_slug: string;
  score: number;
  passed: boolean;
  grader_mode:
    | "ollama_local_rag"
    | "openrouter_llm"
    | "deterministic_rubric_fallback";
  model_used: string;
  tutor_tone: "patient_mentor" | "standard_technical";
  concept_breakdown: ConceptBreakdownItem[];
  conceptual_gaps: string[];
  detected_misconceptions: string[];
  elaborative_follow_up: string;
  calibration_status: CalibrationStatus;
  illusion_of_competence: boolean;
  fsrs_due_date: string;
  science_ref: ScienceRef | null;
  mcp_tools_used?: string[];
  rag_citations?: TutorCitationRead[];
}

export interface PretestAnchorResponse {
  unit_id: string;
  question_id: string;
  analogy: string;
  guiding_question: string;
  source_mode: "openrouter_llm" | "deterministic_anchor_fallback";
  model_used: string;
}

export interface PretestGenerateResponse {
  unit_id: string;
  provider: "ollama_local" | "openrouter_rag" | "shuffled_seed_fallback";
  model_used: string;
  mcp_tools_used: string[];
  variant_token: string;
  questions: PretestQuestion[];
}

export interface ReviewQueueItem {
  card_state_id: string | null;
  unit_id: string;
  node_id: string;
  node_slug: string;
  node_title: string;
  phase: number;
  unit_type: UnitType;
  content_json: Record<string, unknown>;
  rubric_json: Record<string, unknown>;
  state: CardStateName;
  stability: number;
  difficulty: number;
  retrievability: number;
  due_date: string;
  lapses: number;
  priority_reason: "illusion_of_competence" | "overdue" | "ahead" | "new";
  urgency_score: number;
  active_question_id?: string | null;
  unit_science_tip: ScienceRef | null;
}

export interface ReviewQueueResponse {
  generated_at: string;
  total_due: number;
  total_studied_cards?: number;
  returned_count: number;
  distinct_nodes_count: number;
  is_interleaved: boolean;
  illusion_alerts_count: number;
  science_tip: ScienceRef | null;
  items: ReviewQueueItem[];
}

export interface ReviewGradeResponse {
  attempt_id: string;
  card_state_id: string;
  unit_id: string;
  node_slug: string;
  rating: FSRSRating;
  state: CardStateName;
  stability: number;
  difficulty: number;
  retrievability_before: number;
  interval_days: number;
  due_date: string;
  lapses: number;
  last_reviewed_at: string;
  calibration: {
    status: CalibrationStatus;
    illusion_of_competence: boolean;
    priority_boosted: boolean;
    confidence_level: ConfidenceLevel;
    is_correct: boolean;
    message: string;
    science_tip: ScienceRef | null;
  };
}

export interface PhaseProgressItem {
  phase: number;
  title: string;
  total_nodes: number;
  started_nodes: number;
  mastered_nodes: number;
  completion_pct: number;
}

export interface RetentionCurvePoint {
  day_offset: number;
  label: string;
  estimated_retention_pct: number;
}

export interface CoolingCardItem {
  unit_id: string;
  node_slug: string;
  node_title: string;
  phase: number;
  unit_type: UnitType;
  state: CardStateName;
  stability: number;
  difficulty: number;
  retrievability_pct: number;
  due_date: string;
  is_overdue: boolean;
}

export interface ConfidenceTierMetric {
  confidence_level: ConfidenceLevel;
  attempts: number;
  accuracy_pct: number;
  expected_pct: number;
}

export interface CalibrationSummary {
  calibration_index: number;
  total_attempts: number;
  overall_accuracy_pct: number;
  illusion_of_competence_count: number;
  underconfident_count: number;
  tiers: ConfidenceTierMetric[];
}

export interface StudyHistoryItem {
  attempt_id: string;
  node_slug: string;
  node_title: string;
  unit_type: UnitType;
  score: number;
  is_correct: boolean;
  confidence_level: ConfidenceLevel;
  illusion_of_competence: boolean;
  device_type: DeviceType;
  created_at: string;
}

export interface RetentionDashboardResponse {
  generated_at: string;
  active_cards_count: number;
  due_now_count: number;
  average_retrievability_pct: number;
  phase_progress: PhaseProgressItem[];
  retention_curve: RetentionCurvePoint[];
  cooling_cards: CoolingCardItem[];
  calibration: CalibrationSummary;
  recent_history: StudyHistoryItem[];
}

export type StudyTimeSource = "manual" | "timer" | "auto_attempt";

export interface StudyTimeLogRead {
  id: string;
  study_date: string;
  duration_minutes: number;
  source: StudyTimeSource;
  node_slug: string | null;
  notes: string | null;
  created_at: string;
}

export interface CalendarDaySummary {
  date: string;
  logged_minutes: number;
  estimated_attempt_minutes: number;
  total_minutes: number;
  total_hours: number;
  attempts_count: number;
  sessions_count: number;
  topics: string[];
  intensity: number;
  entries: StudyTimeLogRead[];
}

export interface StudyGoalRecommendation {
  horizon: "daily" | "weekly" | "monthly" | "yearly";
  label: string;
  recommended_hours: number;
  actual_hours: number;
  progress_pct: number;
  recommended_days_per_week: number | null;
  rationale: string;
}

export interface StudyRecommendationsBundle {
  experience_level: ExperienceLevel;
  profile_label: string;
  daily: StudyGoalRecommendation;
  weekly: StudyGoalRecommendation;
  monthly: StudyGoalRecommendation;
  yearly: StudyGoalRecommendation;
  cognitive_tip: string;
}

export interface StudyCalendarSummary {
  today_hours: number;
  today_minutes: number;
  week_hours: number;
  month_hours: number;
  year_hours: number;
  streak_days: number;
  best_streak_days: number;
  days_studied_month: number;
  days_studied_year: number;
}

export interface StudyCalendarResponse {
  year: number;
  month: number;
  today: string;
  summary: StudyCalendarSummary;
  recommendations: StudyRecommendationsBundle;
  days: CalendarDaySummary[];
}

export type TutorProvider =
  | "ollama_local"
  | "openrouter_rag"
  | "deterministic_rag";

export interface TutorChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface TutorCitationRead {
  slug: string;
  stack: string;
  title: string;
  source_name: string;
  source_url: string;
  score: number;
}

export interface TutorChatResponse {
  answer: string;
  provider: TutorProvider;
  model_used: string;
  socratic_mode: boolean;
  mcp_tools_used: string[];
  citations: TutorCitationRead[];
  follow_up_suggestions: string[];
}

export interface TutorRuntimeStatusResponse {
  ollama_reachable: boolean;
  ollama_base_url: string;
  configured_chat_model: string;
  configured_embed_model: string;
  installed_ollama_models: string[];
  active_provider: TutorProvider;
  indexed_doc_chunks: number;
  mcp_server_name: string;
  mcp_tools: string[];
}

export interface RuntimeConfigRead {
  desktop_mode: boolean;
  database_dialect: string;
  data_dir: string;
  database_path: string | null;
  database_size_bytes: number;
  has_openrouter_api_key: boolean;
  openrouter_api_key_masked: string;
  openrouter_model: string;
  openrouter_base_url: string;
  ollama_base_url: string;
  ollama_chat_model: string;
  ollama_embed_model: string;
  prefer_local_ollama: boolean;
  minimize_to_tray: boolean;
}

export interface RuntimeConfigUpdateRequest {
  openrouter_api_key?: string | null;
  openrouter_model?: string | null;
  openrouter_base_url?: string | null;
  ollama_base_url?: string | null;
  ollama_chat_model?: string | null;
  ollama_embed_model?: string | null;
  prefer_local_ollama?: boolean | null;
  minimize_to_tray?: boolean | null;
}

export interface PortableBackupPayload {
  schema_version: number;
  exported_at: string;
  app_version: string;
  checksum_sha256: string;
  user: {
    name: string;
    experience_level: string;
    onboarding_completed: boolean;
  };
  card_states: Record<string, unknown>[];
  attempt_logs: Record<string, unknown>[];
  study_time_logs: Record<string, unknown>[];
}

export interface BackupImportSummaryResponse {
  restored_card_states: number;
  restored_attempts: number;
  restored_study_sessions: number;
  experience_level: string;
  message: string;
}

export interface ReviewEvaluateObjectiveResponse {
  unit_id: string;
  unit_type: UnitType;
  node_slug: string;
  is_correct: boolean;
  score: number;
  feedback: Record<string, unknown>;
  grade: ReviewGradeResponse;
}

export interface ReviewEvaluateAnswerResponse {
  unit_id: string;
  node_slug: string;
  score: number;
  passed: boolean;
  grader_mode:
    | "ollama_local_rag"
    | "openrouter_llm"
    | "deterministic_rubric_fallback";
  model_used: string;
  tutor_tone?: "patient_mentor" | "standard_technical";
  concept_breakdown: ConceptBreakdownItem[];
  conceptual_gaps: string[];
  detected_misconceptions: string[];
  elaborative_follow_up: string;
  mcp_tools_used: string[];
  rag_citations: TutorCitationRead[];
  grade: ReviewGradeResponse;
}

export type DoubtStatus = "open" | "resolved";
export type DoubtSource =
  | "mistake"
  | "conceptual_gap"
  | "misconception"
  | "tutor_question"
  | "anchor_request"
  | "manual";

export interface LearnerDoubtRead {
  id: string;
  node_id: string | null;
  unit_id: string | null;
  phase: number;
  phase_title: string;
  node_slug: string;
  node_title: string;
  unit_type: string;
  exercise_label: string;
  source: DoubtSource;
  concept_label: string;
  detail: string;
  user_excerpt: string | null;
  personal_note: string | null;
  occurrences: number;
  status: DoubtStatus;
  first_seen_at: string;
  last_seen_at: string;
  resolved_at: string | null;
}

export interface PhaseDoubtSummary {
  phase: number;
  phase_title: string;
  open_count: number;
  resolved_count: number;
}

export interface WeakestSubphaseSummary {
  node_slug: string;
  node_title: string;
  phase: number;
  phase_title: string;
  open_count: number;
  total_occurrences: number;
}

export interface DoubtListResponse {
  total_open: number;
  total_resolved: number;
  recurrent_count: number;
  weakest_subphase: WeakestSubphaseSummary | null;
  by_phase: PhaseDoubtSummary[];
  top_weaknesses: LearnerDoubtRead[];
  items: LearnerDoubtRead[];
}

export type SummaryJobStatus = "queued" | "running" | "completed" | "failed";

export interface CoverageGapReport {
  total_terms_checked: number;
  covered_terms: number;
  missing_terms: string[];
  coverage_ratio: number;
}

export interface SummaryJobStatusResponse {
  job_id: string;
  status: SummaryJobStatus;
  step: string;
  progress_pct: number;
  provider_used: string | null;
  model_used: string | null;
  error: string | null;
  sections_count: number;
  questions_count: number;
  coverage_report: CoverageGapReport | null;
  pdf_ready: boolean;
  html_ready: boolean;
}

export interface SandboxAssertionItem {
  label: string;
  passed: boolean;
}

export interface PythonSandboxResponse {
  ok: boolean;
  stdout: string;
  error: string | null;
  state_preview: string[];
  assertions?: SandboxAssertionItem[];
  equivalence_passed?: boolean;
  duration_ms: number;
}

export interface SqlSandboxResponse {
  ok: boolean;
  columns: string[];
  rows: unknown[][];
  rows_affected: number;
  statements_executed: number;
  summary: string;
  error: string | null;
  duration_ms: number;
}
