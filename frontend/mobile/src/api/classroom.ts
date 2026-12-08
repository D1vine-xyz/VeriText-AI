import { apiRequest } from "./client";
import type { ClassroomBatchDetail, ClassroomBatchSummary } from "./types";

export async function fetchClassroomBatchesApi(
  limit = 30
): Promise<{ total: number; batches: ClassroomBatchSummary[] }> {
  return apiRequest<{ total: number; batches: ClassroomBatchSummary[] }>(
    `/api/v1/classroom/batches?limit=${limit}`,
    {
      method: "GET",
      requireAuth: true,
    }
  );
}

export async function fetchClassroomBatchDetailApi(
  batchId: number
): Promise<ClassroomBatchDetail> {
  return apiRequest<ClassroomBatchDetail>(
    `/api/v1/classroom/batches/${batchId}`,
    {
      method: "GET",
      requireAuth: true,
    }
  );
}
