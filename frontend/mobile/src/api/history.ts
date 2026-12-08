import { apiRequest } from "./client";
import type {
  CompareResponse,
  DashboardStats,
  HistoryListResponse,
  ReviewStatus,
  ScanDetailResponse,
  TeacherReviewResponse,
} from "./types";

export interface FetchHistoryParams {
  limit?: number;
  offset?: number;
  q?: string;
  language?: string;
  verdict?: string;
  bypass_only?: boolean;
  class_code?: string;
  review_status?: string;
  pinned_only?: boolean;
}

export async function fetchHistoryApi(
  params?: FetchHistoryParams
): Promise<HistoryListResponse> {
  const qs = new URLSearchParams();
  if (params) {
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    if (params.offset !== undefined) qs.set("offset", String(params.offset));
    if (params.q && params.q.trim()) qs.set("q", params.q.trim());
    if (params.language && params.language.trim()) qs.set("language", params.language.trim());
    if (params.verdict && params.verdict.trim()) qs.set("verdict", params.verdict.trim());
    if (params.bypass_only) qs.set("bypass_only", "true");
    if (params.class_code && params.class_code.trim()) qs.set("class_code", params.class_code.trim());
    if (params.review_status && params.review_status.trim()) {
      qs.set("review_status", params.review_status.trim());
    }
    if (params.pinned_only) qs.set("pinned_only", "true");
  }
  const queryString = qs.toString();
  const path = queryString ? `/api/v1/history?${queryString}` : "/api/v1/history";
  return apiRequest<HistoryListResponse>(path, {
    method: "GET",
    requireAuth: true,
  });
}

export async function fetchScanDetailApi(
  scanId: number
): Promise<ScanDetailResponse> {
  return apiRequest<ScanDetailResponse>(`/api/v1/history/${scanId}`, {
    method: "GET",
    requireAuth: true,
  });
}

export async function fetchStatsApi(): Promise<DashboardStats> {
  return apiRequest<DashboardStats>("/api/v1/stats", {
    method: "GET",
    requireAuth: true,
  });
}

export async function togglePinScanApi(
  scanId: number,
  isPinned: boolean
): Promise<{ success: boolean; scan_id: number; is_pinned: boolean }> {
  return apiRequest<{ success: boolean; scan_id: number; is_pinned: boolean }>(
    `/api/v1/history/${scanId}/pin`,
    {
      method: "PATCH",
      body: { is_pinned: isPinned },
      requireAuth: true,
    }
  );
}

export async function deleteScanApi(
  scanId: number
): Promise<{ success: boolean; deleted_id: number }> {
  return apiRequest<{ success: boolean; deleted_id: number }>(
    `/api/v1/history/${scanId}`,
    {
      method: "DELETE",
      requireAuth: true,
    }
  );
}

export async function saveTeacherReviewApi(
  scanId: number,
  payload: {
    review_status: ReviewStatus;
    teacher_note: string;
    class_code?: string;
  }
): Promise<TeacherReviewResponse> {
  return apiRequest<TeacherReviewResponse>(
    `/api/v1/history/${scanId}/review`,
    {
      method: "PATCH",
      body: payload,
      requireAuth: true,
    }
  );
}

export async function compareVersionsApi(payload: {
  old_scan_id?: number;
  new_scan_id?: number;
  old_text?: string;
  new_text?: string;
  threshold?: number;
  language?: string | null;
}): Promise<CompareResponse> {
  return apiRequest<CompareResponse>("/api/v1/compare", {
    method: "POST",
    body: payload,
    requireAuth: true,
    timeoutMs: 90000,
  });
}
