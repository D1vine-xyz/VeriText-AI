import { Platform } from "react-native";
import { apiRequest } from "./client";
import type { StrictnessPreset } from "./types";

export type SubmissionReviewStatus =
  | "submitted"
  | "approved"
  | "revise"
  | "interview";

export interface CourseSummaryItem {
  id: number;
  teacher_id: number;
  teacher_name: string;
  teacher_email: string;
  course_code: string;
  course_name: string;
  semester: string;
  join_code: string;
  description: string;
  student_count: number;
  assignment_count: number;
  submission_count: number;
  created_at: string;
}

export interface CourseStudentItem {
  student_id: number;
  full_name: string;
  email: string;
  academic_code: string;
  class_name: string;
  enrolled_at: string;
}

export interface StudentSubmissionSummary {
  id: number;
  scan_id: number | null;
  version_number: number;
  has_previous_version?: boolean;
  original_filename: string;
  file_size_bytes?: number;
  is_late: boolean;
  submission_status: SubmissionReviewStatus;
  teacher_grade: string;
  teacher_feedback: string;
  reviewed_by?: string;
  submitted_at: string;
  word_count?: number;
  ai_probability: number | null;
  risk_level: string;
  verdict?: string;
  ai_hidden_by_teacher: boolean;
  audit_code?: string | null;
}

export interface CourseAssignmentSummary {
  id: number;
  course_id: number;
  title: string;
  instructions: string;
  due_at: string;
  threshold: number;
  strictness_preset: string;
  preset_label?: string;
  filter_quotes?: boolean;
  filter_references?: boolean;
  allow_student_see_ai: boolean;
  allow_resubmit: boolean;
  status: "open" | "closed";
  similarity_pair_count: number;
  submitted_count?: number;
  enrolled_count?: number;
  high_risk_count?: number;
  reviewed_count?: number;
  my_submission?: StudentSubmissionSummary | null;
}

export interface CourseDetailResponse extends CourseSummaryItem {
  assignments: CourseAssignmentSummary[];
  students?: CourseStudentItem[];
}

export interface TeacherSubmissionRow {
  id: number;
  student_id: number;
  student_name: string;
  student_email: string;
  student_code: string;
  student_class: string;
  scan_id: number | null;
  version_number: number;
  has_previous_version: boolean;
  original_filename: string;
  is_late: boolean;
  submission_status: SubmissionReviewStatus;
  teacher_grade: string;
  teacher_feedback: string;
  submitted_at: string;
  word_count: number;
  ai_probability: number;
  risk_level: string;
  has_bypass_warning: boolean;
  audit_code?: string | null;
}

export interface NotSubmittedStudentItem {
  student_id: number;
  student_name: string;
  student_email: string;
  student_code: string;
  student_class: string;
}

export interface AssignmentSimilarityPair {
  scan_id_a?: number | null;
  scan_id_b?: number | null;
  student_a: string;
  student_b: string;
  similarity_pct: number;
  shared_word_count: number;
  level: string;
  reason: string;
}

export interface AssignmentDetailResponse {
  id: number;
  course_id: number;
  teacher_name: string;
  course_code: string;
  course_name: string;
  join_code: string;
  title: string;
  instructions: string;
  due_at: string;
  threshold: number;
  strictness_preset: string;
  preset_label?: string;
  filter_quotes?: boolean;
  filter_references?: boolean;
  allow_student_see_ai: boolean;
  allow_resubmit: boolean;
  status: "open" | "closed";
  disclaimer?: string;
  enrolled_count?: number;
  submitted_count?: number;
  not_submitted_count?: number;
  not_submitted_students?: NotSubmittedStudentItem[];
  high_risk_count?: number;
  moderate_risk_count?: number;
  safe_count?: number;
  bypass_count?: number;
  similarity_pairs?: AssignmentSimilarityPair[];
  submissions?: TeacherSubmissionRow[];
  my_submissions?: StudentSubmissionSummary[];
  latest_submission?: StudentSubmissionSummary | null;
}

export interface OpenAssignmentOption {
  id: number;
  course_id: number;
  course_code: string;
  course_name: string;
  title: string;
  due_at: string;
  threshold: number;
  strictness_preset: string;
  preset_label?: string;
  allow_resubmit: boolean;
  allow_student_see_ai: boolean;
  latest_version: number;
  next_version: number;
}

export interface NotificationSummaryItem {
  type: string;
  tone: "danger" | "warning" | "info" | "success";
  title: string;
  subtitle: string;
  course_id?: number;
  assignment_id?: number;
  submission_id?: number;
  timestamp?: string;
}

export interface NotificationsSummaryResponse {
  role: string;
  badge_count: number;
  pending_review_count: number;
  alert_count: number;
  pending_assignments_count: number;
  needs_revision_count: number;
  items: NotificationSummaryItem[];
}

export interface SubmissionDiffResponse {
  success: boolean;
  old_version: {
    id: number;
    version_number: number;
    filename: string;
    submitted_at: string;
    ai_probability: number;
    word_count: number;
  };
  new_version: {
    id: number;
    version_number: number;
    filename: string;
    submitted_at: string;
    ai_probability: number;
    word_count: number;
  };
  comparison: {
    old_ai_pct: number;
    new_ai_pct: number;
    delta_ai_pct: number;
    improved_count: number;
    remaining_risk_count: number;
    diff_items: Array<{
      status: string;
      old_sentence?: string;
      new_sentence?: string;
      old_ai_pct?: number | null;
      new_ai_pct?: number | null;
      delta_pct?: number | null;
    }>;
  };
}

export async function fetchCoursesApi(): Promise<{
  total: number;
  courses: CourseSummaryItem[];
}> {
  return apiRequest<{ total: number; courses: CourseSummaryItem[] }>(
    "/api/v1/courses",
    { method: "GET", requireAuth: true }
  );
}

export async function createCourseApi(payload: {
  course_code: string;
  course_name: string;
  semester?: string;
  description?: string;
}): Promise<{ success: boolean; message: string; course: CourseSummaryItem }> {
  return apiRequest("/api/v1/courses", {
    method: "POST",
    requireAuth: true,
    body: payload,
  });
}

export async function createAssignmentApi(
  courseId: number,
  payload: {
    title: string;
    instructions?: string;
    due_at?: string | null;
    threshold?: number;
    strictness_preset?: StrictnessPreset;
    filter_quotes?: boolean;
    filter_references?: boolean;
    allow_student_see_ai?: boolean;
    allow_resubmit?: boolean;
  }
): Promise<{ success: boolean; assignment: CourseAssignmentSummary }> {
  return apiRequest(`/api/v1/courses/${courseId}/assignments`, {
    method: "POST",
    requireAuth: true,
    body: payload,
  });
}

export async function patchAssignmentApi(
  assignmentId: number,
  payload: {
    status?: "open" | "closed";
    allow_student_see_ai?: boolean;
    allow_resubmit?: boolean;
    strictness_preset?: StrictnessPreset;
    threshold?: number;
    title?: string;
    instructions?: string;
    due_at?: string | null;
    filter_quotes?: boolean;
    filter_references?: boolean;
  }
): Promise<{ success: boolean; assignment: AssignmentDetailResponse }> {
  return apiRequest(`/api/v1/assignments/${assignmentId}`, {
    method: "PATCH",
    requireAuth: true,
    body: payload,
  });
}

export async function deleteAssignmentApi(
  assignmentId: number
): Promise<{ success: boolean; deleted_assignment_id: number }> {
  return apiRequest(`/api/v1/assignments/${assignmentId}`, {
    method: "DELETE",
    requireAuth: true,
  });
}

export async function joinCourseByCodeApi(joinCode: string): Promise<{
  success: boolean;
  already_enrolled: boolean;
  message: string;
  course: CourseSummaryItem;
}> {
  return apiRequest("/api/v1/courses/join", {
    method: "POST",
    requireAuth: true,
    body: { join_code: joinCode.trim().toUpperCase() },
  });
}

export async function fetchCourseDetailApi(
  courseId: number
): Promise<CourseDetailResponse> {
  return apiRequest<CourseDetailResponse>(`/api/v1/courses/${courseId}`, {
    method: "GET",
    requireAuth: true,
  });
}

export async function fetchAssignmentDetailApi(
  assignmentId: number
): Promise<AssignmentDetailResponse> {
  return apiRequest<AssignmentDetailResponse>(
    `/api/v1/assignments/${assignmentId}`,
    { method: "GET", requireAuth: true }
  );
}

export async function fetchOpenAssignmentsForSubmitApi(): Promise<{
  total: number;
  assignments: OpenAssignmentOption[];
}> {
  return apiRequest("/api/v1/assignments/open-for-submit", {
    method: "GET",
    requireAuth: true,
  });
}

export async function fetchNotificationsSummaryApi(): Promise<NotificationsSummaryResponse> {
  return apiRequest<NotificationsSummaryResponse>(
    "/api/v1/notifications/summary",
    { method: "GET", requireAuth: true }
  );
}

export async function fetchSubmissionDiffApi(
  submissionId: number
): Promise<SubmissionDiffResponse> {
  return apiRequest<SubmissionDiffResponse>(
    `/api/v1/submissions/${submissionId}/diff-previous`,
    { method: "GET", requireAuth: true }
  );
}

export async function submitAssignmentFileApi(
  assignmentId: number,
  file: { uri: string; name: string; mimeType: string; webFile?: File }
): Promise<{
  success: boolean;
  message: string;
  ai_hidden_by_teacher: boolean;
}> {
  const formData = new FormData();
  const safeName = file.name || "bai_nop.docx";
  const safeMime = file.mimeType || "application/octet-stream";

  if (Platform.OS === "web") {
    if (file.webFile) {
      formData.append("file", file.webFile, safeName);
    } else {
      const response = await fetch(file.uri);
      const blob = await response.blob();
      formData.append("file", blob, safeName);
    }
  } else {
    formData.append("file", {
      uri: file.uri,
      name: safeName,
      type: safeMime,
    } as unknown as Blob);
  }

  return apiRequest(`/api/v1/assignments/${assignmentId}/submit`, {
    method: "POST",
    requireAuth: true,
    formData,
    timeoutMs: 120000,
  });
}

export async function submitAssignmentTextOrScanApi(
  assignmentId: number,
  payload: { text?: string; source_scan_id?: number; title?: string }
): Promise<{
  success: boolean;
  message: string;
  ai_hidden_by_teacher: boolean;
}> {
  const formData = new FormData();
  if (payload.text) formData.append("text", payload.text);
  if (payload.source_scan_id) {
    formData.append("source_scan_id", String(payload.source_scan_id));
  }
  if (payload.title) formData.append("title", payload.title);

  return apiRequest(`/api/v1/assignments/${assignmentId}/submit`, {
    method: "POST",
    requireAuth: true,
    formData,
    timeoutMs: 120000,
  });
}

export async function reviewSubmissionApi(
  submissionId: number,
  payload: {
    submission_status: SubmissionReviewStatus;
    teacher_grade?: string;
    teacher_feedback?: string;
  }
): Promise<{ success: boolean; message: string }> {
  return apiRequest(`/api/v1/submissions/${submissionId}/review`, {
    method: "PATCH",
    requireAuth: true,
    body: payload,
  });
}
