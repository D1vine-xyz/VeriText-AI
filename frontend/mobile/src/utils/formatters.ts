export type SemanticTone = "danger" | "warning" | "success" | "info" | "neutral";

export function formatPercent(probability01: number | null | undefined, digits = 1): string {
  const safe = Number.isFinite(Number(probability01)) ? Number(probability01) : 0;
  const clamped = Math.max(0, Math.min(1, safe));
  return `${(clamped * 100).toFixed(digits)}%`;
}

export function formatNumber(value: number | null | undefined): string {
  const n = Number(value);
  if (!Number.isFinite(n)) return "0";
  return Math.round(n).toLocaleString("vi-VN");
}

export function normalizeServerUrl(raw: string): string {
  const cleaned = (raw || "").trim().replace(/\s+/g, "");
  if (!cleaned) return "http://localhost:8000";
  const withScheme = /^https?:\/\//i.test(cleaned) ? cleaned : `http://${cleaned}`;
  return withScheme.replace(/\/+$/, "");
}

/**
 * Loại bỏ các ký tự biểu tượng/emoji đầu chuỗi từ backend (nếu có) để UI phẳng sạch 0 emoji.
 */
export function stripLeadingSymbols(raw: string | null | undefined): string {
  if (!raw) return "";
  // Chỉ loại bỏ emoji/ký tự trang trí/dấu đầu dòng, GIỮ NGUYÊN ngoặc [23DTHD5], ("...") và văn bản học thuật
  return String(raw)
    .replace(/^[\s\p{Extended_Pictographic}\p{So}\p{Sk}•·▪▫►▶★☆✓✔✕✖⚠⚡🔒🔓🔍📄📊📌⭐✨🤖✅❌❗❓\uFE0F\u200D]+/u, "")
    .trim();
}

export function getAuthorshipTierLabel(tierCodeOrLabel: string | null | undefined): string {
  const raw = String(tierCodeOrLabel || "").trim();
  const map: Record<string, string> = {
    AI_PURE: "AI sinh toàn phần",
    HYBRID_MIXED: "Văn bản lai (Người + AI)",
    AI_ASSISTED: "Nghi vấn AI biên tập",
    HUMAN_PURE: "Tự viết hoàn toàn",
  };
  if (map[raw]) return map[raw];
  return stripLeadingSymbols(raw) || "Chưa phân loại";
}

export function getRiskMeta(riskLevel: string | null | undefined): {
  label: string;
  tone: SemanticTone;
} {
  const norm = String(riskLevel || "").trim().toLowerCase();
  switch (norm) {
    case "high":
      return { label: "Nguy cơ cao", tone: "danger" };
    case "moderate":
    case "medium":
      return { label: "Cần xem xét", tone: "warning" };
    case "low":
      return { label: "Cảnh báo nhẹ", tone: "info" };
    case "safe":
    case "none":
      return { label: "An toàn", tone: "success" };
    default:
      return { label: "Chưa xếp hạng", tone: "neutral" };
  }
}

export function getReviewStatusMeta(status: string | null | undefined): {
  label: string;
  tone: SemanticTone;
} {
  switch (status) {
    case "approved":
      return { label: "Đạt yêu cầu", tone: "success" };
    case "revise":
      return { label: "Cần chỉnh sửa", tone: "warning" };
    case "interview":
      return { label: "Yêu cầu giải trình", tone: "danger" };
    default:
      return { label: "Chưa đánh giá", tone: "neutral" };
  }
}

export function getLanguageLabel(lang: string | null | undefined): string {
  if (lang === "vi") return "Tiếng Việt (Hybrid v4: PhoBERT + XLM-R)";
  if (lang === "en") return "Tiếng Anh (Hybrid v4: 3 PLMs + GPT-2)";
  return "Song ngữ tự động";
}

export function formatCompactDate(ts: string | null | undefined): string {
  if (!ts) return "--";
  const str = String(ts).trim();
  const m = str.match(/^(\d{4})-(\d{2})-(\d{2})\s+(\d{2}:\d{2})/);
  if (m) {
    return `${m[3]}/${m[2]}/${m[1]} ${m[4]}`;
  }
  return str;
}

export function countWords(text: string): number {
  const clean = (text || "").trim();
  if (!clean) return 0;
  return clean.split(/\s+/).length;
}

export function isShortStatisticalText(text: string, minWords = 35): boolean {
  const wc = countWords(text);
  return wc > 0 && wc < Math.max(1, minWords);
}

export function getGoogleAuthMeta(
  user?: { auth_provider?: string | null; is_google_linked?: boolean | null } | null
): {
  label: string;
  linked: boolean;
  pureGoogle: boolean;
  tone: SemanticTone;
  detail: string;
} {
  const provider = String(user?.auth_provider || "local").trim().toLowerCase();
  const pureGoogle = provider === "google";
  const linked = Boolean(user?.is_google_linked || pureGoogle);
  if (pureGoogle) {
    return {
      label: "Google OAuth 2.0",
      linked: true,
      pureGoogle: true,
      tone: "success",
      detail:
        "Tài khoản đang xác thực qua Google OAuth 2.0 đồng bộ trực tiếp với SQL Server.",
    };
  }
  if (linked) {
    return {
      label: "Đã liên kết Google",
      linked: true,
      pureGoogle: false,
      tone: "success",
      detail:
        "Tài khoản đã liên kết Google OAuth 2.0 (có thể đăng nhập bằng cả Email/Mật khẩu và Google).",
    };
  }
  return {
    label: "Email & Mật khẩu",
    linked: false,
    pureGoogle: false,
    tone: "neutral",
    detail:
      "Tài khoản dùng Email/Mật khẩu nội bộ. Bạn có thể liên kết thêm Google 1 chạm trên Web Workspace (/workspace).",
  };
}
