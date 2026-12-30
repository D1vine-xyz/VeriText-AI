export type UserRole = "student" | "teacher" | "admin";
export type StrictnessPreset =
  | "strict"
  | "thesis"
  | "academic_essay"
  | "balanced"
  | "journalism"
  | "formal_doc"
  | "literature"
  | "lenient";
export type RiskLevel = "high" | "moderate" | "safe";
export type ReviewStatus = "" | "approved" | "revise" | "interview";
export type HighlightColor = "red" | "yellow" | "green";
export type AuthorshipTierCode = "AI_PURE" | "HYBRID_MIXED" | "AI_ASSISTED" | "HUMAN_PURE";

export interface ManagedClass {
  code: string;
  name: string;
  semester?: string;
  student_count?: number;
  preset?: StrictnessPreset;
}

export interface UserPreferences {
  default_threshold?: number;
  default_filter_quotes?: boolean;
  default_filter_references?: boolean;
  default_language?: "auto" | "vi" | "en";
  domain_whitelist?: string[];
  theme?: "system" | "dark" | "light";
  reading_font_size?: "standard" | "large";
  default_result_view?: "sentences" | "summary";
  quick_comment_templates?: string[];
}

export interface UserProfile {
  id: number;
  email: string;
  full_name: string;
  role: UserRole;
  auth_provider?: string;
  is_google_linked?: boolean;
  avatar_url?: string;
  school_name?: string;
  department_name?: string;
  academic_code?: string;
  class_name?: string;
  managed_classes?: ManagedClass[];
  default_preset?: StrictnessPreset;
  preferences?: UserPreferences;
  created_at?: string;
  last_login?: string;
}

export interface AuthResponse {
  success: boolean;
  message: string;
  access_token: string;
  token_type: string;
  user: UserProfile;
}

export interface AuthConfigResponse {
  google_enabled: boolean;
  google_client_id: string | null;
  smtp_enabled: boolean;
}

export interface ForgotPasswordResponse {
  success: boolean;
  delivery_mode: string;
  masked_email: string;
  expires_minutes: number;
  demo_otp?: string;
  message: string;
}

export interface ResetPasswordResponse {
  success: boolean;
  email: string;
  message: string;
}

export interface HealthResponse {
  status: string;
  ready: boolean;
  version?: string;
  engine?: string;
  device: string;
  languages_supported: string[];
  models_count?: number;
  models_loaded: {
    bert: boolean;
    roberta: boolean;
    longformer: boolean;
    phobert: boolean;
    phobert_v3_anchor?: boolean;
    xlmr?: boolean;
    gpt2_en?: boolean;
    gpt2_vi?: boolean;
    stacking_meta_learner: boolean;
    vi_hybrid_stacking?: boolean;
  };
  ensemble_weights?: {
    longformer: number | null;
    bert: number | null;
    roberta: number | null;
  } | null;
  vi_ensemble_weights?: Record<string, number> | null;
  inference_cache?: {
    total_hits: number;
    total_misses: number;
    hit_rate_pct?: number;
  };
}

export interface BypassReport {
  has_bypass_warning: boolean;
  risk_level?: string;
  zero_width_count?: number;
  homoglyph_count?: number;
  weird_space_count?: number;
  flagged_samples?: string[];
  summary?: string;
}

export interface FilterReport {
  filter_applied: boolean;
  quotes_removed?: number;
  quotes_removed_count?: number;
  references_removed?: boolean;
  references_stripped?: boolean;
  filter_summary?: string;
}

export interface OcrReport {
  ocr_used: boolean;
  source_extension?: string;
  ocr_pages?: number;
  ocr_total_pages?: number;
  ocr_note?: string;
}

export interface XaiCliche {
  phrase: string;
  count: number;
}

export interface XaiMetrics {
  burstiness_score: number;
  burstiness_label: string;
  perplexity_score: number;
  perplexity_label: string;
  lexical_diversity: number;
  ttr_score: number;
  sentence_stats?: {
    count: number;
    avg_length: number;
    std_length: number;
    min_length: number;
    max_length: number;
    starter_repetition_rate: number;
  };
  ai_cliches: XaiCliche[];
  ai_cliche_count: number;
  whitelisted_excluded?: string[];
  explanation_bullets: string[];
  effective_word_count?: number;
  short_text_warning?: boolean;
  short_text_message?: string;
  is_code_switched?: boolean;
  code_switching_note?: string;
}

export interface AuthorshipTier {
  code: AuthorshipTierCode | string;
  label_vi: string;
  badge_class?: string;
  reason?: string;
}

export interface SentenceResult {
  sentence_index?: number;
  sentence: string;
  ai_probability: number;
  ai_percentage?: string;
  label?: string;
  highlight_color: HighlightColor;
}

export interface SelfCheckTip {
  category: string;
  severity: "high" | "medium" | "low" | "ok" | string;
  detail: string;
}

export interface SectionBreakdownItem {
  heading: string;
  sentence_count: number;
  word_count: number;
  ai_probability: number;
  ai_percentage: string;
  risk_level: RiskLevel;
}

export interface ReadabilityReport {
  word_count?: number;
  sentence_count?: number;
  avg_sentence_words?: number;
  reading_time_label?: string;
  citation_count?: number;
  citation_samples?: string[];
  high_risk_sentence_count?: number;
  high_risk_sentence_pct?: number;
}

export interface OverallPrediction {
  label: "AI-generated" | "Human-written" | string;
  ai_probability: number;
  human_probability: number;
  confidence: string;
  language: "vi" | "en" | string;
  language_label?: string;
  detected_model?: string;
  inference_time_ms?: number;
  preset_used?: string;
  text_stats?: {
    word_count?: number;
    char_count?: number;
    context_coverage?: string;
  };
  model_breakdown?: Record<string, unknown> | null;
}

export interface DetectFullResponse {
  scan_id: number | null;
  audit_code: string | null;
  cache_hit?: boolean;
  preset_used?: string;
  short_text_warning?: boolean;
  short_text_message?: string;
  code_switching_note?: string;
  guest_mode: boolean;
  class_code: string;
  review_status: ReviewStatus;
  teacher_note: string;
  is_pinned: boolean;
  saved_by_user: boolean;
  saved_user_name: string | null;
  overall: OverallPrediction;
  risk_level: RiskLevel;
  authorship_tier: AuthorshipTier;
  bypass_report: BypassReport;
  filter_report: FilterReport;
  ocr_report: OcrReport | null;
  xai_metrics: XaiMetrics;
  self_check_tips: SelfCheckTip[];
  section_breakdown: SectionBreakdownItem[];
  readability_report: ReadabilityReport | null;
  sentence_summary: {
    total_sentences: number;
    ai_hotspots_red: number;
    ai_suspicious_yellow: number;
    human_green: number;
  };
  sentences: SentenceResult[];
  extracted_text?: string;
  filename?: string;
  total_processing_time_ms: number;
}

export interface VerifyCertificate {
  id: number;
  title: string;
  language: "vi" | "en" | string;
  verdict: string;
  ai_probability: number;
  human_probability: number;
  confidence: string;
  word_count: number;
  char_count: number;
  has_bypass_warning: boolean;
  authorship_tier: string;
  timestamp: string;
  author_name: string;
  class_code?: string;
  review_status?: ReviewStatus | string;
  reviewed_by?: string;
  reviewed_at?: string;
  teacher_grade?: string;
}

export interface VerifyAuditResponse {
  valid: boolean;
  audit_code: string;
  message: string;
  ai_hidden_by_teacher?: boolean;
  certificate?: VerifyCertificate;
}

export interface HistoryListItem {
  id: number;
  timestamp: string;
  title: string;
  text_snippet: string;
  word_count: number;
  char_count: number;
  ai_probability: number;
  verdict: string;
  confidence: string;
  inference_time_ms: number;
  language: "vi" | "en" | string;
  perplexity_score: number | null;
  burstiness_score: number | null;
  has_bypass_warning: boolean;
  author_name: string;
  author_role: string;
  authorship_tier: string;
  class_code: string;
  review_status: ReviewStatus;
  teacher_note: string;
  reviewed_by: string;
  reviewed_at: string;
  is_pinned: boolean;
  preset_used?: string;
  audit_code: string;
}

export interface HistoryListResponse {
  total: number;
  history: HistoryListItem[];
  current_user: UserProfile;
}

export interface ScanDetailResponse {
  id: number;
  user_id: number | null;
  author_name: string;
  author_email: string;
  title: string;
  text_snippet: string;
  full_text: string;
  language: "vi" | "en" | string;
  label: string;
  verdict: string;
  ai_probability: number;
  human_probability: number;
  confidence: string;
  word_count: number;
  char_count: number;
  sentence_count: number;
  perplexity_score: number | null;
  burstiness_score: number | null;
  has_bypass_warning: boolean;
  bypass_report: BypassReport | null;
  authorship_tier: AuthorshipTier | string | null;
  xai_metrics: XaiMetrics | null;
  filter_report: FilterReport | null;
  ocr_report: OcrReport | null;
  detected_model: string | null;
  preset_used?: string;
  threshold_used?: number | null;
  short_text_warning?: boolean;
  short_text_message?: string;
  code_switching_note?: string;
  class_code: string;
  review_status: ReviewStatus;
  teacher_note: string;
  reviewed_by: string;
  reviewed_by_org: string;
  reviewed_at: string;
  is_pinned: boolean;
  inference_time_ms: number;
  timestamp: string;
  created_at: string;
  audit_code: string;
  self_check_tips: SelfCheckTip[];
  section_breakdown: SectionBreakdownItem[];
  readability_report: ReadabilityReport | null;
  details: {
    sentences: SentenceResult[];
    model_breakdown?: Record<string, unknown> | null;
    text_stats?: Record<string, unknown> | null;
    xai_metrics?: XaiMetrics | null;
    bypass_report?: BypassReport | null;
    filter_report?: FilterReport | null;
    ocr_report?: OcrReport | null;
    detected_model?: string | null;
    authorship_tier?: AuthorshipTier | string | null;
    preset_used?: string | null;
    threshold_used?: number | null;
  };
}

export interface DashboardStats {
  total_scans: number;
  ai_count: number;
  human_count: number;
  ai_percentage: number;
  avg_inference_time_ms: number;
  total_words_scanned: number;
}

export interface ClassSummaryItem {
  class_code: string;
  total_scans: number;
  avg_ai_pct: number;
  ai_count: number;
}

export interface TeacherReviewResponse {
  success: boolean;
  message: string;
  review: {
    scan_id: number;
    review_status: ReviewStatus;
    teacher_note: string;
    reviewed_by: string;
    reviewed_by_org: string;
    class_code: string;
    reviewed_at: string;
  };
}

export interface VersionDiffItem {
  status:
    | "improved"
    | "worsened"
    | "unchanged_risk"
    | "unchanged_safe"
    | "added_risk"
    | "added_safe"
    | "removed"
    | string;
  old_sentence: string;
  new_sentence: string;
  old_ai_pct: number | null;
  new_ai_pct: number | null;
  delta_pct: number | null;
}

export interface VersionComparison {
  old_ai_pct: number;
  new_ai_pct: number;
  delta_ai_pct: number;
  old_word_count: number;
  new_word_count: number;
  word_delta: number;
  improved_count: number;
  remaining_risk_count: number;
  unchanged_safe_count: number;
  added_safe_count: number;
  added_risk_count: number;
  removed_count: number;
  summary_verdict: string;
  summary_tone: "improved" | "neutral" | "worse" | string;
  diff_items: VersionDiffItem[];
}

export interface CompareResponse {
  success: boolean;
  old_meta: {
    title: string;
    scan_id: number | null;
    timestamp: string;
    language: string;
    word_count: number;
    ai_probability: number;
  };
  new_meta: {
    title: string;
    scan_id: number | null;
    timestamp: string;
    language: string;
    word_count: number;
    ai_probability: number;
  };
  comparison: VersionComparison;
  processing_time_ms: number;
}

export interface SimilarityPair {
  scan_id_a: number | null;
  student_a: string;
  title_a: string;
  scan_id_b: number | null;
  student_b: string;
  title_b: string;
  similarity: number;
  similarity_pct: number;
  shared_word_count: number;
  level: "critical" | "high" | string;
  reason: string;
}

export interface ClassroomBatchSummary {
  id: number;
  teacher_id: number;
  teacher_name: string;
  batch_name: string;
  total_files: number;
  high_risk_count: number;
  moderate_risk_count: number;
  safe_count: number;
  bypass_count: number;
  avg_ai_probability: number;
  created_at: string;
  class_code: string;
  similarity_pair_count: number;
}

export interface ClassroomSubmission {
  scan_id: number;
  title: string;
  student_label: string;
  language: string;
  verdict: string;
  ai_probability: number;
  human_probability: number;
  confidence: string;
  word_count: number;
  perplexity_score: number | null;
  burstiness_score: number | null;
  has_bypass_warning: boolean;
  authorship_tier: string;
  risk_level: RiskLevel;
  inference_time_ms: number;
  created_at: string;
}

export interface ClassroomBatchDetail extends ClassroomBatchSummary {
  similarity_pairs: SimilarityPair[];
  submissions: ClassroomSubmission[];
}
