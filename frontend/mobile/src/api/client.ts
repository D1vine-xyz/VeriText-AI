import type { HealthResponse } from "./types";
import { useAuthStore } from "../stores/authStore";
import { useSettingsStore } from "../stores/settingsStore";
import { normalizeServerUrl } from "../utils/formatters";

export class ApiClientError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiClientError";
    this.status = status;
    this.detail = detail;
  }
}

export interface ApiRequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  formData?: FormData;
  /**
   * Nếu true và người dùng chưa đăng nhập (chế độ Khách theo Phương án 2),
   * chặn cục bộ trước khi gửi HTTP để đảm bảo tuyệt đối 0 lỗi 401 mạng.
   */
  requireAuth?: boolean;
  /** Bỏ qua gắn JWT (dùng cho các endpoint công khai như /health, /verify) */
  skipAuth?: boolean;
  timeoutMs?: number;
  baseUrlOverride?: string;
  signal?: AbortSignal;
}

export function getServerBaseUrl(override?: string): string {
  if (override) return normalizeServerUrl(override);
  return normalizeServerUrl(useSettingsStore.getState().serverBaseUrl);
}

export function getAuthorizedUrl(path: string): {
  url: string;
  headers: Record<string, string>;
} {
  const base = getServerBaseUrl();
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const token = useAuthStore.getState().token;
  const headers: Record<string, string> = {};
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  return { url: `${base}${cleanPath}`, headers };
}

export async function apiRequest<T>(
  path: string,
  options: ApiRequestOptions = {}
): Promise<T> {
  const {
    method = "GET",
    body,
    formData,
    requireAuth = false,
    skipAuth = false,
    timeoutMs = 25000,
    baseUrlOverride,
    signal,
  } = options;

  const token = useAuthStore.getState().token;
  if (requireAuth && !token) {
    throw new ApiClientError(
      401,
      "Tính năng này yêu cầu đăng nhập tài khoản Sinh viên hoặc Giảng viên."
    );
  }

  const baseUrl = getServerBaseUrl(baseUrlOverride);
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${baseUrl}${cleanPath}`;

  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  if (!skipAuth && token) {
    headers.Authorization = `Bearer ${token}`;
  }
  if (!formData && body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      clearTimeout(timer);
      throw new ApiClientError(0, "Yêu cầu đã bị hủy.");
    }
    signal.addEventListener("abort", onExternalAbort);
  }

  try {
    const res = await fetch(url, {
      method,
      headers,
      body: formData ? formData : body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });

    const contentType = res.headers.get("content-type") || "";
    const isJson = contentType.includes("application/json");
    const parsed = isJson ? await res.json().catch(() => null) : await res.text().catch(() => "");

    if (!res.ok) {
      let detail = `Máy chủ phản hồi lỗi HTTP ${res.status}.`;
      if (parsed && typeof parsed === "object" && "detail" in parsed) {
        const rawDetail = (parsed as { detail?: unknown }).detail;
        if (typeof rawDetail === "string" && rawDetail.trim()) {
          detail = rawDetail;
        } else if (Array.isArray(rawDetail) && rawDetail.length > 0) {
          const first = rawDetail[0] as { msg?: string };
          if (first?.msg) detail = first.msg;
        }
      }
      if (res.status === 401 && token && !cleanPath.includes("/auth/login")) {
        await useAuthStore.getState().clearSession();
      }
      throw new ApiClientError(res.status, detail);
    }

    if (!isJson && res.status !== 204) {
      throw new ApiClientError(
        res.status,
        `Địa chỉ ${baseUrl} không trả về JSON hợp lệ của VeriText AI Backend (Content-Type: ${contentType || "không xác định"}).`
      );
    }

    return parsed as T;
  } catch (err: unknown) {
    if (err instanceof ApiClientError) {
      throw err;
    }
    if (err instanceof Error && err.name === "AbortError") {
      throw new ApiClientError(
        408,
        `Hết thời gian chờ phản hồi từ ${baseUrl}. Nếu đang quét OCR tệp lớn, hãy thử lại.`
      );
    }
    throw new ApiClientError(
      0,
      `Không thể kết nối máy chủ FastAPI tại ${baseUrl}. Hãy kiểm tra server đã bật (start_server.bat) hoặc đổi địa chỉ IP trong tab Tài khoản.`
    );
  } finally {
    clearTimeout(timer);
    if (signal) {
      signal.removeEventListener("abort", onExternalAbort);
    }
  }
}

export async function pingHealth(customBaseUrl?: string): Promise<HealthResponse> {
  return apiRequest<HealthResponse>("/health", {
    method: "GET",
    skipAuth: true,
    timeoutMs: 6000,
    baseUrlOverride: customBaseUrl,
  });
}
