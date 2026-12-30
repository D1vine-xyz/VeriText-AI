import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { extractAuditCode, isValidAuditCode } from "../qrParser.ts";
import {
  formatPercent,
  formatNumber,
  normalizeServerUrl,
  stripLeadingSymbols,
  getAuthorshipTierLabel,
  getRiskMeta,
  getReviewStatusMeta,
  getLanguageLabel,
  formatCompactDate,
  countWords,
  isShortStatisticalText,
  getGoogleAuthMeta,
} from "../formatters.ts";
import {
  DETECTION_PRESETS,
  getPresetLabel,
  getPresetThreshold,
  normalizePreset,
} from "../../constants/presets.ts";

describe("qrParser", () => {
  it("extracts raw canonical audit code", () => {
    assert.equal(extractAuditCode("VT-000532-1D5D9C34"), "VT-000532-1D5D9C34");
  });

  it("normalizes lowercase and surrounding whitespace", () => {
    assert.equal(extractAuditCode("   vt-000532-1d5d9c34 \n "), "VT-000532-1D5D9C34");
  });

  it("extracts audit code from full workspace verify URL", () => {
    assert.equal(
      extractAuditCode("http://localhost:8000/workspace?verify=VT-000532-1D5D9C34"),
      "VT-000532-1D5D9C34"
    );
  });

  it("extracts audit code from LAN root redirect URL and encoded URL", () => {
    assert.equal(
      extractAuditCode("http://192.168.1.5:8000/?verify=VT-000123-ABCDEF12"),
      "VT-000123-ABCDEF12"
    );
    assert.equal(
      extractAuditCode("http%3A%2F%2F192.168.1.5%3A8000%2F%3Fverify%3Dvt-000123-abcdef12&tab=verify"),
      "VT-000123-ABCDEF12"
    );
  });

  it("returns null for invalid, empty, or garbage QR payloads", () => {
    assert.equal(extractAuditCode(""), null);
    assert.equal(extractAuditCode("   "), null);
    assert.equal(extractAuditCode("https://example.com/hello"), null);
    assert.equal(extractAuditCode("VT-12-XYZ"), null);
    assert.equal(extractAuditCode("random text without code"), null);
  });

  it("validates strict audit code format via isValidAuditCode", () => {
    assert.equal(isValidAuditCode("VT-000532-1D5D9C34"), true);
    assert.equal(isValidAuditCode(" vt-000123-abcdef12 "), true);
    assert.equal(isValidAuditCode("http://localhost:8000/?verify=VT-000532-1D5D9C34"), false);
    assert.equal(isValidAuditCode("VT-123-ABC"), false);
    assert.equal(isValidAuditCode(""), false);
  });
});

describe("formatters", () => {
  it("normalizes bare IP, scheme, trailing slashes, and empty fallback", () => {
    assert.equal(normalizeServerUrl("192.168.1.8:8000"), "http://192.168.1.8:8000");
    assert.equal(normalizeServerUrl("https://api.veritext.ai///"), "https://api.veritext.ai");
    assert.equal(normalizeServerUrl("  http://localhost:8000/  "), "http://localhost:8000");
    assert.equal(normalizeServerUrl(""), "http://localhost:8000");
    assert.equal(normalizeServerUrl("   "), "http://localhost:8000");
  });

  it("clamps probabilities and formats percentages cleanly", () => {
    assert.equal(formatPercent(-0.2), "0.0%");
    assert.equal(formatPercent(1.4), "100.0%");
    assert.equal(formatPercent(0.977), "97.7%");
    assert.equal(formatPercent(0.5, 2), "50.00%");
    assert.equal(formatPercent(null), "0.0%");
    assert.equal(formatPercent(Number.NaN), "0.0%");
  });

  it("strips leading symbols and emoji prefixes while preserving Vietnamese text", () => {
    assert.equal(stripLeadingSymbols("🤖 Văn bản AI"), "Văn bản AI");
    assert.equal(stripLeadingSymbols("  ⚠️  Nghi vấn đạo văn"), "Nghi vấn đạo văn");
    assert.equal(stripLeadingSymbols("••• 100% đạt chuẩn"), "100% đạt chuẩn");
    assert.equal(stripLeadingSymbols("[23DTHD5] Tiểu luận — bai.docx"), "[23DTHD5] Tiểu luận — bai.docx");
    assert.equal(stripLeadingSymbols('"word" (ký tự ẩn)'), '"word" (ký tự ẩn)');
    assert.equal(stripLeadingSymbols(null), "");
  });

  it("maps authorship tier codes and sanitizes fallback labels", () => {
    assert.equal(getAuthorshipTierLabel("AI_PURE"), "AI sinh toàn phần");
    assert.equal(getAuthorshipTierLabel("HYBRID_MIXED"), "Văn bản lai (Người + AI)");
    assert.equal(getAuthorshipTierLabel("AI_ASSISTED"), "Nghi vấn AI biên tập");
    assert.equal(getAuthorshipTierLabel("HUMAN_PURE"), "Tự viết hoàn toàn");
    assert.equal(getAuthorshipTierLabel("🤖 AI sinh toàn phần"), "AI sinh toàn phần");
    assert.equal(getAuthorshipTierLabel(""), "Chưa phân loại");
  });

  it("maps risk levels, review statuses, and language labels", () => {
    assert.deepEqual(getRiskMeta("high"), { label: "Nguy cơ cao", tone: "danger" });
    assert.deepEqual(getRiskMeta("HIGH"), { label: "Nguy cơ cao", tone: "danger" });
    assert.deepEqual(getRiskMeta("MEDIUM"), { label: "Cần xem xét", tone: "warning" });
    assert.deepEqual(getRiskMeta("LOW"), { label: "Cảnh báo nhẹ", tone: "info" });
    assert.deepEqual(getRiskMeta("moderate"), { label: "Cần xem xét", tone: "warning" });
    assert.deepEqual(getRiskMeta("safe"), { label: "An toàn", tone: "success" });
    assert.deepEqual(getRiskMeta("NONE"), { label: "An toàn", tone: "success" });
    assert.deepEqual(getRiskMeta("other"), { label: "Chưa xếp hạng", tone: "neutral" });

    assert.deepEqual(getReviewStatusMeta("approved"), { label: "Đạt yêu cầu", tone: "success" });
    assert.deepEqual(getReviewStatusMeta("revise"), { label: "Cần chỉnh sửa", tone: "warning" });
    assert.deepEqual(getReviewStatusMeta("interview"), { label: "Yêu cầu giải trình", tone: "danger" });
    assert.deepEqual(getReviewStatusMeta(null), { label: "Chưa đánh giá", tone: "neutral" });

    assert.equal(getLanguageLabel("vi"), "Tiếng Việt (Hybrid v4: PhoBERT + XLM-R)");
    assert.equal(getLanguageLabel("en"), "Tiếng Anh (Hybrid v4: 3 PLMs + GPT-2)");
    assert.equal(getLanguageLabel("auto"), "Song ngữ tự động");
  });

  it("formats compact SQL/ISO timestamps and safe fallbacks", () => {
    assert.equal(formatCompactDate("2026-12-08 14:35:22"), "08/12/2026 14:35");
    assert.equal(formatCompactDate("2026-01-05 09:05"), "05/01/2026 09:05");
    assert.equal(formatCompactDate(""), "--");
    assert.equal(formatCompactDate(null), "--");
    assert.equal(formatCompactDate("08/12/2026"), "08/12/2026");
  });

  it("counts words accurately across irregular whitespace and formats numbers", () => {
    assert.equal(countWords(""), 0);
    assert.equal(countWords("   \n\t  "), 0);
    assert.equal(countWords("Kiểm tra   văn bản   tiếng Việt"), 6);
    assert.equal(formatNumber(null), "0");
    assert.equal(formatNumber(1234.6), (1235).toLocaleString("vi-VN"));
  });
});

describe("text-genre AI detection presets", () => {
  it("exposes all 8 synchronized text-genre presets with valid thresholds and fallback", () => {
    assert.equal(DETECTION_PRESETS.length, 8);
    assert.equal(getPresetThreshold("strict"), 0.3);
    assert.equal(getPresetThreshold("thesis"), 0.35);
    assert.equal(getPresetThreshold("academic_essay"), 0.4);
    assert.equal(getPresetThreshold("balanced"), 0.5);
    assert.equal(getPresetThreshold("journalism"), 0.55);
    assert.equal(getPresetThreshold("formal_doc"), 0.6);
    assert.equal(getPresetThreshold("literature"), 0.65);
    assert.equal(getPresetThreshold("lenient"), 0.7);
    assert.equal(normalizePreset("unknown_genre"), "balanced");
    assert.match(getPresetLabel("literature"), /Văn học/i);
  });

  it("flags short statistical inputs (< 35 words) accurately while ignoring empty strings", () => {
    assert.equal(isShortStatisticalText(""), false);
    assert.equal(isShortStatisticalText("   \n\t "), false);
    assert.equal(isShortStatisticalText("Câu ngắn chỉ có bảy từ thôi."), true);
    const thirtyFour = Array.from({ length: 34 }, (_, i) => `tu${i}`).join(" ");
    const thirtyFive = Array.from({ length: 35 }, (_, i) => `tu${i}`).join(" ");
    assert.equal(isShortStatisticalText(thirtyFour), true);
    assert.equal(isShortStatisticalText(thirtyFive), false);
  });

  it("resolves Google OAuth 2.0 link status metadata for local, linked, and pure Google accounts", () => {
    const localMeta = getGoogleAuthMeta({ auth_provider: "local", is_google_linked: false });
    assert.equal(localMeta.linked, false);
    assert.equal(localMeta.pureGoogle, false);
    assert.equal(localMeta.label, "Email & Mật khẩu");

    const linkedMeta = getGoogleAuthMeta({ auth_provider: "local", is_google_linked: true });
    assert.equal(linkedMeta.linked, true);
    assert.equal(linkedMeta.pureGoogle, false);
    assert.equal(linkedMeta.label, "Đã liên kết Google");

    const googleMeta = getGoogleAuthMeta({ auth_provider: "google", is_google_linked: true });
    assert.equal(googleMeta.linked, true);
    assert.equal(googleMeta.pureGoogle, true);
    assert.equal(googleMeta.label, "Google OAuth 2.0");
  });
});
