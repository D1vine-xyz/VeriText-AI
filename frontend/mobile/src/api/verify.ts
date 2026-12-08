import { apiRequest } from "./client";
import type { VerifyAuditResponse } from "./types";

export async function verifyAuditCodeApi(
  auditCode: string
): Promise<VerifyAuditResponse> {
  const clean = encodeURIComponent(auditCode.trim().toUpperCase());
  return apiRequest<VerifyAuditResponse>(`/api/v1/verify/${clean}`, {
    method: "GET",
    skipAuth: true,
    timeoutMs: 15000,
  });
}
