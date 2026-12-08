/**
 * Bộ phân tích mã chứng thực chống giả mạo PDF (HMAC-SHA256)
 * Chuẩn mã: VT-XXXXXX-XXXXXXXX (ví dụ: VT-000532-1D5D9C34)
 */

export const AUDIT_CODE_STRICT_REGEX = /^VT-\d{4,10}-[A-F0-9]{6,16}$/;
const AUDIT_CODE_SEARCH_REGEX = /VT-\d{4,10}-[A-F0-9]{6,16}/i;

export function extractAuditCode(rawInput: string): string | null {
  if (!rawInput || typeof rawInput !== "string") {
    return null;
  }

  let candidate = rawInput.trim();
  if (!candidate) {
    return null;
  }

  try {
    candidate = decodeURIComponent(candidate);
  } catch {
    // Giữ nguyên chuỗi gốc nếu không phải percent-encoded hợp lệ
  }

  // Ưu tiên đọc tham số query ?verify=... nếu là URL QR đầy đủ
  const queryMatch = candidate.match(/[?&]verify=([^&#\s]+)/i);
  if (queryMatch && queryMatch[1]) {
    const inner = queryMatch[1].trim().toUpperCase();
    const direct = inner.match(AUDIT_CODE_SEARCH_REGEX);
    if (direct && direct[0]) {
      return direct[0].toUpperCase();
    }
  }

  const match = candidate.toUpperCase().match(AUDIT_CODE_SEARCH_REGEX);
  return match && match[0] ? match[0].toUpperCase() : null;
}

export function isValidAuditCode(code: string): boolean {
  if (!code || typeof code !== "string") return false;
  return AUDIT_CODE_STRICT_REGEX.test(code.trim().toUpperCase());
}
