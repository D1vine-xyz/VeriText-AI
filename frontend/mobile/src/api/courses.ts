import { Platform } from "react-native";
import { apiRequest } from "./client";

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

export interface AssignmentSimilarityPair {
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
  allow_student_see_ai: boolean;
  allow_resubmit: boolean;
  status: "open" | "closed";
  disclaimer?: string;
  // Teacher fields
  enrolled_count?: number;
  submitted_count?: number;
  not_submitted_count?: number;
  high_risk_count?: number;
  moderate_risk_count?: number;
  safe_count?: number;
  bypass_count?: number;
  similarity_pairs?: AssignmentSimilarityPair[];
  submissions?: TeacherSubmissionRow[];
  // Student fields
  my_submissions?: StudentSubmissionSummary[];
  latest_submission?: StudentSubmissionSummary | null;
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
