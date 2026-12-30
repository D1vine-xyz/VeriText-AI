/**
 * VeriText AI - Web Dashboard Single Page Application Logic
 * Đồ án Chuyên ngành Kỹ thuật Phần mềm (Chủ đề 6)
 */

const API_BASE = window.location.protocol === "file:" ? "http://localhost:8000" : "";

// Global State
let currentScanId = null;
let currentAuditCode = null;
let currentUploadedFile = null;
let currentUser = null;
let lastRenderedResult = null;
let progressStepTimers = [];

// ==============================================================================
// 0. HỆ THỐNG THÔNG BÁO TOAST CHUẨN SAAS (THAY THẾ HOÀN TOÀN ALERT TRÌNH DUYỆT)
// ==============================================================================

const TOAST_ICONS = {
  success: `<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>`,
  error: `<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>`,
  warning: `<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>`,
  info: `<svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>`,
};

function showToast(message, type = "info", duration = 3800) {
  const container = document.getElementById("toast-container");
  if (!container) return;

  const toast = document.createElement("div");
  const safeType = TOAST_ICONS[type] ? type : "info";
  toast.className = `toast-item toast-${safeType}`;
  const progressHtml = duration > 0
    ? `<div class="toast-progress-bar" style="--toast-duration: ${duration}ms"></div>`
    : "";
  toast.innerHTML = `
    ${TOAST_ICONS[safeType]}
    <div class="toast-msg">${escapeHtml(String(message || ""))}</div>
    <button type="button" class="toast-close" aria-label="Đóng">&times;</button>
    ${progressHtml}
  `;

  const removeToast = () => {
    if (!toast.parentNode) return;
    toast.classList.add("toast-leaving");
    setTimeout(() => toast.remove(), 200);
  };

  toast.querySelector(".toast-close")?.addEventListener("click", removeToast);
  container.appendChild(toast);

  if (duration > 0) {
    setTimeout(removeToast, duration);
  }
}

function getAuthHeaders() {
  const token = localStorage.getItem("veritext_token");
  return token ? { "Authorization": `Bearer ${token}` } : {};
}

// DOM Elements - Auth & Roles
const btnOpenAuth = document.getElementById("btn-open-auth");
const userProfileBox = document.getElementById("user-profile-box");
const userRoleBadge = document.getElementById("user-role-badge");
const userDisplayName = document.getElementById("user-display-name");
const btnLogout = document.getElementById("btn-logout");

const authModal = document.getElementById("auth-modal");
const btnCloseAuthModal = document.getElementById("btn-close-auth-modal");
const tabBtnLogin = document.getElementById("tab-btn-login");
const tabBtnRegister = document.getElementById("tab-btn-register");
const formLogin = document.getElementById("form-login");
const formRegister = document.getElementById("form-register");
const authAlert = document.getElementById("auth-alert");

const btnQuickTeacher = document.getElementById("btn-quick-teacher");
const btnQuickStudent = document.getElementById("btn-quick-student");
const labelRoleStudent = document.getElementById("label-role-student");
const labelRoleTeacher = document.getElementById("label-role-teacher");

// DOM Elements - Navigation
const navTabsWrap = document.getElementById("nav-tabs");
const navTabIndicator = document.getElementById("nav-tab-indicator");
const navTabs = document.querySelectorAll(".nav-tab");
const tabPanes = document.querySelectorAll(".tab-pane");
const serverStatusEl = document.getElementById("server-status");
const serverStatusTextEl = document.getElementById("server-status-text");
const scanLaserOverlay = document.getElementById("scan-laser-overlay");

const activeCountUpFrames = new WeakMap();

const UI_SVG = {
  pdf: '<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>',
  eye: '<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/></svg>',
  eyeOff: '<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M9.88 9.88a3 3 0 1 0 4.24 4.24"/><path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.526 13.526 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><line x1="2" y1="2" x2="22" y2="22"/></svg>',
  trash: '<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/></svg>',
  aiVerdict: '<svg class="ui-icon" style="width:22px;height:22px;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2v4"/><rect width="16" height="12" x="4" y="8" rx="2"/><path d="M2 14h2"/><path d="M20 14h2"/><path d="M15 13v2"/><path d="M9 13v2"/></svg>',
  humanVerdict: '<svg class="ui-icon" style="width:22px;height:22px;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>',
};

function isReducedMotionPreferred() {
  return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}

function animateNumericValue(el, targetVal, formatter, durationMs = 640) {
  if (!el) return;
  const numTarget = Number(targetVal);
  if (!Number.isFinite(numTarget) || isReducedMotionPreferred()) {
    el.textContent = formatter(Number.isFinite(numTarget) ? numTarget : 0);
    return;
  }
  const prevRaf = activeCountUpFrames.get(el);
  if (prevRaf) cancelAnimationFrame(prevRaf);

  const startTime = performance.now();
  const step = (now) => {
    const t = Math.min(1, (now - startTime) / durationMs);
    const eased = t === 1 ? 1 : 1 - Math.pow(2, -10 * t);
    el.textContent = formatter(numTarget * eased);
    if (t < 1) {
      activeCountUpFrames.set(el, requestAnimationFrame(step));
    } else {
      el.textContent = formatter(numTarget);
      activeCountUpFrames.delete(el);
    }
  };
  activeCountUpFrames.set(el, requestAnimationFrame(step));
}

function updateNavTabIndicator(activeTabEl) {
  if (!navTabsWrap || !navTabIndicator) return;
  const target = activeTabEl || navTabsWrap.querySelector(".nav-tab.active");
  if (!target || target.offsetWidth === 0) {
    navTabsWrap.classList.remove("has-indicator");
    return;
  }
  navTabIndicator.style.width = `${target.offsetWidth}px`;
  navTabIndicator.style.transform = `translateX(${target.offsetLeft}px)`;
  navTabsWrap.classList.add("has-indicator");
}

function initWorldClassMotion() {
  // 1. Sliding Active Pill Indicator cho Navbar Tabs (đo ngay lập tức + sau load/font/resize)
  updateNavTabIndicator();
  requestAnimationFrame(() => updateNavTabIndicator());
  window.addEventListener("load", () => updateNavTabIndicator(), { once: true });
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => updateNavTabIndicator()).catch(() => {});
  }
  if (typeof ResizeObserver !== "undefined" && navTabsWrap) {
    const ro = new ResizeObserver(() => updateNavTabIndicator());
    ro.observe(navTabsWrap);
  }
  window.addEventListener("resize", () => updateNavTabIndicator(), { passive: true });

  // 2. Glass Elevation khi cuộn trang
  const navbar = document.querySelector(".navbar");
  if (navbar) {
    const syncScrollNav = () => {
      navbar.classList.toggle("is-scrolled", window.scrollY > 12);
    };
    syncScrollNav();
    window.addEventListener("scroll", syncScrollNav, { passive: true });
  }

  // 3. Cursor Spotlight trên thẻ nhập liệu chính
  if (dropZone && !isReducedMotionPreferred()) {
    let spotRaf = null;
    dropZone.addEventListener("pointermove", (e) => {
      if (spotRaf) return;
      const clientX = e.clientX;
      const clientY = e.clientY;
      spotRaf = requestAnimationFrame(() => {
        spotRaf = null;
        const rect = dropZone.getBoundingClientRect();
        dropZone.style.setProperty("--spot-x", `${(clientX - rect.left).toFixed(1)}px`);
        dropZone.style.setProperty("--spot-y", `${(clientY - rect.top).toFixed(1)}px`);
      });
    }, { passive: true });
  }

  // 4. Nền phẳng học thuật — không chạy Canvas hạt nơ-ron/cực quang màu mè
}

// DOM Elements - Inspector
const dropZone = document.getElementById("drop-zone");
const fileInput = document.getElementById("file-input");
const fileInfoBar = document.getElementById("file-info");
const fileNameEl = document.getElementById("file-name");
const fileSizeEl = document.getElementById("file-size");
const btnRemoveFile = document.getElementById("btn-remove-file");

const textInput = document.getElementById("text-input");
const statWords = document.getElementById("stat-words");
const statChars = document.getElementById("stat-chars");
const statSentences = document.getElementById("stat-sentences");
const thresholdRange = document.getElementById("threshold-range");
const thresholdVal = document.getElementById("threshold-val");

const btnQuickScan = document.getElementById("btn-quick-scan");
const spinner = document.getElementById("spinner");
let isAnalyzing = false;
const btnUpload = document.getElementById("btn-upload");
const btnPaste = document.getElementById("btn-paste");
const btnClear = document.getElementById("btn-clear");
const btnSampleAi = document.getElementById("btn-sample-ai");
const btnSampleHuman = document.getElementById("btn-sample-human");
const btnSampleAiVi = document.getElementById("btn-sample-ai-vi");
const btnSampleLitVi = document.getElementById("btn-sample-lit-vi");
const btnSampleHumanVi = document.getElementById("btn-sample-human-vi");
const btnSampleBypass = document.getElementById("btn-sample-bypass");
const btnExportPdf = document.getElementById("btn-export-pdf");
const resultActions = document.getElementById("result-actions");

// DOM Elements - Text-Genre AI Check Presets & Smart Filters (Single Source of Truth)
let AI_CHECK_PRESETS = [
  {
    key: "strict",
    threshold: 0.30,
    short_label: "Nghiên cứu khoa học",
    label: "Nghiên cứu khoa học / Bài báo (30%)",
    description: "Siết chặt dấu hiệu AI cho bài báo khoa học, nghiên cứu công bố và báo cáo thực nghiệm.",
    recommended_filter_quotes: false,
    recommended_filter_references: true,
  },
  {
    key: "thesis",
    threshold: 0.35,
    short_label: "Khóa luận / Luận văn",
    label: "Khóa luận / Luận văn tốt nghiệp (35%)",
    description: "Phù hợp khóa luận, đồ án tốt nghiệp và luận văn cần độ nguyên bản cao.",
    recommended_filter_quotes: false,
    recommended_filter_references: true,
  },
  {
    key: "academic_essay",
    threshold: 0.40,
    short_label: "Bài luận học thuật",
    label: "Bài luận / Nghị luận / Essay (40%)",
    description: "Phù hợp bài luận nghị luận, Essay tiếng Anh (IELTS/TOEFL) và bài phân tích chuyên sâu.",
    recommended_filter_quotes: false,
    recommended_filter_references: true,
  },
  {
    key: "balanced",
    threshold: 0.50,
    short_label: "Tiểu luận / Tổng quát",
    label: "Tiểu luận / Báo cáo tổng quát (50%)",
    description: "Mặc định cân bằng giữa độ nhạy phát hiện văn AI và tỷ lệ chống báo oan.",
    recommended_filter_quotes: false,
    recommended_filter_references: true,
  },
  {
    key: "journalism",
    threshold: 0.55,
    short_label: "Báo chí / Truyền thông",
    label: "Báo chí / Tin tức / Truyền thông (55%)",
    description: "Phù hợp bài báo, bản tin, phóng sự và nội dung PR có nhiều câu trích dẫn phát ngôn.",
    recommended_filter_quotes: true,
    recommended_filter_references: false,
  },
  {
    key: "formal_doc",
    threshold: 0.60,
    short_label: "Pháp luật / Kỹ thuật",
    label: "Hành chính / Pháp luật / Kỹ thuật (60%)",
    description: "Nới ngưỡng cho văn bản pháp lý, quy định, hợp đồng và đặc tả kỹ thuật dùng cấu trúc chuẩn mực.",
    recommended_filter_quotes: true,
    recommended_filter_references: true,
  },
  {
    key: "literature",
    threshold: 0.65,
    short_label: "Bài văn / Văn học",
    label: "Bài văn / Văn học / Sáng tác (65%)",
    description: "Phù hợp bài làm văn, truyện ngắn, tản văn, cảm thụ văn học — tránh báo nhầm nhịp điệu biểu cảm.",
    recommended_filter_quotes: true,
    recommended_filter_references: false,
  },
  {
    key: "lenient",
    threshold: 0.70,
    short_label: "Blog / Tham khảo",
    label: "Blog / Nội dung số / Tham khảo (70%)",
    description: "Phù hợp blog, mạng xã hội, dàn ý hoặc bản nháp — chỉ cảnh báo khi dấu hiệu AI rất rõ ràng.",
    recommended_filter_quotes: false,
    recommended_filter_references: false,
  },
];

function getPresetMeta(key) {
  const clean = String(key || "").trim().toLowerCase();
  return AI_CHECK_PRESETS.find((p) => p.key === clean) || null;
}

function getPresetThreshold(key, fallback = 0.5) {
  const meta = getPresetMeta(key);
  return meta ? Number(meta.threshold) : fallback;
}

function getPresetPct(key, fallback = 50) {
  return Math.round(getPresetThreshold(key, fallback / 100) * 100);
}

function getPresetShortLabel(key) {
  const meta = getPresetMeta(key);
  return meta ? meta.short_label : "Tiểu luận / Tổng quát";
}

function getPresetFullLabel(key) {
  const meta = getPresetMeta(key);
  return meta ? meta.label : "Tiểu luận / Báo cáo tổng quát (50%)";
}

function findPresetByPct(pct) {
  const target = Math.round(Number(pct));
  const hit = AI_CHECK_PRESETS.find((p) => Math.round(Number(p.threshold) * 100) === target);
  return hit ? hit.key : null;
}

function populatePresetSelect(selectEl, selectedKey = "balanced", includeCustom = false) {
  if (!selectEl) return;
  selectEl.innerHTML = "";
  AI_CHECK_PRESETS.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p.key;
    opt.textContent = p.label;
    selectEl.appendChild(opt);
  });
  if (includeCustom) {
    const cOpt = document.createElement("option");
    cOpt.value = "custom";
    cOpt.textContent = "Ngưỡng tùy chỉnh";
    cOpt.hidden = true;
    selectEl.appendChild(cOpt);
  }
  const hasVal = Array.from(selectEl.options).some((o) => o.value === selectedKey);
  selectEl.value = hasVal ? selectedKey : (includeCustom ? "custom" : "balanced");
}

function updateScanPresetHint(presetKey, customPct = null) {
  const hintText = document.getElementById("scan-preset-hint-text");
  if (!hintText) return;
  const meta = getPresetMeta(presetKey);
  if (meta) {
    hintText.textContent = meta.description;
  } else {
    const pct = customPct ?? Number(thresholdRange?.value || 50);
    hintText.textContent = `Đang dùng ngưỡng nhận diện AI tùy chỉnh (${pct}%). Kéo thanh trượt hoặc chọn thể loại văn bản phù hợp.`;
  }
}

function updateDrawerPresetDesc(presetKey, customPct = null) {
  const descEl = document.getElementById("sb-default-preset-desc");
  if (!descEl) return;
  const meta = getPresetMeta(presetKey);
  if (meta) {
    descEl.textContent = meta.description;
  } else {
    const pct = customPct ?? Number(document.getElementById("sb-pref-threshold-range")?.value || 50);
    descEl.textContent = `Ngưỡng nhận diện AI tùy chỉnh (${pct}%).`;
  }
}

async function syncPresetsFromBackend() {
  try {
    const res = await fetch(`${API_BASE}/api/v1/presets`);
    if (!res.ok) return;
    const data = await res.json();
    if (Array.isArray(data.presets) && data.presets.length > 0) {
      AI_CHECK_PRESETS = data.presets;
      const curScan = currentStrictnessPreset || "custom";
      populatePresetSelect(scanPresetSelect, curScan, true);
      const sbSel = document.getElementById("sb-default-preset-select");
      if (sbSel) populatePresetSelect(sbSel, sbSel.value || "balanced", true);
      if (batchPresetSelect) populatePresetSelect(batchPresetSelect, batchPresetSelect.value || "balanced", false);
      const driveSel = document.getElementById("drive-input-assign-preset");
      if (driveSel) populatePresetSelect(driveSel, driveSel.value || "balanced", false);
      const driveEditSel = document.getElementById("drive-edit-assign-preset");
      if (driveEditSel) populatePresetSelect(driveEditSel, driveEditSel.value || "balanced", false);
      updateScanPresetHint(currentStrictnessPreset);
    }
  } catch (_) {}
}

const scanPresetSelect = document.getElementById("scan-preset-select");
const chkFilterQuotes = document.getElementById("chk-filter-quotes");
const chkFilterReferences = document.getElementById("chk-filter-references");
let currentStrictnessPreset = "balanced";

// DOM Elements - Forensics, Anti-Bypass, Authorship Tier & XAI
const bypassWarningBanner = document.getElementById("bypass-warning-banner");
const bypassRiskBadge = document.getElementById("bypass-risk-badge");
const bypassBannerSummary = document.getElementById("bypass-banner-summary");
const bypassSamplesRow = document.getElementById("bypass-samples-row");

const filterInfoBanner = document.getElementById("filter-info-banner");
const filterInfoText = document.getElementById("filter-info-text");
const ocrInfoBanner = document.getElementById("ocr-info-banner");
const ocrInfoText = document.getElementById("ocr-info-text");

const authorshipTierBox = document.getElementById("authorship-tier-box");
const authorshipTierBadge = document.getElementById("authorship-tier-badge");
const authorshipTierReason = document.getElementById("authorship-tier-reason");

const xaiEvidenceBox = document.getElementById("xai-evidence-box");
const xaiBurstinessVal = document.getElementById("xai-burstiness-val");
const xaiBurstinessBar = document.getElementById("xai-burstiness-bar");
const xaiBurstinessLabel = document.getElementById("xai-burstiness-label");
const xaiPerplexityVal = document.getElementById("xai-perplexity-val");
const xaiPerplexityBar = document.getElementById("xai-perplexity-bar");
const xaiPerplexityLabel = document.getElementById("xai-perplexity-label");
const xaiMattrVal = document.getElementById("xai-mattr-val");
const xaiMattrBar = document.getElementById("xai-mattr-bar");
const xaiMattrLabel = document.getElementById("xai-mattr-label");
const xaiClichesWrap = document.getElementById("xai-cliches-wrap");
const xaiClichesRow = document.getElementById("xai-cliches-row");
const xaiBulletsList = document.getElementById("xai-bullets-list");

// DOM Elements - Results
const resultPlaceholder = document.getElementById("result-placeholder");
const resultContent = document.getElementById("result-content");
const verdictBanner = document.getElementById("verdict-banner");
const verdictIcon = document.getElementById("verdict-icon");
const verdictTitle = document.getElementById("verdict-title");
const verdictSubtitle = document.getElementById("verdict-subtitle");
const verdictPercent = document.getElementById("verdict-percent");
const verdictLangBadge = document.getElementById("verdict-lang-badge");

const metricHumanProb = document.getElementById("metric-human-prob");
const metricConfidence = document.getElementById("metric-confidence");
const metricLatency = document.getElementById("metric-latency");
const metricCoverage = document.getElementById("metric-coverage");

const modelsBoxTitle = document.getElementById("models-box-title");
const nameModel1 = document.getElementById("name-model-1");
const weightModel1 = document.getElementById("weight-model-1");
const barLongformer = document.getElementById("bar-longformer");
const probLongformer = document.getElementById("prob-longformer");

const nameModel2 = document.getElementById("name-model-2");
const weightModel2 = document.getElementById("weight-model-2");
const barBert = document.getElementById("bar-bert");
const probBert = document.getElementById("prob-bert");

const nameModel3 = document.getElementById("name-model-3");
const weightModel3 = document.getElementById("weight-model-3");
const barRoberta = document.getElementById("bar-roberta");
const probRoberta = document.getElementById("prob-roberta");
const annotatedDocContainer = document.getElementById("annotated-doc-container");
const sentencesContainer = document.getElementById("sentences-container");
const btnViewAnnotated = document.getElementById("btn-view-annotated");
const btnViewList = document.getElementById("btn-view-list");
const btnCopyAuditCode = document.getElementById("btn-copy-audit-code");
const resultAuditCodeEl = document.getElementById("result-audit-code");
const btnCopySummary = document.getElementById("btn-copy-summary");
const verdictRingProgress = document.getElementById("verdict-ring-progress");
const sentenceDistWrap = document.getElementById("sentence-dist-wrap");
const distSegRed = document.getElementById("dist-seg-red");
const distSegYellow = document.getElementById("dist-seg-yellow");
const distSegGreen = document.getElementById("dist-seg-green");
const distSummaryText = document.getElementById("dist-summary-text");
const sentenceTooltip = document.getElementById("sentence-tooltip");
const btnSampleMenu = document.getElementById("btn-sample-menu");
const sampleDropdownMenu = document.getElementById("sample-dropdown-menu");
const analysisProgressBar = document.getElementById("analysis-progress-bar");
const progStep1 = document.getElementById("prog-step-1");
const progStep2 = document.getElementById("prog-step-2");
const progStep3 = document.getElementById("prog-step-3");

// DOM Elements - History & Filters
const kpiTotalScans = document.getElementById("kpi-total-scans");
const kpiAiRate = document.getElementById("kpi-ai-rate");
const kpiTotalWords = document.getElementById("kpi-total-words");
const kpiAvgLatency = document.getElementById("kpi-avg-latency");
const historyTableBody = document.getElementById("history-table-body");
const btnRefreshHistory = document.getElementById("btn-refresh-history");
const histSearchInput = document.getElementById("hist-search-input");
const histFilterLang = document.getElementById("hist-filter-lang");
const histFilterVerdict = document.getElementById("hist-filter-verdict");
const histFilterBypass = document.getElementById("hist-filter-bypass");

// DOM Elements - Verify Certificate Modal
const btnOpenVerify = document.getElementById("btn-open-verify");
const verifyModal = document.getElementById("verify-modal");
const btnCloseVerifyModal = document.getElementById("btn-close-verify-modal");
const formVerifyCert = document.getElementById("form-verify-cert");
const verifyCodeInput = document.getElementById("verify-code-input");
const btnSubmitVerify = document.getElementById("btn-submit-verify");
const verifyResultBox = document.getElementById("verify-result-box");


// ==============================================================================
// 1. KHỞI TẠO & ĐIỀU HƯỚNG TABS
// ==============================================================================

document.addEventListener("DOMContentLoaded", () => {
  // Theme Toggle Sync with Butter-Smooth Bidirectional Circular View Transition
  const btnThemeToggle = document.getElementById("btn-theme-toggle");
  let isThemeAnimating = false;

  function syncThemeButtonA11y(theme) {
    if (!btnThemeToggle) return;
    const isDark = theme === "dark";
    btnThemeToggle.setAttribute("aria-pressed", String(isDark));
    btnThemeToggle.title = isDark ? "Chuyển sang Chế độ Sáng" : "Chuyển sang Chế độ Tối";
  }

  const initialTheme = document.documentElement.getAttribute("data-theme") || "light";
  syncThemeButtonA11y(initialTheme);

  if (btnThemeToggle) {
    btnThemeToggle.addEventListener("click", () => {
      if (isThemeAnimating) return;

      const root = document.documentElement;
      const activeTheme = root.getAttribute("data-theme") || "light";
      const nextTheme = activeTheme === "dark" ? "light" : "dark";
      const toDark = nextTheme === "dark";

      const applyTheme = () => {
        root.setAttribute("data-theme", nextTheme);
        syncThemeButtonA11y(nextTheme);
        try {
          localStorage.setItem("veritext_theme", nextTheme);
        } catch (err) {}
      };

      const prefersReducedMotion =
        window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

      // GPU-composited Bidirectional Circular Reveal (không xung đột CSS transition)
      if (document.startViewTransition && !prefersReducedMotion) {
        isThemeAnimating = true;
        const rect = btnThemeToggle.getBoundingClientRect();
        const x = rect.left + rect.width / 2;
        const y = rect.top + rect.height / 2;
        const endRadius = Math.hypot(
          Math.max(x, window.innerWidth - x),
          Math.max(y, window.innerHeight - y)
        );

        const dirClass = toDark ? "theme-to-dark" : "theme-to-light";
        root.classList.add("theme-transitioning", dirClass);

        const transition = document.startViewTransition(() => {
          applyTheme();
        });

        transition.ready
          .then(() => {
            const clipExpand = [
              `circle(0px at ${x}px ${y}px)`,
              `circle(${endRadius}px at ${x}px ${y}px)`,
            ];
            root.animate(
              {
                clipPath: toDark ? clipExpand : [...clipExpand].reverse(),
              },
              {
                duration: 560,
                easing: "cubic-bezier(0.22, 1, 0.36, 1)",
                pseudoElement: toDark ? "::view-transition-new(root)" : "::view-transition-old(root)",
              }
            );
          })
          .catch(() => {});

        transition.finished.finally(() => {
          root.classList.remove("theme-transitioning", "theme-to-dark", "theme-to-light");
          isThemeAnimating = false;
        });
      } else {
        applyTheme();
      }
    });
  }

  checkServerHealth();
  updateTextCounts();
  initAuth();

  // Tự động kiểm tra định kỳ trạng thái máy chủ (chống nhân đôi timer khi mạng phản hồi chồng lấn)
  let healthInterval = setInterval(async () => {
    if (document.hidden || !healthInterval) return;
    const isOnline = await checkServerHealth();
    if (isOnline && healthInterval) {
      clearInterval(healthInterval);
      healthInterval = null;
      setInterval(() => {
        if (!document.hidden) checkServerHealth();
      }, 20000);
    }
  }, 3500);

  // Unified tab switcher (Top Navbar tabs + Left Rail Kiến trúc Hệ thống)
  const railArchBtn = document.getElementById("rail-btn-architecture");
  window.activateWorkspaceTab = function (targetId, scrollTop = false) {
    if (!targetId) return;
    navTabs.forEach((t) => t.classList.remove("active"));
    tabPanes.forEach((p) => p.classList.remove("active"));
    railArchBtn?.classList.remove("active");

    const topTab = document.querySelector(`.nav-tab[data-tab="${targetId}"]`);
    if (topTab) {
      topTab.classList.add("active");
      updateNavTabIndicator(topTab);
    } else {
      updateNavTabIndicator(null);
      if (targetId === "tab-architecture") {
        if (typeof closeAcademicDrawer === "function") closeAcademicDrawer();
        railArchBtn?.classList.add("active");
      }
    }

    const targetPane = document.getElementById(targetId);
    if (targetPane) targetPane.classList.add("active");

    if (targetId === "tab-history") {
      loadHistoryAndStats();
    } else if (targetId === "tab-classroom") {
      syncClassroomAccessUI();
    }
    if (scrollTop) {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  };

  navTabs.forEach((tab) => {
    tab.addEventListener("click", () => window.activateWorkspaceTab(tab.dataset.tab));
  });

  railArchBtn?.addEventListener("click", () => {
    window.activateWorkspaceTab("tab-architecture", true);
  });

  // Click logo -> quay về Tab Thẩm định chính
  const brandHome = document.getElementById("brand-home");
  if (brandHome) {
    brandHome.style.cursor = "pointer";
    brandHome.addEventListener("click", () => {
      window.activateWorkspaceTab("tab-inspect", true);
    });
  }

  initClassroomBatchUI();
  initHotspotViewTabs();
  initHistoryFilters();
  initVerifyCertificateModal();
  initSampleDropdownAndShortcuts();
  initAcademicSidebar();
  initWorldClassMotion();
  initLandingShowcase();

  // Nút chuyển tab nhanh trong khu vực hướng dẫn đơn giản
  document.querySelectorAll("[data-open-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetTab = btn.getAttribute("data-open-tab");
      if (targetTab) {
        window.activateWorkspaceTab(targetTab, true);
      }
    });
  });

  // Đóng nhanh các hộp thoại Modal, Thanh trượt & Dropdown bằng phím Escape
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    authModal?.classList.add("hidden");
    document.getElementById("profile-modal")?.classList.add("hidden");
    verifyModal?.classList.add("hidden");
    document.getElementById("logout-confirm-modal")?.classList.add("hidden");
    document.getElementById("compare-modal")?.classList.add("hidden");
    document.getElementById("cmd-palette-modal")?.classList.add("hidden");
    document.getElementById("drive-quick-submit-modal")?.classList.add("hidden");
    closeAcademicDrawer();
    closeSampleDropdown();
  });
});

function closeSampleDropdown() {
  if (sampleDropdownMenu) sampleDropdownMenu.classList.add("hidden");
  if (btnSampleMenu) {
    btnSampleMenu.setAttribute("aria-expanded", "false");
    btnSampleMenu.closest(".sample-dropdown-wrap")?.classList.remove("open");
  }
}

function initSampleDropdownAndShortcuts() {
  if (btnSampleMenu && sampleDropdownMenu) {
    btnSampleMenu.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = sampleDropdownMenu.classList.contains("hidden");
      if (willOpen) {
        sampleDropdownMenu.classList.remove("hidden");
        btnSampleMenu.setAttribute("aria-expanded", "true");
        btnSampleMenu.closest(".sample-dropdown-wrap")?.classList.add("open");
      } else {
        closeSampleDropdown();
      }
    });

    document.addEventListener("click", (e) => {
      if (!sampleDropdownMenu.contains(e.target) && !btnSampleMenu.contains(e.target)) {
        closeSampleDropdown();
      }
    });
  }

  if (btnQuickScan) {
    btnQuickScan.addEventListener("click", () => {
      if (!isAnalyzing) runTextAnalysis();
    });
  }

  // Phím tắt Ctrl + Enter (hoặc Cmd + Enter trên macOS) để quét nhanh ngay trong ô nhập
  if (textInput) {
    textInput.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        if (!isAnalyzing) runTextAnalysis();
      }
    });
  }
}

async function checkServerHealth() {
  try {
    const res = await fetch(`${API_BASE}/health`);
    if (res.ok) {
      const data = await res.json();
      const rawDevice = String(data.device || "cpu");
      const shortDevice = rawDevice.toLowerCase().startsWith("cuda") ? "Cuda GPU" : rawDevice.toUpperCase();
      serverStatusEl.className = "status-pill " + (data.ready ? "status-online" : "status-offline");
      serverStatusEl.title = rawDevice;
      serverStatusTextEl.textContent = data.ready ? `FastAPI: Sẵn sàng (${shortDevice})` : "Đang nạp mô hình...";
      return data.ready;
    } else {
      serverStatusEl.className = "status-pill status-offline";
      serverStatusTextEl.textContent = "FastAPI: Lỗi phản hồi";
      return false;
    }
  } catch (err) {
    serverStatusEl.className = "status-pill status-offline";
    serverStatusTextEl.textContent = "FastAPI: Chưa kết nối";
    return false;
  }
}


// ==============================================================================
// 2. XỬ LÝ NHẬP LIỆU & FILE DRAG & DROP
// ==============================================================================

textInput.addEventListener("input", () => {
  if (currentUploadedFile) {
    currentUploadedFile = null;
    if (fileInput) fileInput.value = "";
    if (fileInfoBar) fileInfoBar.classList.add("hidden");
  }
  updateTextCounts();
});

function updateTextCounts() {
  const text = textInput.value.trim();
  const words = text ? text.split(/\s+/).length : 0;
  const chars = text.length;
  const sents = text ? (text.match(/[^.!?]+[.!?]+/g) || [text]).length : 0;

  statWords.innerHTML = `<b>${words}</b> từ`;
  statChars.innerHTML = `<b>${chars}</b> ký tự`;
  statSentences.innerHTML = `<b>${sents}</b> câu`;

  if (btnQuickScan) {
    const isReady = Boolean(currentUploadedFile || text.length >= 10);
    btnQuickScan.classList.toggle("is-ready", isReady);
  }
}

thresholdRange.addEventListener("input", () => {
  const val = parseInt(thresholdRange.value, 10);
  thresholdVal.textContent = `${val}%`;
  const matched = findPresetByPct(val);
  currentStrictnessPreset = matched;
  if (scanPresetSelect) {
    const customOpt = scanPresetSelect.querySelector('option[value="custom"]');
    if (matched) {
      scanPresetSelect.value = matched;
      if (customOpt) customOpt.hidden = true;
    } else {
      if (customOpt) {
        customOpt.textContent = `Tùy chỉnh ngưỡng (${val}%)`;
        customOpt.hidden = false;
      }
      scanPresetSelect.value = "custom";
    }
  }
  updateScanPresetHint(matched, val);
});

scanPresetSelect?.addEventListener("change", () => {
  const key = scanPresetSelect.value;
  if (!key || key === "custom") return;
  applyPresetOnMainWorkspace(key, { applyRecommendedFilters: true });
});

syncPresetsFromBackend();

// File upload button
if (btnUpload) {
  btnUpload.addEventListener("click", () => {
    fileInput.click();
  });
}

// Drag and drop events on input card
dropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  dropZone.classList.add("dragover");
});

dropZone.addEventListener("dragleave", () => {
  dropZone.classList.remove("dragover");
});

dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("dragover");
  if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
    handleFileSelected(e.dataTransfer.files[0]);
  }
});

fileInput.addEventListener("click", () => {
  fileInput.value = null;
});

fileInput.addEventListener("change", () => {
  if (fileInput.files && fileInput.files.length > 0) {
    handleFileSelected(fileInput.files[0]);
  }
});

function handleFileSelected(file) {
  const ext = (file.name.split(".").pop() || "").toLowerCase();
  const allowed = ["txt", "docx", "doc", "pdf", "png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"];
  if (!allowed.includes(ext)) {
    showToast("Chỉ hỗ trợ: .PDF (cả scan), .DOCX, .DOC, .TXT hoặc ảnh .PNG, .JPG, .WEBP, .BMP", "warning");
    return;
  }
  currentUploadedFile = file;
  fileNameEl.textContent = file.name;
  fileSizeEl.textContent = `(${(file.size / 1024).toFixed(1)} KB)`;
  fileInfoBar.classList.remove("hidden");
  if (btnQuickScan) btnQuickScan.classList.add("is-ready");

  // Nếu là file .txt thì nạp xem trước ngay vào textarea
  if (ext === "txt") {
    const reader = new FileReader();
    reader.onload = (e) => {
      textInput.value = e.target.result;
      updateTextCounts();
    };
    reader.readAsText(file);
  } else if (["png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"].includes(ext)) {
    textInput.placeholder = `[Đã chọn ảnh chụp: ${file.name} (${(file.size / 1024).toFixed(1)} KB)]\nNhấn "Kiểm tra nội dung AI" để OCR ngoại tuyến (Anh-Việt) bóc tách chữ và phân tích.`;
  } else {
    // Với tài liệu .docx, .doc, .pdf (kể cả PDF scan)
    textInput.placeholder = `[Đã chọn tệp: ${file.name} (${(file.size / 1024).toFixed(1)} KB)]\nNhấn "Kiểm tra nội dung AI" để máy chủ tự động bóc tách (tự chạy OCR nếu là PDF scan) và phân tích.`;
  }
}

function clearSelectedUploadFile() {
  currentUploadedFile = null;
  if (fileInput) fileInput.value = "";
  if (fileInfoBar) fileInfoBar.classList.add("hidden");
  if (textInput) textInput.placeholder = "Nhập văn bản vào đây hoặc tải lên tệp để kiểm tra Nội dung AI.";
  if (btnQuickScan) {
    const hasEnoughText = (textInput?.value.trim().length || 0) >= 10;
    btnQuickScan.classList.toggle("is-ready", hasEnoughText);
  }
}

btnRemoveFile.addEventListener("click", (e) => {
  e.stopPropagation();
  clearSelectedUploadFile();
  textInput.value = "";
  updateTextCounts();
});

// Action buttons
btnPaste.addEventListener("click", async () => {
  try {
    const text = await navigator.clipboard.readText();
    clearSelectedUploadFile();
    textInput.value = text;
    updateTextCounts();
    showToast("Đã dán văn bản từ Clipboard.", "info", 2000);
  } catch (err) {
    showToast("Không thể đọc Clipboard. Vui lòng nhấn Ctrl + V để dán trực tiếp.", "warning");
  }
});

btnClear.addEventListener("click", () => {
  textInput.value = "";
  updateTextCounts();
  currentScanId = null;
  currentAuditCode = null;
  lastRenderedResult = null;
  clearSelectedUploadFile();
  if (typeof setInspectDriveReturnBanner === "function") setInspectDriveReturnBanner(null);
  resultContent.classList.add("hidden");
  resultActions.classList.add("hidden");
  if (btnCopyAuditCode) btnCopyAuditCode.classList.add("hidden");
});

function applySampleText(sampleContent, sampleLabel, presetKey = null) {
  clearSelectedUploadFile();
  closeSampleDropdown();
  if (presetKey) {
    applyPresetOnMainWorkspace(presetKey, { applyRecommendedFilters: true });
  }
  textInput.value = sampleContent;
  updateTextCounts();
  const presetSuffix = presetKey ? ` · ${getPresetShortLabel(presetKey)} (${getPresetPct(presetKey)}%)` : "";
  showToast(`Đã nạp ${sampleLabel}${presetSuffix} — nhấn Ctrl + Enter để kiểm tra!`, "info", 2800);
}

btnSampleAi.addEventListener("click", () => {
  applySampleText(
    "Artificial intelligence models have demonstrated exceptional capabilities across various natural language processing domains. "
    + "These sophisticated architectures leverage deep contextual self-attention layers to produce coherent, syntactically fluent discourse. "
    + "However, the widespread dissemination of synthetic content introduces non-trivial risks regarding academic dishonesty and journalistic trust. "
    + "Therefore, developing resilient multi-model ensemble detection frameworks is of paramount importance to safeguard digital information fidelity.",
    "Bài luận học thuật (AI · EN)",
    "academic_essay"
  );
});

btnSampleHuman.addEventListener("click", () => {
  applySampleText(
    "Animal cognition encompasses the mental capacities of non-human animals including insect cognition. "
    + "The study of animal conditioning and learning used in this field was developed from comparative psychology. "
    + "It has also been strongly influenced by research in ethology, behavioral ecology, and evolutionary psychology; the alternative name cognitive ethology is sometimes used. "
    + "Many behaviors associated with the term animal intelligence are also subsumed within animal cognition.",
    "Học thuật tự nhiên (Người · EN)",
    "balanced"
  );
});

if (btnSampleAiVi) {
  btnSampleAiVi.addEventListener("click", () => {
    applySampleText(
      "Trong bối cảnh chuyển đổi số mạnh mẽ của giáo dục đại học hiện nay, trí tuệ nhân tạo tạo sinh đang đóng vai trò then chốt trong việc tái định hình phương thức nghiên cứu, tổng hợp tri thức và biên soạn tài liệu khoa học. "
      + "Thứ nhất, các mô hình ngôn ngữ lớn hiện đại sở hữu khả năng tổng hợp thông tin đa lĩnh vực và xây dựng cấu trúc lập luận mạch lạc với tốc độ vượt trội so với phương pháp thủ công truyền thống. "
      + "Thứ hai, sự phổ biến nhanh chóng của nội dung do máy sinh đặt ra những thách thức không nhỏ đối với chuẩn mực liêm chính học thuật và độ tin cậy của quá trình phản biện độc lập. "
      + "Chính vì vậy, việc nghiên cứu và triển khai kiến trúc kết hợp đa mô hình ngôn ngữ tiền huấn luyện cùng đặc trưng thống kê phân phối xác suất là một hướng tiếp cận vô cùng cấp thiết.\n\n"
      + "Tài liệu tham khảo:\n"
      + "[1] Vaswani, A. et al. (2017). Attention Is All You Need. NeurIPS.\n"
      + "[2] Nguyen, D. Q., & Nguyen, A. T. (2020). PhoBERT: Pre-trained language models for Vietnamese. EMNLP.",
      "Nghiên cứu khoa học (AI · VI)",
      "strict"
    );
  });
}

if (btnSampleLitVi) {
  btnSampleLitVi.addEventListener("click", () => {
    applySampleText(
      "Đúng 6 giờ. Một hồi còi... Mười toa tàu lù lù đến sân ga, nhả ra độ mười hành khách. "
      + "Có người gọi vợ, gọi con, mặc cả xe om sòm, có người bị phu xe túm bâu lấy mà chỉ biết kêu rối rít: \"Không, không !...\" "
      + "Bỗng có một giọng dõng dạc, to hơn hết, nổi lên trong đám khách ồn ào: "
      + "- Chúng mày, thằng nào biết, mau kéo tao đến phố Tiền An nhà cụ... - Đây rồi ! - Phải, đích người này rồi. "
      + "Áo gấm trong, áo sa tanh ngoài, giày ban 3, tay có cầm máy ảnh. "
      + "Răng vàng hé lộ mỗi khi cười lệch miệng, kính đồi mồi nằm trên sống mũi dọc dừa nghiêm trang. "
      + "Mặt láu lỉnh ra phết ăn người. Ba chúng tôi bắt tay nhau. Anh Vân pha trò mà giới thiệu: "
      + "- Đây là chú nó... còn ngài này... \"ân nhân\" của tôi !",
      "Bài văn / Văn học kinh điển — Vũ Trọng Phụng (Người · VI)",
      "literature"
    );
  });
}

if (btnSampleHumanVi) {
  btnSampleHumanVi.addEventListener("click", () => {
    applySampleText(
      "Tôi cũng nhiều lúc rơi vào tình trạng cuồng chân. "
      + "Đi du lịch không được, về quê không xong, gặp gỡ, thăm nom ai đó cũng phải hỏi kỹ càng bởi chỗ nào cũng bị cảnh báo. "
      + "Bố mẹ, anh chị, hàng xóm của tôi đều là F2, F3, con phố tôi ở cũng có người F0 rồi. "
      + "Đành bó chân ở nhà viết bài, đọc sách, nghiên cứu tài liệu, soạn bài giảng, dạy con học và tập thể dục qua ngày.",
      "Tự sự / Báo chí (Người · VI)",
      "journalism"
    );
  });
}

if (btnSampleBypass) {
  btnSampleBypass.addEventListener("click", () => {
    // Mẫu AI bị cài ký tự tàng hình Zero-Width (\u200b) + chữ Cyrillic giả Latin (\u0430, \u0435, \u043e) + mục Tài liệu tham khảo
    applySampleText(
      "Trí\u200b tuệ\u200b nhân\u200b t\u0430o (AI) đóng v\u0430i trò then chốt tr\u043eng bối c\u0430nh chuyển đổi số hiện n\u0430y. "
      + "Không thể phủ nhận rằng các mô hình ngôn ngữ lớn m\u0430ng lại nhiều lợi ích vượt trội ch\u043e giáo dục đại học. "
      + "Bên cạnh đó, việc ứng dụng công\u200b nghệ\u200b này cũng đặt r\u0430 nhiều thách thức đối với tính trung thực học thuật. "
      + "Tóm lại, xây dựng hệ thống kiểm định minh bạch là một hướng đi vô cùng cấp thiết.\n\n"
      + "Tài liệu tham khảo:\n"
      + "[1] Vaswani et al. (2017). Attention Is All You Need. NeurIPS.\n"
      + "[2] Nguyen & Nguyen (2020). PhoBERT: Pre-trained language models for Vietnamese.",
      "Mẫu Lách Luật Anti-Bypass",
      "strict"
    );
  });
}


// ==============================================================================
// 3. THỰC HIỆN THẨM ĐỊNH (SUBMIT ANALYSIS)
// ==============================================================================

async function runTextAnalysis() {
  if (isAnalyzing) return;
  if (typeof setInspectDriveReturnBanner === "function") setInspectDriveReturnBanner(null);
  const threshold = parseFloat(thresholdRange.value) / 100;
  const filterQuotes = chkFilterQuotes ? chkFilterQuotes.checked : false;
  const filterReferences = chkFilterReferences ? chkFilterReferences.checked : false;
  const selectedClassCode = (document.getElementById("scan-class-select")?.value || "").trim();
  const selectedLangRaw = (document.getElementById("scan-lang-select")?.value || "auto").trim();
  const forceLang = (selectedLangRaw === "vi" || selectedLangRaw === "en") ? selectedLangRaw : null;

  // Trường hợp 1: Có file đính kèm
  if (currentUploadedFile) {
    setLoading(true);
    const formData = new FormData();
    formData.append("file", currentUploadedFile);
    formData.append("threshold", threshold);
    if (currentStrictnessPreset) {
      formData.append("strictness_preset", currentStrictnessPreset);
    }
    formData.append("filter_quotes", filterQuotes);
    formData.append("filter_references", filterReferences);
    if (forceLang) {
      formData.append("language", forceLang);
    }
    if (selectedClassCode) {
      formData.append("class_code", selectedClassCode);
    }

    try {
      const res = await fetch(`${API_BASE}/api/v1/detect/upload`, {
        method: "POST",
        headers: getAuthHeaders(),
        body: formData,
      });

      if (!res.ok) {
        let errDetail = "Lỗi xử lý file từ server.";
        try {
          const err = await res.json();
          errDetail = extractApiError(err, errDetail);
        } catch (e) {
          errDetail = `HTTP ${res.status}: ${res.statusText}`;
        }
        throw new Error(errDetail);
      }

      const data = await res.json();
      currentScanId = data.scan_id;
      // Xóa tệp đang chọn sau khi đã phân tích xong để sửa text trực tiếp không nộp lại tệp cũ
      clearSelectedUploadFile();

      // Đưa toàn bộ nội dung đã bóc tách vào ô văn bản để người dùng theo dõi
      if (data.extracted_text) {
        textInput.value = data.extracted_text;
        updateTextCounts();
      }

      renderResults(data);
      showToast("Hoàn tất phân tích — Lưu ý: Kết quả chỉ mang tính tham khảo, không dùng để đánh giá toàn bộ bài của sinh viên.", "info", 5200);
    } catch (err) {
      console.error("Lỗi upload:", err);
      if (err.message.includes("Failed to fetch") || err.message.includes("NetworkError")) {
        showToast("Không thể kết nối máy chủ FastAPI (http://localhost:8000). Vui lòng chạy 'start_server.bat'!", "error", 5000);
      } else {
        showToast("Lỗi thẩm định tệp: " + err.message, "error", 4800);
      }
    } finally {
      setLoading(false);
    }
    return;
  }

  // Trường hợp 2: Nhập văn bản trực tiếp
  const rawText = textInput.value.trim();
  if (rawText.length < 10) {
    showToast("Vui lòng nhập hoặc dán ít nhất 10 ký tự (Anh hoặc Việt) để hệ thống phân tích.", "warning");
    return;
  }

  setLoading(true);
  try {
    const res = await fetch(`${API_BASE}/api/v1/detect/web`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...getAuthHeaders() },
      body: JSON.stringify({
        text: rawText,
        threshold: threshold,
        title: rawText.slice(0, 35) + "...",
        language: forceLang,
        strictness_preset: currentStrictnessPreset,
        filter_quotes: filterQuotes,
        filter_references: filterReferences,
        class_code: selectedClassCode || null,
      }),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(extractApiError(err, "Lỗi suy luận từ máy chủ."));
    }

    const data = await res.json();
    currentScanId = data.scan_id;
    renderResults(data);
    showToast("Hoàn tất phân tích — Lưu ý: Kết quả chỉ mang tính tham khảo, không dùng để đánh giá toàn bộ bài của sinh viên.", "info", 5200);
  } catch (err) {
    showToast("Lỗi thẩm định văn bản: " + err.message, "error", 4800);
  } finally {
    setLoading(false);
  }
}

function setLoading(isLoading) {
  isAnalyzing = Boolean(isLoading);

  progressStepTimers.forEach((t) => clearTimeout(t));
  progressStepTimers = [];

  const scanIcon = btnQuickScan?.querySelector(".quick-scan-icon");
  const scanLbl = btnQuickScan?.querySelector(".quick-scan-label");

  if (isLoading) {
    if (btnQuickScan) btnQuickScan.disabled = true;
    if (scanLbl) scanLbl.textContent = "Scanning...";
    if (scanIcon) scanIcon.classList.add("hidden");
    if (spinner) spinner.classList.remove("hidden");
    dropZone?.classList.add("is-scanning");
    scanLaserOverlay?.classList.remove("hidden");

    if (analysisProgressBar) {
      analysisProgressBar.classList.remove("hidden");
      [progStep1, progStep2, progStep3].forEach((el) => el?.classList.remove("active", "done"));
      progStep1?.classList.add("active");

      progressStepTimers.push(setTimeout(() => {
        progStep1?.classList.remove("active");
        progStep1?.classList.add("done");
        progStep2?.classList.add("active");
      }, 260));

      progressStepTimers.push(setTimeout(() => {
        progStep2?.classList.remove("active");
        progStep2?.classList.add("done");
        progStep3?.classList.add("active");
      }, 1050));
    }
  } else {
    if (btnQuickScan) btnQuickScan.disabled = false;
    if (scanLbl) scanLbl.textContent = "Scan";
    if (scanIcon) scanIcon.classList.remove("hidden");
    if (spinner) spinner.classList.add("hidden");
    dropZone?.classList.remove("is-scanning");
    scanLaserOverlay?.classList.add("hidden");
    if (analysisProgressBar) {
      analysisProgressBar.classList.add("hidden");
      [progStep1, progStep2, progStep3].forEach((el) => el?.classList.remove("active", "done"));
    }
  }
}


// ==============================================================================
// 4. HIỂN THỊ KẾT QUẢ THẨM ĐỊNH
// ==============================================================================

function renderResults(data) {
  lastRenderedResult = data;
  if (resultPlaceholder) resultPlaceholder.classList.add("hidden");
  resultContent.classList.remove("hidden");
  resultContent.classList.remove("result-reveal-active");
  void resultContent.offsetWidth;
  resultContent.classList.add("result-reveal-active");

  const isGuestResult = !currentUser || Boolean(data && data.guest_mode) || !currentScanId;
  if (resultActions) {
    resultActions.classList.toggle("hidden", isGuestResult);
  }
  const guestProCta = document.getElementById("guest-pro-cta-card");
  if (guestProCta) {
    guestProCta.classList.toggle("hidden", Boolean(currentUser));
  }

  const overall = data.overall || data;
  const aiProb = Math.max(0, Math.min(1, Number(overall.ai_probability) || 0));
  const isAI = overall.label ? overall.label === "AI-generated" : aiProb >= 0.5;
  const aiPctNum = aiProb * 100;
  const humanPctNum = (overall.human_probability !== undefined ? Number(overall.human_probability) : (1 - aiProb)) * 100;
  const aiPct = aiPctNum.toFixed(1);
  const humanPct = humanPctNum.toFixed(1);

  // 1. Language Badge & Verdict Banner (CSS class hỗ trợ tương phản chuẩn cả Sáng & Tối)
  const isVi = overall.language === "vi";
  if (verdictLangBadge) {
    verdictLangBadge.style.background = "";
    verdictLangBadge.style.color = "";
    verdictLangBadge.style.borderColor = "";
    verdictLangBadge.classList.toggle("lang-badge-vi", isVi);
    verdictLangBadge.classList.toggle("lang-badge-en", !isVi);
    verdictLangBadge.textContent = isVi
      ? "Tiếng Việt (Hybrid v4: PhoBERT + XLM-R + GPT-2)"
      : "Tiếng Anh (Hybrid v4: 3 PLMs + GPT-2)";
  }
  const verdictPresetBadge = document.getElementById("verdict-preset-badge");
  const resolvedPresetLabel = (overall && overall.preset_used) || data.preset_used || "";
  if (verdictPresetBadge) {
    if (resolvedPresetLabel) {
      verdictPresetBadge.textContent = `Thể loại: ${resolvedPresetLabel}`;
      verdictPresetBadge.classList.remove("hidden");
    } else {
      verdictPresetBadge.classList.add("hidden");
    }
  }

  verdictBanner.className = "verdict-header " + (isAI ? "verdict-ai" : "verdict-human");
  verdictIcon.innerHTML = isAI ? UI_SVG.aiVerdict : UI_SVG.humanVerdict;
  verdictTitle.textContent = isAI ? "VĂN BẢN DO AI SINH (AI-GENERATED)" : "VĂN BẢN DO CON NGƯỜI VIẾT (HUMAN-WRITTEN)";
  verdictSubtitle.textContent = isAI
    ? (isVi ? "Phát hiện dấu hiệu văn phong và phân bố token đặc trưng của ChatGPT / LLMs tiếng Việt" : "Phát hiện dấu hiệu cú pháp và thống kê đặc trưng của Mô hình Ngôn ngữ Lớn (LLM)")
    : (isVi ? "Văn phong tự nhiên, mức độ biến thiên từ vựng phong phú, không phát hiện dấu hiệu máy sinh" : "Văn phong tự nhiên, mức độ biến thiên từ vựng cao, không phát hiện dấu vết máy sinh");
  animateNumericValue(verdictPercent, aiPctNum, (v) => `${v.toFixed(1)}%`, 720);

  // Animated Circular SVG Ring Gauge (r=36 -> circumference = 226.195)
  if (verdictRingProgress) {
    const CIRC = 2 * Math.PI * 36;
    const ringColor = aiProb >= 0.70 ? "#EF4444" : aiProb >= 0.40 ? "#F59E0B" : "#10B981";
    verdictRingProgress.style.stroke = ringColor;
    verdictRingProgress.style.strokeDasharray = `${CIRC}`;
    verdictRingProgress.style.strokeDashoffset = `${CIRC}`;
    requestAnimationFrame(() => {
      verdictRingProgress.style.strokeDashoffset = `${CIRC * (1 - aiProb)}`;
    });
  }

  // 2. Metrics Box
  animateNumericValue(metricHumanProb, humanPctNum, (v) => `${v.toFixed(1)}%`, 660);
  metricConfidence.textContent = overall.confidence || "Rất cao";
  const rawLatencyMs = data.total_processing_time_ms ?? overall.inference_time_ms ?? 120;
  metricLatency.textContent = data.cache_hit ? `${rawLatencyMs} ms · Cache` : `${rawLatencyMs} ms`;
  if (overall.text_stats) {
    metricCoverage.textContent = overall.text_stats.context_coverage || (isVi ? "256 Tokens (Full)" : "1024 Tokens");
  }

  // 2b. Anti-Bypass Alert, Academic Filter Notice, 4-Tier Authorship & XAI Evidence
  renderForensicsAndXai(data);

  // 2c. Cryptographic Anti-Forgery Audit Code Pill
  currentAuditCode = data.audit_code || null;
  if (btnCopyAuditCode && resultAuditCodeEl) {
    if (currentAuditCode) {
      resultAuditCodeEl.textContent = currentAuditCode;
      btnCopyAuditCode.classList.remove("hidden");
    } else {
      btnCopyAuditCode.classList.add("hidden");
    }
  }

  // 3. Model Breakdown
  if (modelsBoxTitle) {
    modelsBoxTitle.textContent = isVi
      ? "Đóng góp từ Cụm Mô hình Tiếng Việt Hybrid v4 (PhoBERT v4.4 + XLM-R + Anchor + GPT-2 VI):"
      : "Đóng góp từ Cụm Mô hình Tiếng Anh Hybrid v4 (3 PLMs + GPT-2 Stacking):";
  }

  const animateBarFill = (barEl, widthStr) => {
    if (!barEl) return;
    if (isReducedMotionPreferred()) {
      barEl.style.width = widthStr;
      return;
    }
    barEl.style.width = "0%";
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        barEl.style.width = widthStr;
      });
    });
  };

  if (isVi) {
    const m = overall.model_breakdown && overall.model_breakdown.individual_models;
    const chunkInfo = overall.model_breakdown && overall.model_breakdown.chunk_analysis;
    if (m && m.phobert && m.xlmr) {
      const pPho = ((Number(m.phobert.probability) || 0) * 100).toFixed(1);
      const pXlmr = ((Number(m.xlmr.probability) || 0) * 100).toFixed(1);
      const wPho = m.phobert.weight_pct || "85.5%";
      const wXlmr = m.xlmr.weight_pct || "14.5%";
      const chunkSuffix = chunkInfo && chunkInfo.chunk_count > 1 ? ` · ${chunkInfo.chunk_count} đoạn` : "";

      if (nameModel1) nameModel1.textContent = "PhoBERT v4.4";
      if (weightModel1) weightModel1.textContent = `Trụ cột (${wPho}${chunkSuffix})`;
      probLongformer.textContent = `${pPho}%`;
      animateBarFill(barLongformer, `${pPho}%`);

      if (nameModel2) nameModel2.textContent = "XLM-RoBERTa 512";
      if (weightModel2) weightModel2.textContent = `Đa ngữ (${wXlmr})`;
      probBert.textContent = `${pXlmr}%`;
      animateBarFill(barBert, `${pXlmr}%`);

      if (m.phobert_v3 && typeof m.phobert_v3.probability === "number") {
        const pAnchor = (m.phobert_v3.probability * 100).toFixed(1);
        if (nameModel3) nameModel3.textContent = "PhoBERT Anchor";
        if (weightModel3) weightModel3.textContent = "Neo FPR + GPT-2 VI";
        probRoberta.textContent = `${pAnchor}%`;
        animateBarFill(barRoberta, `${pAnchor}%`);
      } else {
        if (nameModel3) nameModel3.textContent = "GPT-2 VI + XAI";
        if (weightModel3) weightModel3.textContent = "Hybrid Blend v4";
        probRoberta.textContent = `${aiPct}%`;
        animateBarFill(barRoberta, `${aiPct}%`);
      }
    } else if (chunkInfo && chunkInfo.chunk_count > 1) {
      const meanPct = (chunkInfo.mean_probability * 100).toFixed(1);
      const peakPct = (chunkInfo.peak_probability * 100).toFixed(1);

      if (nameModel1) nameModel1.textContent = "PhoBERT v2 (Hợp nhất)";
      if (weightModel1) weightModel1.textContent = `Sliding-Window (${chunkInfo.chunk_count} đoạn)`;
      probLongformer.textContent = `${aiPct}%`;
      animateBarFill(barLongformer, `${aiPct}%`);

      if (nameModel2) nameModel2.textContent = "Trung bình các đoạn";
      if (weightModel2) weightModel2.textContent = "Trọng số độ dài (65%)";
      probBert.textContent = `${meanPct}%`;
      animateBarFill(barBert, `${meanPct}%`);

      if (nameModel3) nameModel3.textContent = "Đỉnh cục bộ (Hotspot)";
      if (weightModel3) weightModel3.textContent = "Bắt trộn AI (35%)";
      probRoberta.textContent = `${peakPct}%`;
      animateBarFill(barRoberta, `${peakPct}%`);
    } else {
      if (nameModel1) nameModel1.textContent = "PhoBERT v2";
      if (weightModel1) weightModel1.textContent = "Chuyên biệt VI";
      probLongformer.textContent = `${aiPct}%`;
      animateBarFill(barLongformer, `${aiPct}%`);

      if (nameModel2) nameModel2.textContent = "PyVi Segmenter";
      if (weightModel2) weightModel2.textContent = "Tách từ ghép";
      probBert.textContent = "Hoàn tất";
      animateBarFill(barBert, "100%");

      if (nameModel3) nameModel3.textContent = "Language Router";
      if (weightModel3) weightModel3.textContent = "Định tuyến tự động";
      probRoberta.textContent = "Tiếng Việt";
      animateBarFill(barRoberta, "100%");
    }
  } else if (overall.model_breakdown && overall.model_breakdown.individual_models) {
    const m = overall.model_breakdown.individual_models;
    const wLong = (m.longformer && m.longformer.weight_pct) || "36.3%";
    const wBert = (m.bert && m.bert.weight_pct) || "53.7%";
    const wRob = (m.roberta && m.roberta.weight_pct) || "10.0%";

    if (nameModel1) nameModel1.textContent = "Longformer";
    if (weightModel1) weightModel1.textContent = `1024 Tokens (${wLong})`;
    if (nameModel2) nameModel2.textContent = "BERT";
    if (weightModel2) weightModel2.textContent = `Trụ cột (${wBert})`;
    if (nameModel3) nameModel3.textContent = "RoBERTa";
    if (weightModel3) weightModel3.textContent = `Trọng số ${wRob}`;

    const pLong = (m.longformer.probability * 100).toFixed(1);
    const pBert = (m.bert.probability * 100).toFixed(1);
    const pRob = (m.roberta.probability * 100).toFixed(1);

    probLongformer.textContent = `${pLong}%`;
    animateBarFill(barLongformer, `${pLong}%`);

    probBert.textContent = `${pBert}%`;
    animateBarFill(barBert, `${pBert}%`);

    probRoberta.textContent = `${pRob}%`;
    animateBarFill(barRoberta, `${pRob}%`);
  }

  // 4. Turnitin-Style Annotated Essay & Sentence List Hotspots
  renderAnnotatedDocument(data.sentences || []);
  renderSentences(data.sentences || []);

  // Smooth scroll into view
  resultContent.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function renderForensicsAndXai(data) {
  // 1. Anti-Bypass Warning Banner
  const bypass = data.bypass_report;
  if (bypassWarningBanner) {
    if (bypass && bypass.has_bypass_warning) {
      bypassWarningBanner.classList.remove("hidden");
      if (bypassRiskBadge) bypassRiskBadge.textContent = `RỦI RO ${bypass.risk_level || "HIGH"}`;
      if (bypassBannerSummary) bypassBannerSummary.textContent = bypass.summary || "";
      if (bypassSamplesRow) {
        bypassSamplesRow.innerHTML = "";
        (bypass.flagged_samples || []).forEach((s) => {
          const chip = document.createElement("span");
          chip.className = "bypass-sample-chip";
          chip.textContent = s;
          bypassSamplesRow.appendChild(chip);
        });
      }
    } else {
      bypassWarningBanner.classList.add("hidden");
    }
  }

  // 2. Academic Filter Notice
  const flt = data.filter_report;
  if (filterInfoBanner) {
    if (flt && flt.filter_applied && flt.filter_summary) {
      filterInfoBanner.classList.remove("hidden");
      if (filterInfoText) filterInfoText.textContent = flt.filter_summary;
    } else {
      filterInfoBanner.classList.add("hidden");
    }
  }

  // 2b. OCR Extraction Notice
  const ocr = data.ocr_report || (data.details ? data.details.ocr_report : null);
  if (ocrInfoBanner) {
    if (ocr && ocr.ocr_used) {
      ocrInfoBanner.classList.remove("hidden");
      if (ocrInfoText) {
        ocrInfoText.textContent = ocr.ocr_note || "Đã bóc tách văn bản bằng OCR ngoại tuyến (PyMuPDF + EasyOCR Anh-Việt).";
      }
    } else {
      ocrInfoBanner.classList.add("hidden");
    }
  }

  // 2c. Short Text Warning (< 35 words) & Bilingual Code-Switching Transparency Note
  const shortTextBanner = document.getElementById("short-text-warning-banner");
  const shortTextEl = document.getElementById("short-text-warning-text");
  const hasShortWarn = Boolean(data.short_text_warning || (data.xai_metrics && data.xai_metrics.short_text_warning));
  const shortMsg = data.short_text_message || (data.xai_metrics && data.xai_metrics.short_text_message) || "";
  if (shortTextBanner) {
    if (hasShortWarn && shortMsg) {
      shortTextBanner.classList.remove("hidden");
      if (shortTextEl) shortTextEl.textContent = shortMsg;
    } else {
      shortTextBanner.classList.add("hidden");
    }
  }

  const codeSwitchBanner = document.getElementById("code-switch-info-banner");
  const codeSwitchEl = document.getElementById("code-switch-info-text");
  const csNote = data.code_switching_note || (data.xai_metrics && data.xai_metrics.code_switching_note) || "";
  if (codeSwitchBanner) {
    if (csNote) {
      codeSwitchBanner.classList.remove("hidden");
      if (codeSwitchEl) codeSwitchEl.textContent = csNote;
    } else {
      codeSwitchBanner.classList.add("hidden");
    }
  }

  // 3. 4-Tier Authorship Box (hỗ trợ cả object chi tiết lẫn mã chuỗi từ SQL Server)
  const TIER_META_MAP = {
    AI_PURE: { label_vi: "AI sinh toàn phần", badge_class: "tier-ai-pure" },
    HYBRID_MIXED: { label_vi: "Văn bản lai (Người + AI)", badge_class: "tier-hybrid" },
    AI_ASSISTED: { label_vi: "Nghi vấn AI biên tập / Paraphrase", badge_class: "tier-assisted" },
    HUMAN_PURE: { label_vi: "Tự viết hoàn toàn", badge_class: "tier-human" },
  };
  let tier = data.authorship_tier;
  if (typeof tier === "string" && TIER_META_MAP[tier]) {
    tier = { code: tier, ...TIER_META_MAP[tier], reason: "" };
  }
  if (authorshipTierBox) {
    if (tier && typeof tier === "object" && tier.label_vi) {
      authorshipTierBox.classList.remove("hidden");
      if (authorshipTierBadge) {
        const cleanTierLabel = String(tier.label_vi || "").replace(/^[^\p{L}\p{N}]+/u, "").trim();
        authorshipTierBadge.textContent = cleanTierLabel || tier.label_vi;
        authorshipTierBadge.className = `authorship-tier-badge ${tier.badge_class || "tier-assisted"}`;
      }
      if (authorshipTierReason) authorshipTierReason.textContent = tier.reason || "";
    } else {
      authorshipTierBox.classList.add("hidden");
    }
  }

  // 4. Explainable AI (XAI) Evidence Panel
  const xai = data.xai_metrics;
  if (xaiEvidenceBox) {
    if (xai && typeof xai === "object" && xai.burstiness_score !== undefined) {
      xaiEvidenceBox.classList.remove("hidden");
      const setBar = (el, val) => {
        if (!el) return;
        const pct = Math.max(4, Math.min(100, Number(val) || 0));
        el.className = "xai-bar-fill " + (pct < 38 ? "bar-low" : pct < 62 ? "bar-mid" : "bar-high");
        if (isReducedMotionPreferred()) {
          el.style.width = `${pct}%`;
          return;
        }
        el.style.width = "0%";
        requestAnimationFrame(() => {
          requestAnimationFrame(() => {
            el.style.width = `${pct}%`;
          });
        });
      };

      if (xaiBurstinessVal) xaiBurstinessVal.textContent = `${xai.burstiness_score}/100`;
      setBar(xaiBurstinessBar, xai.burstiness_score);
      if (xaiBurstinessLabel) xaiBurstinessLabel.textContent = xai.burstiness_label || "";

      if (xaiPerplexityVal) xaiPerplexityVal.textContent = `${xai.perplexity_score}/100`;
      setBar(xaiPerplexityBar, xai.perplexity_score);
      if (xaiPerplexityLabel) xaiPerplexityLabel.textContent = xai.perplexity_label || "";

      if (xaiMattrVal) xaiMattrVal.textContent = `${xai.lexical_diversity}%`;
      setBar(xaiMattrBar, xai.lexical_diversity);
      if (xaiMattrLabel) {
        const st = xai.sentence_stats || {};
        xaiMattrLabel.textContent = `TB ${st.avg_length || 0} từ/câu (±${st.std_length || 0} từ)`;
      }

      if (xaiClichesWrap && xaiClichesRow) {
        const cliches = xai.ai_cliches || [];
        if (cliches.length > 0) {
          xaiClichesWrap.classList.remove("hidden");
          xaiClichesRow.innerHTML = "";
          cliches.forEach((c) => {
            const chip = document.createElement("span");
            chip.className = "xai-cliche-chip";
            chip.textContent = `"${c.phrase}" ×${c.count}`;
            xaiClichesRow.appendChild(chip);
          });
        } else {
          xaiClichesWrap.classList.add("hidden");
        }
      }

      if (xaiBulletsList) {
        xaiBulletsList.innerHTML = "";
        (xai.explanation_bullets || []).forEach((b) => {
          const li = document.createElement("li");
          li.textContent = b;
          xaiBulletsList.appendChild(li);
        });
      }
    } else {
      xaiEvidenceBox.classList.add("hidden");
    }
  }

  // 5. Thanh Đánh giá thích ứng theo Vai trò & Chỉ số Đọc hiểu / Bản đồ Chương-Mục (Đợt 1 & 2)
  if (typeof renderRoleEvaluationPanels === "function") {
    renderRoleEvaluationPanels(data);
  }
  if (typeof renderReadabilityAndSections === "function") {
    renderReadabilityAndSections(data);
  }
}

function initHotspotViewTabs() {
  if (btnViewAnnotated && btnViewList) {
    btnViewAnnotated.addEventListener("click", () => {
      btnViewAnnotated.classList.add("active");
      btnViewList.classList.remove("active");
      annotatedDocContainer?.classList.remove("hidden");
      sentencesContainer?.classList.add("hidden");
    });

    btnViewList.addEventListener("click", () => {
      btnViewList.classList.add("active");
      btnViewAnnotated.classList.remove("active");
      annotatedDocContainer?.classList.add("hidden");
      sentencesContainer?.classList.remove("hidden");
    });
  }

  if (btnCopyAuditCode) {
    btnCopyAuditCode.addEventListener("click", () => {
      if (!currentAuditCode) return;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(currentAuditCode).catch(() => {});
      }
      showToast(`Đã sao chép mã chứng thực ${currentAuditCode}`, "success", 2600);
      window.openVerifyWithCode(currentAuditCode);
    });
  }

  if (btnCopySummary) {
    btnCopySummary.addEventListener("click", async () => {
      if (!lastRenderedResult) {
        showToast("Chưa có kết quả thẩm định để sao chép.", "warning");
        return;
      }
      const d = lastRenderedResult;
      const ov = d.overall || d;
      const aiPct = ((Number(ov.ai_probability) || 0) * 100).toFixed(1);
      const isAi = ov.label ? ov.label === "AI-generated" : Number(ov.ai_probability) >= 0.5;
      const langTxt = ov.language === "vi" ? "Tiếng Việt (PhoBERT v2)" : "Tiếng Anh (Ensemble 3 PLMs)";
      const tierTxt = typeof d.authorship_tier === "object" && d.authorship_tier?.label_vi
        ? d.authorship_tier.label_vi
        : (d.authorship_tier || "--");
      const bypassTxt = d.bypass_report?.has_bypass_warning
        ? `CÓ CẢNH BÁO (${d.bypass_report.summary || "Phát hiện ký tự bất thường"})`
        : "Không phát hiện";
      const xaiLine = d.xai_metrics?.burstiness_score !== undefined
        ? `• XAI Ngôn ngữ học: Burstiness ${d.xai_metrics.burstiness_score}/100 | Perplexity ${d.xai_metrics.perplexity_score}/100 | MATTR ${d.xai_metrics.lexical_diversity}%`
        : "";
      const reviewMap = {
        approved: "Đạt yêu cầu học thuật",
        revise: "Cần chỉnh sửa lại",
        interview: "Yêu cầu giải trình trực tiếp",
      };
      const reviewLine = d.review_status && reviewMap[d.review_status]
        ? `• Trạng thái duyệt của Giảng viên: ${reviewMap[d.review_status]}`
        : "";
      const noteLine = d.teacher_note ? `• Nhận xét của Giảng viên: ${d.teacher_note}` : "";
      const classLine = d.class_code ? `• Lớp học phần: ${d.class_code}` : "";
      const readRep = d.readability_report;
      const readLine = readRep
        ? `• Đọc hiểu & Trích dẫn: Thời gian đọc ${readRep.reading_time_label} | TB ${readRep.avg_sentence_words} từ/câu | ${readRep.citation_count} trích dẫn | ${readRep.high_risk_sentence_count} câu rủi ro cao`
        : "";
      const secList = Array.isArray(d.section_breakdown) ? d.section_breakdown : [];
      const secLine = secList.length >= 2
        ? `• Theo Chương/Mục: ${secList.map((s) => `${s.heading} (${s.ai_percentage})`).join(" ; ")}`
        : "";
      const verifyOrigin = window.location.origin && window.location.origin !== "null"
        ? window.location.origin
        : "http://localhost:8000";
      const verifyLinkLine = d.audit_code
        ? `• Link đối chiếu chứng thực: ${verifyOrigin}/workspace?verify=${encodeURIComponent(d.audit_code)}`
        : "";
      const summaryLines = [
        "[KẾT QUẢ KIỂM ĐỊNH VĂN BẢN — VERITEXT AI]",
        classLine,
        `• Kết luận: ${isAi ? "Văn bản do AI sinh (AI-Generated)" : "Văn bản do Con người viết (Human-Written)"} (${aiPct}% AI)`,
        `• Phân loại 4 mức: ${tierTxt}`,
        `• Tuyến mô hình: ${langTxt} | Độ tin cậy: ${ov.confidence || "--"}`,
        xaiLine,
        readLine,
        secLine,
        `• Kiểm tra Anti-Bypass: ${bypassTxt}`,
        reviewLine,
        noteLine,
        d.audit_code ? `• Mã chứng thực chống giả mạo: ${d.audit_code}` : "",
        verifyLinkLine,
      ].filter(Boolean).join("\n");

      try {
        await navigator.clipboard.writeText(summaryLines);
        showToast("Đã sao chép tóm tắt nhận xét vào Clipboard!", "success", 2800);
      } catch (e) {
        showToast("Trình duyệt không cho phép truy cập Clipboard tự động.", "warning");
      }
    });
  }
}

function showSentenceTooltip(spanEl, event) {
  if (!sentenceTooltip) return;
  const idx = spanEl.dataset.sIdx || "1";
  const words = spanEl.dataset.sWords || "";
  const pct = spanEl.dataset.sPct || "0%";
  const desc = spanEl.dataset.sDesc || "";
  const color = spanEl.dataset.sColor || "green";

  sentenceTooltip.innerHTML = `
    <div class="sentence-tooltip-head">
      <span class="sentence-tooltip-idx">Câu #${escapeHtml(idx)}${words ? ` (${escapeHtml(words)} từ)` : ""}</span>
      <span class="sentence-tooltip-pct tooltip-pct-${escapeHtml(color)}">${escapeHtml(pct)} AI</span>
    </div>
    <div class="sentence-tooltip-desc">${escapeHtml(desc)}</div>
  `;
  sentenceTooltip.classList.remove("hidden");

  const pad = 12;
  const tipRect = sentenceTooltip.getBoundingClientRect();
  let left = event.clientX - tipRect.width / 2;
  let top = event.clientY - tipRect.height - 14;
  if (top < pad) top = event.clientY + 18;
  left = Math.max(pad, Math.min(window.innerWidth - tipRect.width - pad, left));

  sentenceTooltip.style.left = `${left}px`;
  sentenceTooltip.style.top = `${top}px`;
}

function hideSentenceTooltip() {
  if (sentenceTooltip) sentenceTooltip.classList.add("hidden");
}

function renderSentenceDistribution(sentences) {
  if (!sentenceDistWrap) return;
  if (!sentences || sentences.length === 0) {
    sentenceDistWrap.classList.add("hidden");
    return;
  }

  const total = sentences.length;
  const red = sentences.filter((s) => s.highlight_color === "red").length;
  const yellow = sentences.filter((s) => s.highlight_color === "yellow").length;
  const green = total - red - yellow;

  const redPct = (red / total) * 100;
  const yellowPct = (yellow / total) * 100;
  const greenPct = (green / total) * 100;

  if (distSegRed) distSegRed.style.width = `${redPct.toFixed(1)}%`;
  if (distSegYellow) distSegYellow.style.width = `${yellowPct.toFixed(1)}%`;
  if (distSegGreen) distSegGreen.style.width = `${greenPct.toFixed(1)}%`;
  if (distSummaryText) {
    distSummaryText.innerHTML = `
      <span>Phân bố <b>${total} câu</b>: <b>${red}</b> AI cao (${redPct.toFixed(0)}%) • <b>${yellow}</b> nghi vấn (${yellowPct.toFixed(0)}%) • <b>${green}</b> tự nhiên (${greenPct.toFixed(0)}%)</span>
      <span style="color: var(--text-muted); font-size: 11.5px;">Rê chuột vào từng câu để xem điểm chi tiết</span>
    `;
  }
  sentenceDistWrap.classList.remove("hidden");
}

function renderAnnotatedDocument(sentences) {
  renderSentenceDistribution(sentences);
  if (!annotatedDocContainer) return;
  annotatedDocContainer.innerHTML = "";
  hideSentenceTooltip();

  if (!sentences || sentences.length === 0) {
    const rawPreview = (textInput && textInput.value.trim()) || "";
    if (rawPreview) {
      const p = document.createElement("p");
      p.style.margin = "0";
      p.textContent = rawPreview;
      annotatedDocContainer.appendChild(p);
    } else {
      annotatedDocContainer.innerHTML = "<span style='color: var(--text-muted); font-family: var(--font-sans); font-size: 13px;'>Không có dữ liệu tách câu chi tiết cho bản ghi này.</span>";
    }
    return;
  }

  sentences.forEach((s, idx) => {
    const span = document.createElement("span");
    const color = ["red", "yellow", "green"].includes(s.highlight_color) ? s.highlight_color : "green";
    span.className = `hl-sent ${color}`;
    span.textContent = s.sentence;
    span.dataset.sIdx = String(s.sentence_index || (idx + 1));
    span.dataset.sWords = s.word_count ? String(s.word_count) : "";
    span.dataset.sPct = String(s.ai_percentage || "0%");
    span.dataset.sDesc = String(s.assessment || "");
    span.dataset.sColor = color;

    span.addEventListener("mouseenter", (e) => showSentenceTooltip(span, e));
    span.addEventListener("mousemove", (e) => showSentenceTooltip(span, e));
    span.addEventListener("mouseleave", hideSentenceTooltip);

    annotatedDocContainer.appendChild(span);

    if (idx < sentences.length - 1) {
      annotatedDocContainer.appendChild(document.createTextNode(" "));
    }
  });
}

function renderSentences(sentences) {
  sentencesContainer.innerHTML = "";
  if (!sentences || sentences.length === 0) {
    sentencesContainer.innerHTML = "<p style='color: var(--text-muted); font-size: 12px; padding: 10px;'>Không có phân tích cấp câu.</p>";
    return;
  }

  sentences.forEach((s) => {
    const item = document.createElement("div");
    item.className = `sentence-item ${s.highlight_color}`;

    const scoreTag = document.createElement("span");
    scoreTag.className = "sentence-score-tag";
    scoreTag.textContent = `[${s.ai_percentage} AI]`;

    const text = document.createElement("span");
    text.textContent = ` ${s.sentence}`;

    item.appendChild(scoreTag);
    item.appendChild(text);
    sentencesContainer.appendChild(item);
  });
}

async function openAuthenticatedPdf(scanId) {
  if (!currentUser) {
    showToast("Vui lòng đăng nhập để xuất Biên bản PDF có mã QR chứng thực.", "warning", 3200);
    showAuthModal("login");
    return;
  }
  try {
    const res = await fetch(`${API_BASE}/api/v1/report/pdf/${scanId}`, {
      headers: getAuthHeaders(),
    });
    if (!res.ok) {
      let errDetail = "Không thể xuất báo cáo PDF.";
      try {
        const err = await res.json();
        errDetail = err.detail || errDetail;
      } catch (e) {}
      throw new Error(errDetail);
    }
    const blob = await res.blob();
    const blobUrl = URL.createObjectURL(blob);
    const popup = window.open(blobUrl, "_blank");
    if (!popup) {
      // Fallback tải trực tiếp nếu trình duyệt chặn cửa sổ bật lên (Popup Blocker)
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = `AI_Audit_Report_${String(scanId).padStart(6, "0")}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
    }
    setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
  } catch (err) {
    showToast("Lỗi xuất báo cáo PDF: " + err.message, "error");
  }
}

// Export PDF Button
btnExportPdf.addEventListener("click", () => {
  if (!currentUser) {
    showToast("Vui lòng đăng nhập để xuất Biên bản PDF có mã QR chứng thực.", "warning", 3200);
    showAuthModal("login");
    return;
  }
  if (!currentScanId) {
    showToast("Lượt quét này thực hiện ở chế độ Khách chưa lưu CSDL. Hãy nhấn Kiểm tra lại để lưu và xuất PDF + QR.", "info", 3800);
    return;
  }
  openAuthenticatedPdf(currentScanId);
});


// ==============================================================================
// 5. QUẢN LÝ LỊCH SỬ QUÉT, TÌM KIẾM ĐA TIÊU CHÍ & KPIS (TAB 2)
// ==============================================================================

let historyFilterTimer = null;
let historyAbortCtrl = null;

function initHistoryFilters() {
  if (histSearchInput) {
    histSearchInput.addEventListener("input", () => {
      clearTimeout(historyFilterTimer);
      historyFilterTimer = setTimeout(() => {
        loadHistoryAndStats();
      }, 280);
    });
  }
  const histFilterClass = document.getElementById("hist-filter-class");
  const histFilterReview = document.getElementById("hist-filter-review");
  const histFilterPinned = document.getElementById("hist-filter-pinned");
  const histDateFrom = document.getElementById("hist-date-from");
  const histDateTo = document.getElementById("hist-date-to");
  [
    histFilterClass, histFilterLang, histFilterVerdict,
    histFilterReview, histFilterBypass, histFilterPinned,
    histDateFrom, histDateTo,
  ].forEach((el) => {
    if (el) {
      el.addEventListener("change", () => loadHistoryAndStats());
    }
  });

  document.getElementById("btn-reset-hist-filters")?.addEventListener("click", () => {
    if (histSearchInput) histSearchInput.value = "";
    if (histFilterClass) histFilterClass.value = "";
    if (histFilterLang) histFilterLang.value = "";
    if (histFilterVerdict) histFilterVerdict.value = "";
    if (histFilterReview) histFilterReview.value = "";
    if (histFilterBypass) histFilterBypass.checked = false;
    if (histFilterPinned) histFilterPinned.checked = false;
    if (histDateFrom) histDateFrom.value = "";
    if (histDateTo) histDateTo.value = "";
    loadHistoryAndStats();
  });

  document.getElementById("btn-history-export-xlsx")?.addEventListener("click", () => downloadHistoryExport("xlsx"));
  document.getElementById("btn-history-export-csv")?.addEventListener("click", () => downloadHistoryExport("csv"));
}

function buildHistoryFilterParams(limitVal = "50") {
  const params = new URLSearchParams({ limit: String(limitVal) });
  const histFilterClass = document.getElementById("hist-filter-class");
  const histFilterReview = document.getElementById("hist-filter-review");
  const histFilterPinned = document.getElementById("hist-filter-pinned");
  const histDateFrom = document.getElementById("hist-date-from");
  const histDateTo = document.getElementById("hist-date-to");

  const qVal = histSearchInput ? histSearchInput.value.trim() : "";
  const classVal = histFilterClass ? histFilterClass.value : "";
  const langVal = histFilterLang ? histFilterLang.value : "";
  const verdictVal = histFilterVerdict ? histFilterVerdict.value : "";
  const reviewVal = histFilterReview ? histFilterReview.value : "";
  const bypassVal = histFilterBypass ? histFilterBypass.checked : false;
  const pinnedVal = histFilterPinned ? histFilterPinned.checked : false;
  const fromVal = histDateFrom ? histDateFrom.value : "";
  const toVal = histDateTo ? histDateTo.value : "";

  if (qVal) params.set("q", qVal);
  if (classVal) params.set("class_code", classVal);
  if (langVal) params.set("language", langVal);
  if (verdictVal) params.set("verdict", verdictVal);
  if (reviewVal) params.set("review_status", reviewVal);
  if (bypassVal) params.set("bypass_only", "true");
  if (pinnedVal) params.set("pinned_only", "true");
  if (fromVal) params.set("date_from", fromVal);
  if (toVal) params.set("date_to", toVal);
  return params;
}

function hasActiveHistoryFilter() {
  const histFilterClass = document.getElementById("hist-filter-class");
  const histFilterReview = document.getElementById("hist-filter-review");
  const histFilterPinned = document.getElementById("hist-filter-pinned");
  const histDateFrom = document.getElementById("hist-date-from");
  const histDateTo = document.getElementById("hist-date-to");
  return Boolean(
    (histSearchInput && histSearchInput.value.trim()) ||
    (histFilterClass && histFilterClass.value) ||
    (histFilterLang && histFilterLang.value) ||
    (histFilterVerdict && histFilterVerdict.value) ||
    (histFilterReview && histFilterReview.value) ||
    (histFilterBypass && histFilterBypass.checked) ||
    (histFilterPinned && histFilterPinned.checked) ||
    (histDateFrom && histDateFrom.value) ||
    (histDateTo && histDateTo.value)
  );
}

async function downloadHistoryExport(format = "xlsx") {
  if (!currentUser) {
    showToast("Vui lòng đăng nhập để xuất Lịch sử ra tệp Excel / CSV.", "warning", 3200);
    showAuthModal("login");
    return;
  }
  try {
    const params = buildHistoryFilterParams("500");
    params.delete("limit");
    params.set("format", format);
    const res = await fetch(`${API_BASE}/api/v1/history/export?${params.toString()}`, {
      headers: getAuthHeaders(),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Không thể xuất danh sách lịch sử.");
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = format === "csv" ? "VeriText_LichSu_KiemDinh.csv" : "VeriText_LichSu_KiemDinh.xlsx";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 15000);
    showToast(`Đã tải xuống tệp ${format.toUpperCase()} danh sách lịch sử đang lọc!`, "success", 2800);
  } catch (err) {
    showToast(err.message || "Lỗi xuất tệp lịch sử.", "error", 3600);
  }
}

async function loadHistoryAndStats() {
  if (!currentUser) {
    if (typeof syncGuestModeAccessUI === "function") {
      syncGuestModeAccessUI();
    }
    return;
  }
  if (historyAbortCtrl) {
    historyAbortCtrl.abort();
  }
  historyAbortCtrl = new AbortController();
  const { signal } = historyAbortCtrl;

  const resetBtn = document.getElementById("btn-reset-hist-filters");
  if (resetBtn) {
    resetBtn.classList.toggle("hidden", !hasActiveHistoryFilter());
  }

  try {
    const params = buildHistoryFilterParams("50");

    const [statsRes, histRes] = await Promise.all([
      fetch(`${API_BASE}/api/v1/stats`, { headers: getAuthHeaders(), signal }),
      fetch(`${API_BASE}/api/v1/history?${params.toString()}`, { headers: getAuthHeaders(), signal }),
    ]);

    if (statsRes.ok) {
      const stats = await statsRes.json();
      animateNumericValue(kpiTotalScans, stats.total_scans || 0, (v) => Math.round(v).toLocaleString(), 520);
      animateNumericValue(kpiAiRate, stats.ai_percentage || 0, (v) => `${v.toFixed(1)}%`, 560);
      animateNumericValue(kpiTotalWords, stats.total_words_scanned || 0, (v) => Math.round(v).toLocaleString(), 600);
      animateNumericValue(kpiAvgLatency, stats.avg_inference_time_ms || 0, (v) => `${Math.round(v)} ms`, 540);
    }

    if (histRes.ok) {
      const data = await histRes.json();
      renderHistoryTable(data.history || [], data.current_user);
    } else if (historyTableBody) {
      const errData = await histRes.json().catch(() => ({}));
      historyTableBody.innerHTML = `
        <tr>
          <td colspan="8" class="text-center" style="padding: 26px; color: var(--color-danger);">
            ${escapeHtml(extractApiError(errData, `Không thể tải nhật ký kiểm định (HTTP ${histRes.status}).`))}
          </td>
        </tr>
      `;
    }
  } catch (err) {
    if (err && err.name === "AbortError") return;
    console.error("Lỗi nạp lịch sử:", err);
  }
}

btnRefreshHistory.addEventListener("click", loadHistoryAndStats);

function renderHistoryTable(items, user) {
  historyTableBody.innerHTML = "";
  if (!items || items.length === 0) {
    const isFiltered = hasActiveHistoryFilter();
    const isStudent = user && user.role === "student";
    const msg = isFiltered
      ? "Không tìm thấy lượt thẩm định nào khớp với bộ lọc hiện tại."
      : (isStudent
        ? "Bạn chưa có lượt thẩm định nào. Hãy nhập văn bản ở tab 'Thẩm Định Văn Bản' để kiểm tra!"
        : "Chưa có lượt thẩm định nào được lưu. Hãy thực hiện kiểm tra ở Tab Thẩm Định!");
    historyTableBody.innerHTML = `
      <tr>
        <td colspan="8" class="text-center" style="padding: 30px; color: var(--text-muted);">
          ${msg}
        </td>
      </tr>
    `;
    return;
  }

  items.forEach((item, idx) => {
    const tr = document.createElement("tr");
    tr.className = "row-stagger-in";
    tr.style.setProperty("--row-delay", `${Math.min(idx, 12) * 32}ms`);
    const isAi = item.verdict ? item.verdict === "AI-generated" : item.ai_probability >= 0.5;
    const badgeClass = isAi ? "badge-ai-table" : "badge-human-table";
    const badgeDot = isAi ? "ui-dot-red" : "ui-dot-green";
    const badgeText = isAi ? "AI-Generated" : "Người viết";

    const langBadge = item.language === "vi" ? "Tiếng Việt" : "Tiếng Anh";
    const bypassTag = item.has_bypass_warning ? `<span class="badge-bypass-table" title="Phát hiện ký tự ẩn / Cyrillic giả mạo">Ký tự bất thường</span>` : "";
    const safeId = Number(item.id) || 0;
    const safeWords = Number(item.word_count) || 0;
    const safeMs = Number(item.inference_time_ms) || 0;
    const safeAiPct = (Number(item.ai_probability || 0) * 100).toFixed(1);
    const auditTag = item.audit_code
      ? `<span class="audit-mini-tag" title="Nhấp để kiểm chứng chống giả mạo mã ${escapeHtml(item.audit_code)}" data-audit-code="${escapeHtml(item.audit_code)}">${escapeHtml(item.audit_code)}</span>`
      : "";

    const cleanTitle = String(item.title || item.filename || "Văn bản").replace(/\s+\.\.\.$/, "…");
    const classTag = item.class_code
      ? `<span class="history-class-tag" title="Lớp học phần">${escapeHtml(item.class_code)}</span>`
      : "";
    const presetTag = item.preset_used
      ? `<span class="history-preset-tag" title="Thể loại văn bản kiểm tra AI">${escapeHtml(item.preset_used)}</span>`
      : "";
    const reviewLabels = {
      approved: { text: "Đạt", cls: "status-approved" },
      revise: { text: "Cần sửa", cls: "status-revise" },
      interview: { text: "Giải trình", cls: "status-interview" },
    };
    const rMeta = item.review_status && reviewLabels[item.review_status];
    const reviewMiniTag = rMeta
      ? `<span class="history-review-mini ${rMeta.cls}">${rMeta.text}</span>`
      : "";

    const isPinned = Boolean(item.is_pinned);
    if (isPinned) tr.classList.add("row-is-pinned");
    const starBtn = `<button type="button" class="btn-pin-star ${isPinned ? "pinned" : ""}" onclick="togglePinHistoryItem(${safeId}, ${!isPinned})" title="${isPinned ? "Bỏ ghim bài này" : "Ghim bài quan trọng lên đầu"}" aria-label="${isPinned ? "Bỏ ghim" : "Ghim bài"}"><svg class="ui-icon" style="width:13px;height:13px;" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/></svg></button>`;

    tr.innerHTML = `
      <td class="table-num-cell"><span class="id-pin-cell">${starBtn}<b>#${safeId}</b></span></td>
      <td class="table-num-cell" style="color: var(--text-sub); font-size: 12px;">${escapeHtml(item.timestamp || "")}</td>
      <td>
        <div class="history-title-line">
          <span class="history-doc-title" title="${escapeHtml(cleanTitle)}">${escapeHtml(cleanTitle)}</span>${bypassTag}
        </div>
        <div class="history-sub-meta">
          <span>${langBadge}</span> · <span>Người nộp: <b>${escapeHtml(item.author_name || "Khách")}</b></span> ${presetTag} ${classTag} ${reviewMiniTag} ${auditTag}
        </div>
      </td>
      <td class="table-num-cell">${safeWords} từ</td>
      <td class="table-num-cell"><span class="data-badge ${badgeClass}"><span class="ui-dot ${badgeDot}"></span>${badgeText}</span></td>
      <td class="table-num-cell"><b style="font-family: var(--font-mono);">${safeAiPct}%</b></td>
      <td class="table-num-cell" style="color: var(--text-sub);">${safeMs} ms</td>
      <td class="table-actions-cell">
        <div class="table-actions-inline">
          <button class="table-btn" onclick="downloadPdf(${safeId})" title="Tải biên bản PDF">${UI_SVG.pdf}<span>PDF</span></button>
          <button class="table-btn" onclick="viewHistoryItem(${safeId})" title="Mở xem chi tiết">${UI_SVG.eye}<span>Xem</span></button>
          <button class="table-btn table-btn-icon text-danger" onclick="deleteHistoryItem(${safeId})" title="Xóa lượt quét" aria-label="Xóa lượt quét">${UI_SVG.trash}</button>
        </div>
      </td>
    `;
    const auditEl = tr.querySelector(".audit-mini-tag");
    if (auditEl) {
      auditEl.addEventListener("click", () => {
        window.openVerifyWithCode(auditEl.dataset.auditCode || "");
      });
    }
    historyTableBody.appendChild(tr);
  });
}

window.downloadPdf = function(id) {
  openAuthenticatedPdf(id);
};

window.togglePinHistoryItem = async function(id, nextPinned) {
  try {
    const res = await fetch(`${API_BASE}/api/v1/history/${id}/pin`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json", ...getAuthHeaders() },
      body: JSON.stringify({ is_pinned: Boolean(nextPinned) }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Không thể thay đổi trạng thái ghim.");
    }
    showToast(nextPinned ? `Đã ghim lượt quét #${id} lên đầu danh sách.` : `Đã bỏ ghim lượt quét #${id}.`, "success", 2200);
    loadHistoryAndStats();
  } catch (err) {
    showToast(err.message || "Lỗi cập nhật ghim.", "error", 3200);
  }
};

window._inspectDriveReturnContext = null;

function setInspectDriveReturnBanner(ctx) {
  window._inspectDriveReturnContext = ctx || null;
  const bar = document.getElementById("inspect-drive-return-bar");
  const lbl = document.getElementById("inspect-drive-return-label");
  if (!bar) return;
  if (!ctx) {
    bar.classList.add("hidden");
    return;
  }
  bar.classList.remove("hidden");
  if (lbl) {
    lbl.textContent = ctx.label || "Đang xem phân tích XAI từ Đợt nộp bài (Classroom Drive)";
  }
}

window.viewHistoryItem = async function(id, options = {}) {
  try {
    const res = await fetch(`${API_BASE}/api/v1/history/${id}`, {
      headers: getAuthHeaders(),
    });
    if (res.ok) {
      const data = await res.json();
      currentScanId = id;
      // Xóa tệp đang chọn cũ (nếu có) để tránh bám file thừa trên tab kiểm tra
      if (currentUploadedFile) {
        clearSelectedUploadFile();
      }
      textInput.value = data.full_text || data.text_snippet || "";
      updateTextCounts();
      const scanClassSel = document.getElementById("scan-class-select");
      if (scanClassSel) {
        const targetCode = String(data.class_code || "").trim();
        const hasOpt = Array.from(scanClassSel.options || []).some((opt) => opt.value === targetCode);
        scanClassSel.value = hasOpt ? targetCode : "";
      }

      const resolvedLabel = data.label || data.verdict;
      const isVi = data.language === "vi";
      const savedCoverage = (data.details && data.details.text_stats && data.details.text_stats.context_coverage)
        || (isVi ? "Hybrid v4 (256/512 Tokens)" : "Hybrid v4 (1024 Tokens)");

      // Render lại kết quả trên tab inspect (bao gồm Audit Code, Thể loại kiểm tra AI, XAI & Anti-Bypass)
      const histPresetUsed = data.preset_used || (data.details && data.details.preset_used) || "";
      renderResults({
        scan_id: id,
        audit_code: data.audit_code || null,
        class_code: data.class_code || "",
        preset_used: histPresetUsed,
        short_text_warning: Boolean(data.short_text_warning),
        short_text_message: data.short_text_message || "",
        code_switching_note: data.code_switching_note || "",
        review_status: data.review_status || "",
        teacher_note: data.teacher_note || "",
        reviewed_by: data.reviewed_by || "",
        reviewed_by_org: data.reviewed_by_org || "",
        reviewed_at: data.reviewed_at || "",
        is_pinned: Boolean(data.is_pinned),
        self_check_tips: data.self_check_tips || [],
        section_breakdown: data.section_breakdown || [],
        readability_report: data.readability_report || null,
        overall: {
          label: resolvedLabel,
          language: data.language || "en",
          ai_probability: data.ai_probability,
          human_probability: data.human_probability ?? (1.0 - data.ai_probability),
          confidence: data.confidence,
          inference_time_ms: data.inference_time_ms,
          preset_used: histPresetUsed,
          model_breakdown: data.details ? data.details.model_breakdown : null,
          text_stats: {
            word_count: data.word_count,
            char_count: data.char_count,
            context_coverage: savedCoverage,
          },
        },
        authorship_tier: (data.details && typeof data.details.authorship_tier === "object" ? data.details.authorship_tier : null) || data.authorship_tier,
        bypass_report: data.bypass_report || (data.details ? data.details.bypass_report : null),
        filter_report: data.filter_report || (data.details ? data.details.filter_report : null),
        ocr_report: data.ocr_report || (data.details ? data.details.ocr_report : null),
        xai_metrics: data.xai_metrics || (data.details ? data.details.xai_metrics : null),
        sentences: data.details ? data.details.sentences : [],
        total_processing_time_ms: data.inference_time_ms,
      });

      if (options && options.fromDrive && _driveActiveAssignment) {
        setInspectDriveReturnBanner({
          assignmentId: _driveActiveAssignment.id,
          label: `Đang xem XAI bài nộp thuộc lớp ${_driveActiveAssignment.course_code || ""} — ${_driveActiveAssignment.title || ""}`,
        });
      } else {
        setInspectDriveReturnBanner(null);
      }

      // Switch to Inspect Tab
      document.querySelector('[data-tab="tab-inspect"]').click();
    } else {
      const err = await res.json().catch(() => ({}));
      showToast(extractApiError(err, "Không thể tải chi tiết lượt quét này."), "error");
    }
  } catch (err) {
    showToast("Không thể tải chi tiết: " + err.message, "error");
  }
};

let _genericConfirmResolver = null;

function askCustomConfirm({ title = "Xác nhận thao tác", desc = "Bạn có chắc chắn muốn thực hiện thao tác này không?", confirmText = "Xác nhận xóa" } = {}) {
  const modal = document.getElementById("generic-confirm-modal");
  const titleEl = document.getElementById("generic-confirm-title");
  const descEl = document.getElementById("generic-confirm-desc");
  const okBtn = document.getElementById("btn-generic-confirm-ok");
  const cancelBtn = document.getElementById("btn-generic-confirm-cancel");
  if (!modal || !okBtn || !cancelBtn) {
    return Promise.resolve(true);
  }
  if (_genericConfirmResolver) {
    const prev = _genericConfirmResolver;
    _genericConfirmResolver = null;
    prev(false);
  }
  if (titleEl) titleEl.textContent = title;
  if (descEl) descEl.textContent = desc;
  okBtn.textContent = confirmText;
  modal.classList.remove("hidden");
  cancelBtn.focus();

  return new Promise((resolve) => {
    const finish = (val) => {
      modal.classList.add("hidden");
      okBtn.removeEventListener("click", onOk);
      cancelBtn.removeEventListener("click", onCancel);
      modal.removeEventListener("click", onOverlay);
      document.removeEventListener("keydown", onEsc);
      if (_genericConfirmResolver === finish) _genericConfirmResolver = null;
      resolve(val);
    };
    const onOk = () => finish(true);
    const onCancel = () => finish(false);
    const onOverlay = (e) => {
      if (e.target === modal) finish(false);
    };
    const onEsc = (e) => {
      if (e.key === "Escape") finish(false);
    };
    _genericConfirmResolver = finish;
    okBtn.addEventListener("click", onOk);
    cancelBtn.addEventListener("click", onCancel);
    modal.addEventListener("click", onOverlay);
    document.addEventListener("keydown", onEsc);
  });
}

window.deleteHistoryItem = async function(id) {
  const accepted = await askCustomConfirm({
    title: `Xóa lượt quét #${id}?`,
    desc: `Lượt quét #${id} sẽ bị xóa vĩnh viễn khỏi nhật ký thẩm định SQL Server.`,
    confirmText: "Xóa lượt quét",
  });
  if (!accepted) return;
  try {
    const res = await fetch(`${API_BASE}/api/v1/history/${id}`, {
      method: "DELETE",
      headers: getAuthHeaders(),
    });
    if (res.ok) {
      showToast(`Đã xóa lượt quét #${id}.`, "success", 2500);
      loadHistoryAndStats();
    } else {
      const err = await res.json().catch(() => ({}));
      showToast(extractApiError(err, "Không thể xóa lượt quét này."), "error");
    }
  } catch (err) {
    showToast("Lỗi xóa mục: " + err.message, "error");
  }
};

function extractApiError(data, fallback = "Đã xảy ra lỗi khi kết nối máy chủ.") {
  if (!data || typeof data !== "object") return fallback;
  const d = data.detail;
  if (typeof d === "string" && d.trim()) return d;
  if (Array.isArray(d) && d.length > 0) {
    const msgs = d.map((item) => {
      if (typeof item === "string") return item;
      const loc = Array.isArray(item?.loc) ? item.loc.slice(1).join(".") : "";
      const m = item?.msg || "Dữ liệu không hợp lệ";
      return loc ? `${loc}: ${m}` : m;
    });
    return msgs.join(" • ");
  }
  if (typeof data.message === "string" && data.message.trim()) return data.message;
  return fallback;
}

function escapeHtml(text) {
  return String(text ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function isSafeAvatarUrl(url) {
  if (!url || typeof url !== "string") return false;
  const u = url.trim();
  if (!u || /["'<>\s]/.test(u)) return false;
  return (
    u.startsWith("https://") ||
    u.startsWith("http://") ||
    u.startsWith("/static/") ||
    /^data:image\/(png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=]+$/i.test(u)
  );
}

// ==============================================================================
// 6. XÁC THỰC NGƯỜI DÙNG & PHÂN QUYỀN (JWT AUTHENTICATION & RBAC)
// ==============================================================================

function initAuth() {
  const savedUser = localStorage.getItem("veritext_user");
  const savedToken = localStorage.getItem("veritext_token");
  if (savedUser && savedToken) {
    try {
      currentUser = JSON.parse(savedUser);
      updateAuthUI(currentUser);
      checkUserToken();
    } catch (e) {
      handleLogout();
    }
  } else {
    if (typeof syncGuestModeAccessUI === "function") {
      syncGuestModeAccessUI();
    }
  }

  // Option 2: Nút đăng nhập nhanh trên Guest CTA (kết quả quét) & Cổng khóa Lịch sử
  document.getElementById("btn-history-open-auth")?.addEventListener("click", () => showAuthModal("login"));
  document.getElementById("btn-history-quick-teacher")?.addEventListener("click", () => handleLogin("giangvien@veritext.ai", "123456"));
  document.getElementById("btn-history-quick-student")?.addEventListener("click", () => handleLogin("sinhvien@veritext.ai", "123456"));
  document.getElementById("btn-guest-cta-auth")?.addEventListener("click", () => showAuthModal("login"));
  document.getElementById("btn-guest-cta-teacher")?.addEventListener("click", () => handleLogin("giangvien@veritext.ai", "123456"));
  document.getElementById("btn-guest-cta-student")?.addEventListener("click", () => handleLogin("sinhvien@veritext.ai", "123456"));

  if (btnOpenAuth) {
    btnOpenAuth.addEventListener("click", () => showAuthModal("login"));
  }
  if (btnCloseAuthModal) {
    btnCloseAuthModal.addEventListener("click", hideAuthModal);
  }
  if (authModal) {
    authModal.addEventListener("click", (e) => {
      if (e.target === authModal) hideAuthModal();
    });
  }

  if (tabBtnLogin && tabBtnRegister) {
    tabBtnLogin.addEventListener("click", () => switchAuthTab("login"));
    tabBtnRegister.addEventListener("click", () => switchAuthTab("register"));
  }

  const roleRadios = document.querySelectorAll('input[name="reg-role"]');
  roleRadios.forEach((r) => {
    r.addEventListener("change", () => {
      if (labelRoleStudent && labelRoleTeacher) {
        labelRoleStudent.classList.toggle("active", r.value === "student");
        labelRoleTeacher.classList.toggle("active", r.value === "teacher");
      }
    });
  });

  if (btnQuickTeacher) {
    btnQuickTeacher.addEventListener("click", async () => {
      document.getElementById("login-email").value = "giangvien@veritext.ai";
      document.getElementById("login-password").value = "123456";
      await handleLogin("giangvien@veritext.ai", "123456");
    });
  }
  if (btnQuickStudent) {
    btnQuickStudent.addEventListener("click", async () => {
      document.getElementById("login-email").value = "sinhvien@veritext.ai";
      document.getElementById("login-password").value = "123456";
      await handleLogin("sinhvien@veritext.ai", "123456");
    });
  }

  if (formLogin) {
    formLogin.addEventListener("submit", async (e) => {
      e.preventDefault();
      const email = document.getElementById("login-email").value.trim();
      const password = document.getElementById("login-password").value;
      await handleLogin(email, password);
    });
  }

  if (formRegister) {
    formRegister.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fullName = document.getElementById("reg-fullname").value.trim();
      const email = document.getElementById("reg-email").value.trim();
      const password = document.getElementById("reg-password").value;
      const confirmPassword = document.getElementById("reg-password-confirm")?.value || "";
      const role = document.querySelector('input[name="reg-role"]:checked')?.value || "student";
      if (password !== confirmPassword) {
        showAuthAlert("Mật khẩu xác nhận không khớp! Vui lòng nhập lại.");
        return;
      }
      await handleRegister(fullName, email, password, confirmPassword, role);
    });
  }

  // Toggle ẩn/hiện mật khẩu cho tất cả các ô password
  document.querySelectorAll(".btn-toggle-pwd").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.target;
      const input = document.getElementById(targetId);
      if (!input) return;
      const isHidden = input.type === "password";
      input.type = isHidden ? "text" : "password";
      btn.innerHTML = isHidden ? UI_SVG.eyeOff : UI_SVG.eye;
    });
  });

  // Thanh đo độ mạnh mật khẩu trực tiếp khi đăng ký & đặt lại mật khẩu
  bindPasswordStrengthMeter("reg-password", "reg-pwd-strength-bar", "reg-pwd-strength-text");
  bindPasswordStrengthMeter("forgot-new-password", "forgot-pwd-strength-bar", "forgot-pwd-strength-text");

  // Quên mật khẩu (OTP 6 số qua SMTP hoặc chế độ cục bộ)
  initForgotPasswordFlow();

  if (btnLogout) {
    btnLogout.addEventListener("click", openLogoutConfirmModal);
  }

  const logoutModal = document.getElementById("logout-confirm-modal");
  const btnLogoutCancel = document.getElementById("btn-logout-cancel");
  const btnLogoutConfirm = document.getElementById("btn-logout-confirm");
  if (btnLogoutCancel) {
    btnLogoutCancel.addEventListener("click", closeLogoutConfirmModal);
  }
  if (btnLogoutConfirm) {
    btnLogoutConfirm.addEventListener("click", () => {
      closeLogoutConfirmModal();
      handleLogout();
    });
  }
  if (logoutModal) {
    logoutModal.addEventListener("click", (e) => {
      if (e.target === logoutModal) closeLogoutConfirmModal();
    });
  }

  // Khởi tạo Google Sign-In (OAuth 2.0 / GIS) & Profile Modal
  initGoogleSignIn();
  initProfileModal();
}

let _googleClientId = "";
let _googleInitialized = false;
let _googleActionMode = "auth"; // "auth" (Đăng nhập / Đăng ký) hoặc "link" (Liên kết trong Hồ sơ)

function renderAllGoogleButtons() {
  const slots = [
    {
      gisId: "google-gis-button",
      fallbackId: "btn-google-fallback",
      hintId: "google-setup-hint",
      text: "continue_with",
      mode: "auth",
      skip: false,
    },
    {
      gisId: "google-gis-button-register",
      fallbackId: "btn-google-fallback-register",
      hintId: "google-setup-hint-register",
      text: "signup_with",
      mode: "auth",
      skip: false,
    },
    {
      gisId: "google-gis-button-link",
      fallbackId: "btn-google-fallback-link",
      hintId: "google-setup-hint-link",
      text: "continue_with",
      mode: "link",
      skip: Boolean(currentUser && (currentUser.is_google_linked || currentUser.auth_provider === "google")),
    },
  ];

  const isDark = document.documentElement.getAttribute("data-theme") === "dark";
  const gisReady = Boolean(_googleClientId && window.google && window.google.accounts && window.google.accounts.id);

  if (gisReady && !_googleInitialized) {
    window.google.accounts.id.initialize({
      client_id: _googleClientId,
      callback: handleGoogleCredentialResponse,
    });
    _googleInitialized = true;
  }

  slots.forEach((slot) => {
    const gisEl = document.getElementById(slot.gisId);
    const fbEl = document.getElementById(slot.fallbackId);
    const hintEl = document.getElementById(slot.hintId);
    if (!gisEl) return;

    if (slot.skip) {
      gisEl.classList.add("hidden");
      if (fbEl) fbEl.classList.add("hidden");
      if (hintEl) hintEl.classList.add("hidden");
      return;
    }

    if (gisReady) {
      gisEl.innerHTML = "";
      const hostWidth = gisEl.parentElement?.clientWidth || gisEl.clientWidth || 340;
      const btnWidth = Math.min(360, Math.max(240, hostWidth - 8));
      window.google.accounts.id.renderButton(gisEl, {
        theme: isDark ? "filled_black" : "outline",
        size: "large",
        width: btnWidth,
        text: slot.text,
        locale: "vi",
      });
      gisEl.classList.remove("hidden");
      if (fbEl) fbEl.classList.add("hidden");
      if (hintEl) hintEl.classList.add("hidden");
    } else {
      gisEl.classList.add("hidden");
      if (fbEl) fbEl.classList.remove("hidden");
    }
  });
  return gisReady;
}

async function initGoogleSignIn() {
  [
    ["btn-google-fallback", "google-setup-hint"],
    ["btn-google-fallback-register", "google-setup-hint-register"],
    ["btn-google-fallback-link", "google-setup-hint-link"],
  ].forEach(([btnId, hintId]) => {
    const btn = document.getElementById(btnId);
    const hint = document.getElementById(hintId);
    if (btn && hint) {
      btn.addEventListener("click", () => hint.classList.toggle("hidden"));
    }
  });

  // Đánh dấu chế độ callback theo khung người dùng đang thao tác (Auth vs Liên kết Hồ sơ)
  document.getElementById("google-signin-container")?.addEventListener("pointerdown", () => {
    _googleActionMode = "auth";
  });
  document.getElementById("google-register-container")?.addEventListener("pointerdown", () => {
    _googleActionMode = "auth";
  });
  document.getElementById("profile-google-link-box")?.addEventListener("pointerdown", () => {
    _googleActionMode = "link";
  });

  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/config`);
    if (!res.ok) return;
    const cfg = await res.json();
    if (!cfg.google_enabled || !cfg.google_client_id) return;
    _googleClientId = cfg.google_client_id;

    if (!renderAllGoogleButtons()) {
      let tries = 0;
      const poll = setInterval(() => {
        tries += 1;
        if (renderAllGoogleButtons() || tries >= 25) clearInterval(poll);
      }, 300);
    }
  } catch (e) {}
}

async function handleGoogleCredentialResponse(response) {
  const profModalEl = document.getElementById("profile-modal");
  const isLinkFlow = _googleActionMode === "link" || Boolean(profModalEl && !profModalEl.classList.contains("hidden") && currentUser);

  if (!response || !response.credential) {
    if (isLinkFlow) {
      showToast("Không nhận được mã xác thực từ Google.", "error");
    } else {
      showAuthAlert("Không nhận được mã xác thực từ Google.");
    }
    return;
  }

  if (isLinkFlow && currentUser) {
    const profAlert = document.getElementById("profile-alert");
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/google/link`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify({ credential: response.credential }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Không thể liên kết tài khoản Google.");

      localStorage.setItem("veritext_token", data.access_token);
      localStorage.setItem("veritext_user", JSON.stringify(data.user));
      currentUser = data.user;
      updateAuthUI(currentUser);
      if (profAlert) {
        profAlert.textContent = data.message || "Liên kết tài khoản Google thành công!";
        profAlert.className = "auth-alert auth-alert-success";
        profAlert.classList.remove("hidden");
      }
      if (typeof window._refreshProfileGoogleLinkUI === "function") {
        window._refreshProfileGoogleLinkUI();
      }
      showToast("Đã liên kết tài khoản Google thành công!", "success", 3200);
    } catch (err) {
      if (profAlert) {
        profAlert.textContent = err.message || "Lỗi liên kết tài khoản Google.";
        profAlert.className = "auth-alert auth-alert-error";
        profAlert.classList.remove("hidden");
      }
    } finally {
      _googleActionMode = "auth";
    }
    return;
  }

  clearAuthAlert();
  const isRegisterTab = Boolean(formRegister && !formRegister.classList.contains("hidden"));
  const role = isRegisterTab
    ? (document.querySelector('input[name="reg-role"]:checked')?.value || "student")
    : "student";
  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/google`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ credential: response.credential, role }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Đăng nhập Google thất bại.");

    localStorage.setItem("veritext_token", data.access_token);
    localStorage.setItem("veritext_user", JSON.stringify(data.user));
    currentUser = data.user;
    updateAuthUI(currentUser);
    showAuthAlert("Đăng nhập bằng Google thành công!", true);
    setTimeout(() => {
      hideAuthModal();
      loadHistoryAndStats();
    }, 550);
  } catch (err) {
    showAuthAlert(err.message || "Lỗi đăng nhập Google.");
  }
}

function initProfileModal() {
  const btnOpenProfile = document.getElementById("btn-open-profile");
  const profileModal = document.getElementById("profile-modal");
  const btnCloseProfile = document.getElementById("btn-close-profile-modal");
  const tabProfInfo = document.getElementById("tab-btn-prof-info");
  const tabProfPwd = document.getElementById("tab-btn-prof-pwd");
  const formProfInfo = document.getElementById("form-profile-info");
  const formProfPwd = document.getElementById("form-profile-pwd");
  const profAlert = document.getElementById("profile-alert");

  function showProfAlert(msg, isSuccess = false) {
    if (!profAlert) return;
    profAlert.textContent = msg;
    profAlert.className = "auth-alert " + (isSuccess ? "auth-alert-success" : "auth-alert-error");
    profAlert.classList.remove("hidden");
  }

  function clearProfAlert() {
    if (profAlert) profAlert.classList.add("hidden");
  }

  function switchProfTab(tab) {
    clearProfAlert();
    if (tab === "info") {
      tabProfInfo?.classList.add("active");
      tabProfPwd?.classList.remove("active");
      formProfInfo?.classList.remove("hidden");
      formProfPwd?.classList.add("hidden");
    } else {
      tabProfInfo?.classList.remove("active");
      tabProfPwd?.classList.add("active");
      formProfInfo?.classList.add("hidden");
      formProfPwd?.classList.remove("hidden");
    }
  }

  function openProfileModal() {
    if (!currentUser || !profileModal) return;
    clearProfAlert();
    switchProfTab("info");

    const avatarBox = document.getElementById("profile-avatar-box");
    const nameEl = document.getElementById("profile-summary-name");
    const emailEl = document.getElementById("profile-summary-email");
    const badgesEl = document.getElementById("profile-summary-badges");
    const tsEl = document.getElementById("profile-timestamps");
    const oldPwdGroup = document.getElementById("group-old-password");
    const oldPwdInput = document.getElementById("prof-old-pwd");

    if (avatarBox) {
      avatarBox.textContent = "";
      if (isSafeAvatarUrl(currentUser.avatar_url)) {
        const img = document.createElement("img");
        img.src = currentUser.avatar_url;
        img.alt = "Avatar";
        img.referrerPolicy = "no-referrer";
        avatarBox.appendChild(img);
      } else {
        const initials = (currentUser.full_name || currentUser.email || "U").trim().charAt(0).toUpperCase();
        avatarBox.textContent = initials;
      }
    }
    if (nameEl) nameEl.textContent = currentUser.full_name || currentUser.email;
    if (emailEl) emailEl.textContent = currentUser.email || "";
    if (badgesEl) {
      const roleLabel = currentUser.role === "teacher" ? "Giảng viên" : "Sinh viên";
      const providerLabel = currentUser.is_google_linked || currentUser.auth_provider === "google" ? "Google OAuth 2.0" : "Email / Mật khẩu";
      badgesEl.innerHTML = `<span class="data-badge badge-human-table">${roleLabel}</span> <span class="data-badge" style="background: var(--bg-card); border: 1px solid var(--border-light);">${providerLabel}</span>`;
    }
    if (tsEl) {
      tsEl.textContent = `Ngày tạo: ${currentUser.created_at || "--"} • Đăng nhập gần nhất: ${currentUser.last_login || "Vừa xong"}`;
    }

    const inputFullname = document.getElementById("prof-fullname");
    const selectRole = document.getElementById("prof-role");
    if (inputFullname) inputFullname.value = currentUser.full_name || "";
    if (selectRole) selectRole.value = currentUser.role || "student";

    const isPureGoogle = currentUser.auth_provider === "google";
    if (oldPwdGroup) oldPwdGroup.classList.toggle("hidden", isPureGoogle);
    if (oldPwdInput) oldPwdInput.required = !isPureGoogle;

    const refreshGoogleLinkUI = () => {
      const linked = Boolean(currentUser && (currentUser.is_google_linked || currentUser.auth_provider === "google"));
      const pureGoogle = Boolean(currentUser && currentUser.auth_provider === "google");
      const badgeEl = document.getElementById("prof-google-status-badge");
      const descEl = document.getElementById("prof-google-link-desc");
      const unlinkBtn = document.getElementById("btn-unlink-google");
      if (badgeEl) {
        badgeEl.textContent = linked ? "Đã liên kết Google" : "Chưa liên kết";
        badgeEl.className = linked ? "data-badge badge-human-table" : "data-badge";
      }
      if (descEl) {
        descEl.textContent = linked
          ? (pureGoogle
            ? "Tài khoản đang đăng nhập bằng Google. Bạn có thể đặt thêm mật khẩu ở tab Đổi Mật Khẩu để dùng song song."
            : "Tài khoản đã liên kết Google OAuth 2.0 (có thể đăng nhập bằng cả Email/Mật khẩu và Google).")
          : "Liên kết tài khoản Google để đăng nhập 1 chạm mà vẫn giữ nguyên toàn bộ lớp học và lịch sử.";
      }
      if (unlinkBtn) {
        unlinkBtn.classList.toggle("hidden", !linked);
        unlinkBtn.disabled = pureGoogle;
        unlinkBtn.title = pureGoogle ? "Vui lòng đặt mật khẩu ở tab Đổi Mật Khẩu trước khi hủy liên kết Google" : "";
      }
      renderAllGoogleButtons();
    };
    window._refreshProfileGoogleLinkUI = refreshGoogleLinkUI;

    profileModal.classList.remove("hidden");
    refreshGoogleLinkUI();
  }

  document.getElementById("btn-unlink-google")?.addEventListener("click", async () => {
    if (!currentUser) return;
    clearProfAlert();
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/google/link`, {
        method: "DELETE",
        headers: getAuthHeaders(),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Không thể hủy liên kết Google.");
      localStorage.setItem("veritext_token", data.access_token);
      localStorage.setItem("veritext_user", JSON.stringify(data.user));
      currentUser = data.user;
      updateAuthUI(currentUser);
      if (typeof window._refreshProfileGoogleLinkUI === "function") {
        window._refreshProfileGoogleLinkUI();
      }
      showProfAlert("Đã hủy liên kết tài khoản Google.", true);
    } catch (err) {
      showProfAlert(err.message || "Lỗi hủy liên kết Google.");
    }
  });

  function closeProfileModal() {
    if (profileModal) profileModal.classList.add("hidden");
  }

  if (btnOpenProfile) btnOpenProfile.addEventListener("click", openProfileModal);
  if (btnCloseProfile) btnCloseProfile.addEventListener("click", closeProfileModal);
  if (profileModal) {
    profileModal.addEventListener("click", (e) => {
      if (e.target === profileModal) closeProfileModal();
    });
  }
  if (tabProfInfo) tabProfInfo.addEventListener("click", () => switchProfTab("info"));
  if (tabProfPwd) tabProfPwd.addEventListener("click", () => switchProfTab("pwd"));

  if (formProfInfo) {
    formProfInfo.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fullName = document.getElementById("prof-fullname").value.trim();
      clearProfAlert();
      try {
        const res = await fetch(`${API_BASE}/api/v1/auth/profile`, {
          method: "PUT",
          headers: { "Content-Type": "application/json", ...getAuthHeaders() },
          body: JSON.stringify({ full_name: fullName }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Không thể cập nhật hồ sơ.");
        localStorage.setItem("veritext_token", data.access_token);
        localStorage.setItem("veritext_user", JSON.stringify(data.user));
        currentUser = data.user;
        updateAuthUI(currentUser);
        showProfAlert("Đã cập nhật hồ sơ thành công!", true);
        loadHistoryAndStats();
      } catch (err) {
        showProfAlert(err.message);
      }
    });
  }

  if (formProfPwd) {
    formProfPwd.addEventListener("submit", async (e) => {
      e.preventDefault();
      const oldPwd = document.getElementById("prof-old-pwd")?.value || "";
      const newPwd = document.getElementById("prof-new-pwd").value;
      const confirmPwd = document.getElementById("prof-new-pwd-confirm").value;
      clearProfAlert();
      if (newPwd !== confirmPwd) {
        showProfAlert("Mật khẩu mới xác nhận không khớp!");
        return;
      }
      try {
        const res = await fetch(`${API_BASE}/api/v1/auth/change-password`, {
          method: "POST",
          headers: { "Content-Type": "application/json", ...getAuthHeaders() },
          body: JSON.stringify({ old_password: oldPwd || null, new_password: newPwd }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || "Đổi mật khẩu thất bại.");
        formProfPwd.reset();
        if (currentUser && currentUser.auth_provider === "google") {
          currentUser.auth_provider = "hybrid";
          localStorage.setItem("veritext_user", JSON.stringify(currentUser));
          const oldPwdGroup = document.getElementById("group-old-password");
          const oldPwdInput = document.getElementById("prof-old-pwd");
          if (oldPwdGroup) oldPwdGroup.classList.remove("hidden");
          if (oldPwdInput) oldPwdInput.required = true;
        }
        showProfAlert("Đổi mật khẩu thành công!", true);
      } catch (err) {
        showProfAlert(err.message);
      }
    });
  }
}

async function checkUserToken() {
  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/me`, {
      headers: getAuthHeaders(),
    });
    if (res.ok) {
      const data = await res.json();
      currentUser = data.user;
      localStorage.setItem("veritext_user", JSON.stringify(currentUser));
      updateAuthUI(currentUser);
    } else if (res.status === 401 || res.status === 403) {
      handleLogout();
    }
  } catch (e) {}
}

function showAuthModal(tab = "login") {
  if (!authModal) return;
  _googleActionMode = "auth";
  authModal.classList.remove("hidden");
  switchAuthTab(tab);
  clearAuthAlert();
  setTimeout(() => renderAllGoogleButtons(), 30);
}

function hideAuthModal() {
  if (!authModal) return;
  authModal.classList.add("hidden");
  clearAuthAlert();
}

function switchAuthTab(tab) {
  const tabsBar = document.getElementById("auth-tabs-bar");
  const forgotView = document.getElementById("forgot-password-view");
  const modalTitle = document.getElementById("auth-modal-title");
  const modalSubtitle = document.getElementById("auth-modal-subtitle");

  if (tab === "forgot") {
    tabsBar?.classList.add("hidden");
    formLogin?.classList.add("hidden");
    formRegister?.classList.add("hidden");
    forgotView?.classList.remove("hidden");
    if (modalTitle) modalTitle.textContent = "Khôi phục mật khẩu";
    if (modalSubtitle) modalSubtitle.textContent = "Xác minh qua mã OTP 6 số (hiệu lực 10 phút)";
    clearAuthAlert();
    return;
  }

  tabsBar?.classList.remove("hidden");
  forgotView?.classList.add("hidden");

  if (tab === "login") {
    tabBtnLogin.classList.add("active");
    tabBtnRegister.classList.remove("active");
    formLogin.classList.remove("hidden");
    formRegister.classList.add("hidden");
    if (modalTitle) modalTitle.textContent = "Đăng nhập VeriText AI";
    if (modalSubtitle) modalSubtitle.textContent = "Dành cho Giảng viên và Sinh viên";
  } else {
    tabBtnLogin.classList.remove("active");
    tabBtnRegister.classList.add("active");
    formLogin.classList.add("hidden");
    formRegister.classList.remove("hidden");
    if (modalTitle) modalTitle.textContent = "Tạo tài khoản mới";
    if (modalSubtitle) modalSubtitle.textContent = "Lưu lịch sử quét và đồng bộ lớp học";
  }
  clearAuthAlert();
}

function bindPasswordStrengthMeter(inputId, barId, textId) {
  const pwdInput = document.getElementById(inputId);
  const pwdBar = document.getElementById(barId);
  const pwdText = document.getElementById(textId);
  if (!pwdInput || !pwdBar || !pwdText) return;

  pwdInput.addEventListener("input", () => {
    const v = pwdInput.value;
    let score = 0;
    if (v.length >= 6) score += 1;
    if (v.length >= 10) score += 1;
    if (/[A-Z]/.test(v) && /[a-z]/.test(v)) score += 1;
    if (/\d/.test(v)) score += 1;
    if (/[^A-Za-z0-9]/.test(v)) score += 1;

    if (!v) {
      pwdBar.style.width = "0%";
      pwdText.textContent = "Độ mạnh mật khẩu";
    } else if (score <= 2) {
      pwdBar.style.width = "33%";
      pwdBar.style.backgroundColor = "#EF4444";
      pwdText.textContent = "Yếu";
    } else if (score <= 3) {
      pwdBar.style.width = "66%";
      pwdBar.style.backgroundColor = "#F59E0B";
      pwdText.textContent = "Trung bình";
    } else {
      pwdBar.style.width = "100%";
      pwdBar.style.backgroundColor = "#10B981";
      pwdText.textContent = "Mạnh";
    }
  });
}

let forgotActiveEmail = "";
let forgotResendTimer = null;

function initForgotPasswordFlow() {
  const btnOpenForgot = document.getElementById("btn-open-forgot");
  const btnBackLogin = document.getElementById("btn-back-to-login");
  const btnChangeEmail = document.getElementById("btn-forgot-change-email");
  const btnResend = document.getElementById("btn-forgot-resend");
  const btnFillDemo = document.getElementById("btn-fill-demo-otp");
  const formReq = document.getElementById("form-forgot-request");
  const formReset = document.getElementById("form-forgot-reset");
  const otpInput = document.getElementById("forgot-otp");

  const showStep1 = () => {
    formReq?.classList.remove("hidden");
    formReset?.classList.add("hidden");
    clearAuthAlert();
    document.getElementById("forgot-email")?.focus();
  };

  const showStep2 = () => {
    formReq?.classList.add("hidden");
    formReset?.classList.remove("hidden");
    otpInput?.focus();
  };

  btnOpenForgot?.addEventListener("click", () => {
    const loginEmailVal = (document.getElementById("login-email")?.value || "").trim();
    const forgotEmailInput = document.getElementById("forgot-email");
    if (forgotEmailInput && loginEmailVal && !forgotEmailInput.value) {
      forgotEmailInput.value = loginEmailVal;
    }
    switchAuthTab("forgot");
    showStep1();
  });

  btnBackLogin?.addEventListener("click", () => {
    if (forgotResendTimer) {
      clearInterval(forgotResendTimer);
      forgotResendTimer = null;
    }
    switchAuthTab("login");
  });

  btnChangeEmail?.addEventListener("click", showStep1);

  otpInput?.addEventListener("input", () => {
    otpInput.value = otpInput.value.replace(/\D/g, "").slice(0, 6);
  });

  btnFillDemo?.addEventListener("click", () => {
    const code = (document.getElementById("forgot-demo-otp-code")?.textContent || "").trim();
    if (otpInput && code) {
      otpInput.value = code;
      document.getElementById("forgot-new-password")?.focus();
    }
  });

  const startResendCooldown = () => {
    if (!btnResend) return;
    if (forgotResendTimer) clearInterval(forgotResendTimer);
    let left = 30;
    btnResend.disabled = true;
    btnResend.textContent = `Gửi lại sau ${left}s`;
    forgotResendTimer = setInterval(() => {
      left -= 1;
      if (left <= 0) {
        clearInterval(forgotResendTimer);
        forgotResendTimer = null;
        btnResend.disabled = false;
        btnResend.textContent = "Gửi lại mã";
      } else {
        btnResend.textContent = `Gửi lại sau ${left}s`;
      }
    }, 1000);
  };

  const sendOtpRequest = async (email) => {
    const sendBtn = document.getElementById("btn-forgot-send");
    if (sendBtn) sendBtn.disabled = true;
    if (btnResend) btnResend.disabled = true;
    clearAuthAlert();

    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/forgot-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Không thể gửi mã xác nhận OTP.");
      }

      forgotActiveEmail = email;
      const infoBox = document.getElementById("forgot-otp-info");
      const demoBox = document.getElementById("forgot-demo-otp-box");
      const demoCodeEl = document.getElementById("forgot-demo-otp-code");

      if (infoBox) {
        infoBox.textContent = data.message || `Đã cấp mã OTP 6 số cho ${email}.`;
      }
      if (data.delivery_mode === "local_demo" && data.demo_otp) {
        if (demoCodeEl) demoCodeEl.textContent = data.demo_otp;
        demoBox?.classList.remove("hidden");
      } else {
        demoBox?.classList.add("hidden");
      }

      if (otpInput) otpInput.value = "";
      showStep2();
      startResendCooldown();
    } catch (err) {
      showAuthAlert(err.message || "Lỗi kết nối máy chủ.");
      if (btnResend) btnResend.disabled = false;
    } finally {
      if (sendBtn) sendBtn.disabled = false;
    }
  };

  formReq?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = (document.getElementById("forgot-email")?.value || "").trim();
    if (!email) return;
    await sendOtpRequest(email);
  });

  btnResend?.addEventListener("click", async () => {
    if (!forgotActiveEmail) return;
    await sendOtpRequest(forgotActiveEmail);
  });

  formReset?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const otpCode = (otpInput?.value || "").trim();
    const newPassword = document.getElementById("forgot-new-password")?.value || "";
    const confirmPassword = document.getElementById("forgot-new-password-confirm")?.value || "";
    const confirmBtn = document.getElementById("btn-forgot-confirm");

    if (!/^\d{6}$/.test(otpCode)) {
      showAuthAlert("Vui lòng nhập đủ 6 chữ số mã xác nhận OTP.");
      return;
    }
    if (newPassword.length < 6) {
      showAuthAlert("Mật khẩu mới phải có ít nhất 6 ký tự.");
      return;
    }
    if (newPassword !== confirmPassword) {
      showAuthAlert("Mật khẩu xác nhận không khớp! Vui lòng nhập lại.");
      return;
    }

    if (confirmBtn) confirmBtn.disabled = true;
    clearAuthAlert();

    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/reset-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: forgotActiveEmail,
          otp_code: otpCode,
          new_password: newPassword,
          confirm_password: confirmPassword,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Không thể đặt lại mật khẩu.");
      }

      // Dọn form đặt lại và quay về tab Đăng nhập với email đã điền sẵn
      formReset.reset();
      const loginEmailInput = document.getElementById("login-email");
      const loginPwdInput = document.getElementById("login-password");
      if (loginEmailInput) loginEmailInput.value = forgotActiveEmail;
      if (loginPwdInput) loginPwdInput.value = "";

      if (forgotResendTimer) {
        clearInterval(forgotResendTimer);
        forgotResendTimer = null;
      }
      switchAuthTab("login");
      showAuthAlert(data.message || "Đặt lại mật khẩu thành công! Vui lòng đăng nhập bằng mật khẩu mới.", true);
      loginPwdInput?.focus();
    } catch (err) {
      showAuthAlert(err.message || "Lỗi đặt lại mật khẩu.");
    } finally {
      if (confirmBtn) confirmBtn.disabled = false;
    }
  });
}

function showAuthAlert(msg, isSuccess = false) {
  if (!authAlert) return;
  authAlert.textContent = msg;
  authAlert.className = "auth-alert " + (isSuccess ? "auth-alert-success" : "auth-alert-error");
  authAlert.classList.remove("hidden");
}

function clearAuthAlert() {
  if (!authAlert) return;
  authAlert.classList.add("hidden");
  authAlert.textContent = "";
}

let isLoggingIn = false;

async function handleLogin(email, password) {
  if (isLoggingIn) return;
  isLoggingIn = true;
  const submitBtn = document.getElementById("btn-submit-login");
  if (submitBtn) submitBtn.disabled = true;
  clearAuthAlert();

  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(extractApiError(data, "Đăng nhập thất bại."));
    }

    localStorage.setItem("veritext_token", data.access_token);
    localStorage.setItem("veritext_user", JSON.stringify(data.user));
    currentUser = data.user;
    updateAuthUI(currentUser);

    showAuthAlert("Đăng nhập thành công! Đang chuyển hướng...", true);
    if (authModal && authModal.classList.contains("hidden")) {
      showToast(`Chào mừng ${data.user?.full_name || data.user?.email}!`, "success", 2400);
      loadHistoryAndStats();
    } else {
      setTimeout(() => {
        hideAuthModal();
        loadHistoryAndStats();
      }, 600);
    }
  } catch (err) {
    const msg = err.message || "Lỗi đăng nhập.";
    showAuthAlert(msg);
    if (!authModal || authModal.classList.contains("hidden")) {
      showToast(msg, "error", 4000);
    }
  } finally {
    isLoggingIn = false;
    if (submitBtn) submitBtn.disabled = false;
  }
}

async function handleRegister(fullName, email, password, confirmPassword, role) {
  const submitBtn = document.getElementById("btn-submit-register");
  if (submitBtn) submitBtn.disabled = true;
  clearAuthAlert();

  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        full_name: fullName,
        email,
        password,
        confirm_password: confirmPassword,
        role,
      }),
    });

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Đăng ký thất bại.");
    }

    localStorage.setItem("veritext_token", data.access_token);
    localStorage.setItem("veritext_user", JSON.stringify(data.user));
    currentUser = data.user;
    updateAuthUI(currentUser);

    showAuthAlert("Đăng ký tài khoản thành công!", true);
    setTimeout(() => {
      hideAuthModal();
      loadHistoryAndStats();
    }, 600);
  } catch (err) {
    showAuthAlert(err.message || "Lỗi đăng ký.");
  } finally {
    if (submitBtn) submitBtn.disabled = false;
  }
}

function openLogoutConfirmModal() {
  const modal = document.getElementById("logout-confirm-modal");
  const desc = document.getElementById("logout-confirm-desc");
  if (!modal) {
    handleLogout();
    return;
  }
  if (desc) {
    desc.textContent = currentUser && currentUser.full_name
      ? `Bạn có chắc chắn muốn đăng xuất khỏi tài khoản "${currentUser.full_name}" không?`
      : "Bạn có chắc chắn muốn đăng xuất khỏi phiên làm việc hiện tại không?";
  }
  modal.classList.remove("hidden");
  document.getElementById("btn-logout-cancel")?.focus();
}

function closeLogoutConfirmModal() {
  document.getElementById("logout-confirm-modal")?.classList.add("hidden");
}

function handleLogout() {
  localStorage.removeItem("veritext_token");
  localStorage.removeItem("veritext_user");
  currentUser = null;
  draftAvatarUrl = null;
  // Xóa sạch dữ liệu phiên cũ chống rò rỉ giữa các vai trò / tài khoản trên cùng trình duyệt
  currentScanId = null;
  currentAuditCode = null;
  lastRenderedResult = null;
  if (typeof clearSelectedUploadFile === "function") clearSelectedUploadFile();
  if (textInput) {
    textInput.value = "";
    updateTextCounts();
  }
  if (resultContent) resultContent.classList.add("hidden");
  if (resultActions) resultActions.classList.add("hidden");
  if (btnCopyAuditCode) btnCopyAuditCode.classList.add("hidden");
  if (typeof setInspectDriveReturnBanner === "function") setInspectDriveReturnBanner(null);
  if (historyTableBody) historyTableBody.innerHTML = "";
  if (kpiTotalScans) kpiTotalScans.textContent = "0";
  if (kpiAiRate) kpiAiRate.textContent = "0%";
  if (kpiTotalWords) kpiTotalWords.textContent = "0";
  if (kpiAvgLatency) kpiAvgLatency.textContent = "0 ms";
  selectedBatchFiles = [];
  activeBatchDetail = null;
  if (typeof renderSelectedBatchChips === "function") renderSelectedBatchChips();
  const batchResultBox = document.getElementById("batch-results-section");
  if (batchResultBox) batchResultBox.classList.add("hidden");
  const savedBatchList = document.getElementById("saved-batches-list");
  if (savedBatchList) savedBatchList.innerHTML = "";
  if (typeof compareLastData !== "undefined") compareLastData = null;
  document.getElementById("compare-result-area")?.classList.add("hidden");
  if (verifyResultBox) {
    verifyResultBox.classList.add("hidden");
    verifyResultBox.innerHTML = "";
  }
  if (typeof _driveCourses !== "undefined") _driveCourses = [];
  if (typeof _driveActiveCourse !== "undefined") _driveActiveCourse = null;
  if (typeof _driveActiveAssignment !== "undefined") _driveActiveAssignment = null;
  const navBadge = document.getElementById("nav-classroom-badge");
  if (navBadge) {
    navBadge.textContent = "0";
    navBadge.classList.add("hidden");
  }
  const bellBadge = document.getElementById("notif-bell-badge");
  if (bellBadge) {
    bellBadge.textContent = "0";
    bellBadge.classList.add("hidden");
  }
  closeAcademicDrawer();
  updateAuthUI(null);
  loadHistoryAndStats();
  showToast("Đã đăng xuất khỏi tài khoản.", "info", 2600);
}

function updateAuthUI(user) {
  const avatarImg = document.getElementById("user-avatar-img");
  if (user) {
    if (btnOpenAuth) btnOpenAuth.classList.add("hidden");
    if (userProfileBox) userProfileBox.classList.remove("hidden");
    if (btnLogout) btnLogout.classList.remove("hidden");
    const isTeacher = user.role === "teacher";
    if (avatarImg) {
      if (user.avatar_url) {
        avatarImg.src = user.avatar_url;
        avatarImg.classList.remove("hidden");
      } else {
        avatarImg.classList.add("hidden");
      }
    }
    if (userRoleBadge) {
      userRoleBadge.textContent = "";
      userRoleBadge.classList.add("hidden");
    }
    if (userDisplayName) {
      userDisplayName.textContent = user.full_name || user.email;
      userDisplayName.title = `${user.full_name} (${isTeacher ? "Giảng viên" : "Sinh viên"}) • Nhấn để xem hồ sơ`;
    }
  } else {
    if (btnOpenAuth) btnOpenAuth.classList.remove("hidden");
    if (userProfileBox) userProfileBox.classList.add("hidden");
    if (btnLogout) btnLogout.classList.add("hidden");
    if (avatarImg) avatarImg.classList.add("hidden");
  }
  syncClassroomAccessUI();
  if (typeof syncGuestModeAccessUI === "function") {
    syncGuestModeAccessUI();
  }
  if (typeof syncAcademicSidebar === "function") {
    syncAcademicSidebar();
  }
}

function syncGuestModeAccessUI() {
  const isLoggedIn = Boolean(currentUser);

  const histGate = document.getElementById("history-guest-gate");
  const histContent = document.getElementById("history-workspace-content");
  if (histGate) histGate.classList.toggle("hidden", isLoggedIn);
  if (histContent) histContent.classList.toggle("hidden", !isLoggedIn);

  const btnCompare = document.getElementById("btn-open-compare");
  if (btnCompare) {
    btnCompare.title = isLoggedIn
      ? "So sánh mức giảm % AI giữa Bản nháp cũ và Bản chỉnh sửa mới"
      : "Đăng nhập để so sánh 2 phiên bản bài viết";
  }

  const guestCta = document.getElementById("guest-pro-cta-card");
  if (guestCta) {
    guestCta.classList.toggle("hidden", isLoggedIn || !lastRenderedResult);
  }

  if (lastRenderedResult) {
    const isGuestScan = !isLoggedIn || Boolean(lastRenderedResult.guest_mode) || !currentScanId;
    if (resultActions) {
      resultActions.classList.toggle("hidden", isGuestScan);
    }
    if (typeof renderRoleEvaluationPanels === "function") {
      renderRoleEvaluationPanels(lastRenderedResult);
    }
    if (typeof renderReadabilityAndSections === "function") {
      renderReadabilityAndSections(lastRenderedResult);
    }
  }
}


// ==============================================================================
// 7. CHẤM BÀI LỚP HỌC (.ZIP / MULTI-FILE) & XUẤT BẢNG ĐIỂM EXCEL/CSV
// ==============================================================================

let selectedBatchFiles = [];
let activeBatchDetail = null;
let activeBatchRiskFilter = "all";

const classroomTeacherGate = document.getElementById("classroom-teacher-gate");
const classroomWorkspace = document.getElementById("classroom-workspace");
const btnGateTeacherLogin = document.getElementById("btn-gate-teacher-login");
const btnGateOpenModal = document.getElementById("btn-gate-open-modal");

const batchNameInput = document.getElementById("batch-name-input");
const batchPresetSelect = document.getElementById("batch-preset-select");
const batchFilterQuotes = document.getElementById("batch-filter-quotes");
const batchFilterReferences = document.getElementById("batch-filter-references");
const batchDropZone = document.getElementById("batch-drop-zone");
const batchFileInput = document.getElementById("batch-file-input");
const batchSelectedWrap = document.getElementById("batch-selected-wrap");
const batchSelectedCount = document.getElementById("batch-selected-count");
const batchSelectedChips = document.getElementById("batch-selected-chips");
const btnClearBatchFiles = document.getElementById("btn-clear-batch-files");
const btnStartBatchScan = document.getElementById("btn-start-batch-scan");
const batchSpinner = document.getElementById("batch-spinner");

const batchResultPanel = document.getElementById("batch-result-panel");
const batchResultTitle = document.getElementById("batch-result-title");
const batchResultMeta = document.getElementById("batch-result-meta");
const btnExportXlsx = document.getElementById("btn-export-xlsx");
const btnExportCsv = document.getElementById("btn-export-csv");
const bkpiTotal = document.getElementById("bkpi-total");
const bkpiHigh = document.getElementById("bkpi-high");
const bkpiMod = document.getElementById("bkpi-mod");
const bkpiSafe = document.getElementById("bkpi-safe");
const bkpiBypass = document.getElementById("bkpi-bypass");
const batchSkippedBox = document.getElementById("batch-skipped-box");
const batchSkippedText = document.getElementById("batch-skipped-text");
const batchSubmissionsTbody = document.getElementById("batch-submissions-tbody");
const batchRiskFilters = document.querySelectorAll(".batch-risk-filter");
const savedBatchesList = document.getElementById("saved-batches-list");
const btnRefreshBatches = document.getElementById("btn-refresh-batches");

const TIER_SHORT_LABELS = {
  AI_PURE: "AI toàn phần",
  HYBRID_MIXED: "Văn bản lai",
  AI_ASSISTED: "AI biên tập",
  HUMAN_PURE: "Tự viết",
};

function isTeacherRole(user) {
  return Boolean(user && (user.role === "teacher" || user.role === "admin"));
}

function syncClassroomAccessUI() {
  const isLoggedIn = Boolean(currentUser && currentUser.id);
  const isTeacher = isTeacherRole(currentUser);
  const authShell = document.getElementById("classroom-auth-shell");
  const modeBar = document.getElementById("classroom-mode-bar");
  const driveHub = document.getElementById("classroom-drive-hub");

  if (classroomTeacherGate) classroomTeacherGate.classList.toggle("hidden", isLoggedIn);
  if (authShell) authShell.classList.toggle("hidden", !isLoggedIn);

  if (!isLoggedIn) {
    activeBatchDetail = null;
    if (batchResultPanel) batchResultPanel.classList.add("hidden");
    if (typeof resetClassroomDriveState === "function") resetClassroomDriveState();
    return;
  }

  if (modeBar) modeBar.classList.toggle("hidden", !isTeacher);

  if (!isTeacher) {
    // Sinh viên luôn ở chế độ Lớp học & Nộp bài (ẩn tab chấm .ZIP của Giảng viên)
    window.__classroomSubMode = "drive";
    if (driveHub) driveHub.classList.remove("hidden");
    if (classroomWorkspace) classroomWorkspace.classList.add("hidden");
    activeBatchDetail = null;
    if (batchResultPanel) batchResultPanel.classList.add("hidden");
  } else {
    const mode = window.__classroomSubMode || "drive";
    applyClassroomSubMode(mode);
    loadSavedBatches();
  }

  if (typeof syncClassroomDriveUI === "function") {
    syncClassroomDriveUI();
  }
}

function applyClassroomSubMode(mode) {
  const safeMode = mode === "zip" && isTeacherRole(currentUser) ? "zip" : "drive";
  window.__classroomSubMode = safeMode;
  const driveHub = document.getElementById("classroom-drive-hub");
  const btnDrive = document.getElementById("btn-mode-drive");
  const btnZip = document.getElementById("btn-mode-zip");
  if (driveHub) driveHub.classList.toggle("hidden", safeMode !== "drive");
  if (classroomWorkspace) classroomWorkspace.classList.toggle("hidden", safeMode !== "zip");
  if (btnDrive) {
    btnDrive.classList.toggle("active", safeMode === "drive");
    btnDrive.setAttribute("aria-selected", String(safeMode === "drive"));
  }
  if (btnZip) {
    btnZip.classList.toggle("active", safeMode === "zip");
    btnZip.setAttribute("aria-selected", String(safeMode === "zip"));
  }
}

function initClassroomBatchUI() {
  const btnGateStudentLogin = document.getElementById("btn-gate-student-login");
  if (btnGateStudentLogin) {
    btnGateStudentLogin.addEventListener("click", async () => {
      await handleLogin("sinhvien@veritext.ai", "123456");
      syncClassroomAccessUI();
    });
  }
  if (btnGateTeacherLogin) {
    btnGateTeacherLogin.addEventListener("click", async () => {
      await handleLogin("giangvien@veritext.ai", "123456");
      syncClassroomAccessUI();
    });
  }
  if (btnGateOpenModal) {
    btnGateOpenModal.addEventListener("click", () => showAuthModal("login"));
  }
  document.getElementById("btn-mode-drive")?.addEventListener("click", () => {
    applyClassroomSubMode("drive");
    if (typeof syncClassroomDriveUI === "function") syncClassroomDriveUI();
  });
  document.getElementById("btn-mode-zip")?.addEventListener("click", () => {
    applyClassroomSubMode("zip");
    loadSavedBatches();
  });
  if (typeof initClassroomDriveUI === "function") {
    initClassroomDriveUI();
  }

  if (batchDropZone && batchFileInput) {
    batchDropZone.addEventListener("click", () => batchFileInput.click());
    batchDropZone.addEventListener("dragover", (e) => {
      e.preventDefault();
      batchDropZone.classList.add("dragover");
    });
    batchDropZone.addEventListener("dragleave", () => {
      batchDropZone.classList.remove("dragover");
    });
    batchDropZone.addEventListener("drop", (e) => {
      e.preventDefault();
      batchDropZone.classList.remove("dragover");
      if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
        addBatchFiles(Array.from(e.dataTransfer.files));
      }
    });
    batchFileInput.addEventListener("change", () => {
      if (batchFileInput.files && batchFileInput.files.length > 0) {
        addBatchFiles(Array.from(batchFileInput.files));
        batchFileInput.value = "";
      }
    });
  }

  if (btnClearBatchFiles) {
    btnClearBatchFiles.addEventListener("click", () => {
      selectedBatchFiles = [];
      renderSelectedBatchFiles();
    });
  }

  if (btnStartBatchScan) {
    btnStartBatchScan.addEventListener("click", runClassroomBatchScan);
  }

  if (btnExportXlsx) {
    btnExportXlsx.addEventListener("click", () => {
      if (activeBatchDetail) downloadBatchExport(activeBatchDetail.id, "xlsx");
    });
  }
  if (btnExportCsv) {
    btnExportCsv.addEventListener("click", () => {
      if (activeBatchDetail) downloadBatchExport(activeBatchDetail.id, "csv");
    });
  }

  batchRiskFilters.forEach((btn) => {
    btn.addEventListener("click", () => {
      activeBatchRiskFilter = btn.dataset.risk || "all";
      batchRiskFilters.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      if (activeBatchDetail) renderBatchSubmissionsTable(activeBatchDetail.submissions || []);
    });
  });

  if (btnRefreshBatches) {
    btnRefreshBatches.addEventListener("click", loadSavedBatches);
  }
}

function addBatchFiles(fileList) {
  const allowed = ["zip", "docx", "doc", "pdf", "txt", "png", "jpg", "jpeg", "webp", "bmp", "tif", "tiff"];
  fileList.forEach((f) => {
    const ext = (f.name.split(".").pop() || "").toLowerCase();
    if (!allowed.includes(ext)) return;
    if (!selectedBatchFiles.some((x) => x.name === f.name && x.size === f.size)) {
      selectedBatchFiles.push(f);
    }
  });
  renderSelectedBatchFiles();
}

function renderSelectedBatchFiles() {
  if (!batchSelectedWrap || !batchSelectedChips) return;
  if (selectedBatchFiles.length === 0) {
    batchSelectedWrap.classList.add("hidden");
    batchSelectedChips.innerHTML = "";
    return;
  }
  batchSelectedWrap.classList.remove("hidden");
  if (batchSelectedCount) {
    batchSelectedCount.textContent = `Đã chọn ${selectedBatchFiles.length} tệp sẵn sàng chấm`;
  }
  batchSelectedChips.innerHTML = "";
  selectedBatchFiles.forEach((f) => {
    const chip = document.createElement("span");
    chip.className = "batch-file-chip";
    const lowerName = f.name.toLowerCase();
    const kind = lowerName.endsWith(".zip")
      ? "ZIP"
      : /\.(png|jpe?g|webp|bmp|tiff?)$/.test(lowerName)
        ? "IMG"
        : "DOC";
    chip.textContent = `[${kind}] ${f.name} (${(f.size / 1024).toFixed(1)} KB)`;
    batchSelectedChips.appendChild(chip);
  });
}

async function runClassroomBatchScan() {
  if (!isTeacherRole(currentUser)) {
    showToast("Vui lòng đăng nhập tài khoản Giảng viên để chấm bài lớp học.", "warning");
    return;
  }
  if (selectedBatchFiles.length === 0) {
    showToast("Vui lòng kéo thả tệp .ZIP hoặc chọn ít nhất 1 tệp bài nộp của sinh viên!", "warning");
    return;
  }

  const preset = batchPresetSelect ? batchPresetSelect.value : "balanced";
  const batchClassCode = (document.getElementById("batch-class-select")?.value || "").trim();
  const formData = new FormData();
  formData.append("batch_name", (batchNameInput && batchNameInput.value.trim()) || "Đợt chấm bài lớp học");
  if (batchClassCode) {
    formData.append("class_code", batchClassCode);
  }
  formData.append("threshold", String(getPresetThreshold(preset, 0.5)));
  formData.append("strictness_preset", preset);
  formData.append("filter_quotes", batchFilterQuotes ? batchFilterQuotes.checked : false);
  formData.append("filter_references", batchFilterReferences ? batchFilterReferences.checked : true);
  selectedBatchFiles.forEach((file) => formData.append("files", file));

  btnStartBatchScan.disabled = true;
  const txtEl = btnStartBatchScan.querySelector(".btn-text");
  if (txtEl) txtEl.textContent = "Đang giải nén & chấm toàn lớp...";
  if (batchSpinner) batchSpinner.classList.remove("hidden");

  try {
    const res = await fetch(`${API_BASE}/api/v1/classroom/batch-scan`, {
      method: "POST",
      headers: getAuthHeaders(),
      body: formData,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Lỗi HTTP ${res.status}`);
    }

    selectedBatchFiles = [];
    renderSelectedBatchFiles();
    renderBatchDetail(data.batch, data.skipped_files || []);
    loadSavedBatches();
    showToast(`Hoàn tất chấm lớp: ${data.batch.total_files} bài nộp! Lưu ý: Kết quả chỉ mang tính tham khảo hỗ trợ giảng viên sàng lọc.`, "success", 5200);
  } catch (err) {
    showToast("Lỗi chấm bài lớp học: " + err.message, "error", 5000);
  } finally {
    btnStartBatchScan.disabled = false;
    if (txtEl) txtEl.textContent = "Bắt Đầu Chấm Cả Lớp";
    if (batchSpinner) batchSpinner.classList.add("hidden");
  }
}

function renderBatchDetail(batch, skippedFiles = []) {
  if (!batch || !batchResultPanel) return;
  activeBatchDetail = batch;
  activeBatchRiskFilter = "all";
  batchRiskFilters.forEach((b) => b.classList.toggle("active", b.dataset.risk === "all"));

  batchResultPanel.classList.remove("hidden");
  if (batchResultTitle) batchResultTitle.textContent = batch.batch_name || "Kết quả chấm lớp";
  if (batchResultMeta) {
    batchResultMeta.textContent = `Mã đợt #${batch.id} • Giảng viên: ${batch.teacher_name} • ${batch.created_at} • AI trung bình lớp: ${(batch.avg_ai_probability * 100).toFixed(1)}%`;
  }

  animateNumericValue(bkpiTotal, batch.total_files || 0, (v) => String(Math.round(v)), 480);
  animateNumericValue(bkpiHigh, batch.high_risk_count || 0, (v) => String(Math.round(v)), 520);
  animateNumericValue(bkpiMod, batch.moderate_risk_count || 0, (v) => String(Math.round(v)), 540);
  animateNumericValue(bkpiSafe, batch.safe_count || 0, (v) => String(Math.round(v)), 560);
  animateNumericValue(bkpiBypass, batch.bypass_count || 0, (v) => String(Math.round(v)), 580);
  const bkpiSim = document.getElementById("bkpi-similarity");
  const simPairs = Array.isArray(batch.similarity_pairs) ? batch.similarity_pairs : [];
  if (bkpiSim) {
    animateNumericValue(bkpiSim, simPairs.length, (v) => String(Math.round(v)), 600);
  }

  // Hiển thị thẻ Cảnh báo Trùng lặp Chéo nội bộ lớp học (>= 75%)
  const simCard = document.getElementById("batch-similarity-card");
  const simList = document.getElementById("batch-similarity-list");
  const simCountBadge = document.getElementById("batch-similarity-count");
  if (simCard && simList) {
    if (simPairs.length > 0) {
      simCard.classList.remove("hidden");
      if (simCountBadge) simCountBadge.textContent = `${simPairs.length} cặp`;
      simList.innerHTML = "";
      simPairs.forEach((p) => {
        const row = document.createElement("div");
        row.className = "sim-pair-row";
        const lvlCls = p.level === "critical" ? "level-critical" : "level-high";
        const canCompare = Number(p.scan_id_a) > 0 && Number(p.scan_id_b) > 0;
        const cmpBtnHtml = canCompare
          ? `<button type="button" class="table-btn" onclick="openCompareWithScanIds(${Number(p.scan_id_a)}, ${Number(p.scan_id_b)})">So sánh 2 bài</button>`
          : "";
        row.innerHTML = `
          <div class="sim-pair-info">
            <div class="sim-pair-names">
              <strong>${escapeHtml(p.student_a || p.title_a)}</strong>
              <span style="color: var(--text-muted);">↔</span>
              <strong>${escapeHtml(p.student_b || p.title_b)}</strong>
            </div>
            <span class="sim-pair-reason">${escapeHtml(p.reason || "")} · ${Number(p.shared_word_count || 0)} từ chung</span>
          </div>
          <div class="sim-pair-actions">
            <span class="sim-pct-badge ${lvlCls}">${Number(p.similarity_pct || 0).toFixed(1)}% giống nhau</span>
            ${cmpBtnHtml}
          </div>
        `;
        simList.appendChild(row);
      });
    } else {
      simCard.classList.add("hidden");
      simList.innerHTML = "";
    }
  }

  if (batchSkippedBox && batchSkippedText) {
    if (skippedFiles && skippedFiles.length > 0) {
      batchSkippedBox.classList.remove("hidden");
      batchSkippedText.textContent = `Đã bỏ qua ${skippedFiles.length} tệp không hợp lệ: ` +
        skippedFiles.slice(0, 4).map((s) => `${s.filename} (${s.reason})`).join(" • ");
    } else {
      batchSkippedBox.classList.add("hidden");
    }
  }

  renderBatchSubmissionsTable(batch.submissions || [], simPairs);
  batchResultPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

function renderBatchSubmissionsTable(submissions, simPairs = null) {
  if (!batchSubmissionsTbody) return;
  const pairsList = Array.isArray(simPairs) ? simPairs : (activeBatchDetail?.similarity_pairs || []);
  const maxSimByScanId = {};
  pairsList.forEach((p) => {
    const pct = Number(p.similarity_pct || 0);
    if (p.scan_id_a) maxSimByScanId[p.scan_id_a] = Math.max(maxSimByScanId[p.scan_id_a] || 0, pct);
    if (p.scan_id_b) maxSimByScanId[p.scan_id_b] = Math.max(maxSimByScanId[p.scan_id_b] || 0, pct);
  });

  const filtered = submissions.filter((s) => {
    if (activeBatchRiskFilter === "all") return true;
    if (activeBatchRiskFilter === "bypass") return !!s.has_bypass_warning;
    return s.risk_level === activeBatchRiskFilter;
  });

  batchSubmissionsTbody.innerHTML = "";
  if (filtered.length === 0) {
    batchSubmissionsTbody.innerHTML = `<tr><td colspan="8" class="text-center" style="padding: 20px; color: var(--text-muted);">Không có bài nộp nào thuộc nhóm lọc này.</td></tr>`;
    return;
  }

  filtered.forEach((s, idx) => {
    const tr = document.createElement("tr");
    tr.className = "row-stagger-in";
    tr.style.setProperty("--row-delay", `${Math.min(idx, 12) * 35}ms`);
    const riskClass = s.risk_level === "high" ? "risk-high" : s.risk_level === "moderate" ? "risk-moderate" : "risk-safe";
    const riskDot = s.risk_level === "high" ? "ui-dot-red" : s.risk_level === "moderate" ? "ui-dot-amber" : "ui-dot-green";
    const riskText = s.risk_level === "high" ? "Nguy cơ cao" : s.risk_level === "moderate" ? "Cần xem xét" : "An toàn";
    const langTag = s.language === "vi" ? "Tiếng Việt" : "Tiếng Anh";
    const bypassBadge = s.has_bypass_warning ? `<span class="badge-bypass-table">Ký tự bất thường</span>` : "";
    const safeScanId = Number(s.scan_id) || 0;
    const simMax = maxSimByScanId[safeScanId] || 0;
    const simBadge = simMax >= 75 ? `<span class="badge-sim-table" title="Bài nộp có độ tương đồng chéo cao với bài khác trong lớp">Trùng ${simMax.toFixed(0)}%</span>` : "";
    const safeWords = Number(s.word_count) || 0;
    const safeAiPct = (Number(s.ai_probability || 0) * 100).toFixed(1);
    const tierText = TIER_SHORT_LABELS[s.authorship_tier] || s.verdict;
    const burstStr = s.burstiness_score !== null && s.burstiness_score !== undefined ? `${Number(s.burstiness_score)}/100` : "--";

    tr.innerHTML = `
      <td class="table-num-cell"><b>${idx + 1}</b></td>
      <td>
        <b>${escapeHtml(s.student_label || s.title)}</b>${bypassBadge}${simBadge}
        <div style="font-size: 11px; color: var(--text-muted);">${safeWords} từ · ${escapeHtml(s.title)}</div>
      </td>
      <td class="table-num-cell">${langTag}</td>
      <td class="table-num-cell"><b style="font-family: var(--font-mono);">${safeAiPct}%</b></td>
      <td class="table-num-cell"><span class="risk-pill ${riskClass}"><span class="ui-dot ${riskDot}"></span>${riskText}</span></td>
      <td class="table-num-cell" style="font-size: 12px;">${escapeHtml(tierText)}</td>
      <td class="table-num-cell" style="font-family: var(--font-mono); font-size: 12px;">${escapeHtml(burstStr)}</td>
      <td class="table-actions-cell">
        <div class="table-actions-inline">
          <button class="table-btn" onclick="downloadPdf(${safeScanId})">${UI_SVG.pdf}<span>PDF</span></button>
          <button class="table-btn" onclick="viewHistoryItem(${safeScanId})">${UI_SVG.eye}<span>Xem</span></button>
        </div>
      </td>
    `;
    batchSubmissionsTbody.appendChild(tr);
  });
}

async function loadSavedBatches() {
  if (!savedBatchesList || !isTeacherRole(currentUser)) return;
  try {
    const res = await fetch(`${API_BASE}/api/v1/classroom/batches`, {
      headers: getAuthHeaders(),
    });
    if (!res.ok) return;
    const data = await res.json();
    const batches = data.batches || [];

    if (batches.length === 0) {
      savedBatchesList.innerHTML = `<p style="color: var(--text-muted); font-size: 13px; text-align: center; padding: 18px;">Chưa có đợt chấm bài lớp học nào. Hãy kéo thả tệp .ZIP ở trên để bắt đầu!</p>`;
      return;
    }

    savedBatchesList.innerHTML = "";
    batches.forEach((b) => {
      const safeBatchId = Number(b.id) || 0;
      const row = document.createElement("div");
      row.className = "saved-batch-row";
      row.innerHTML = `
        <div class="saved-batch-info">
          <strong>#${safeBatchId} · ${escapeHtml(b.batch_name)}</strong>
          <div class="saved-batch-stats">
            ${escapeHtml(b.created_at || "")} · ${Number(b.total_files) || 0} bài ·
            <span class="ui-dot ui-dot-red"></span>${Number(b.high_risk_count) || 0} cao ·
            <span class="ui-dot ui-dot-amber"></span>${Number(b.moderate_risk_count) || 0} xem xét ·
            <span class="ui-dot ui-dot-green"></span>${Number(b.safe_count) || 0} an toàn
            ${Number(b.bypass_count) ? ` · ${Number(b.bypass_count)} bất thường` : ""}
          </div>
        </div>
        <div class="saved-batch-actions table-actions-inline">
          <button class="table-btn" onclick="openClassroomBatch(${safeBatchId})">${UI_SVG.eye}<span>Mở bảng điểm</span></button>
          <button class="table-btn" onclick="downloadBatchExport(${safeBatchId}, 'xlsx')">${UI_SVG.pdf}<span>Excel</span></button>
          <button class="table-btn table-btn-icon text-danger" onclick="deleteClassroomBatch(${safeBatchId})" title="Xóa đợt chấm" aria-label="Xóa đợt chấm">${UI_SVG.trash}</button>
        </div>
      `;
      savedBatchesList.appendChild(row);
    });
  } catch (err) {
    console.error("Lỗi nạp đợt chấm lớp học:", err);
  }
}

window.openClassroomBatch = async function(batchId) {
  try {
    const res = await fetch(`${API_BASE}/api/v1/classroom/batches/${batchId}`, {
      headers: getAuthHeaders(),
    });
    if (!res.ok) throw new Error("Không thể tải chi tiết đợt chấm.");
    const detail = await res.json();
    renderBatchDetail(detail, []);
  } catch (err) {
    showToast(err.message, "error");
  }
};

window.deleteClassroomBatch = async function(batchId) {
  const accepted = await askCustomConfirm({
    title: `Xóa đợt chấm lớp học #${batchId}?`,
    desc: `Đợt chấm #${batchId} sẽ bị xóa khỏi danh sách đã lưu.`,
    confirmText: "Xóa đợt chấm",
  });
  if (!accepted) return;
  try {
    const res = await fetch(`${API_BASE}/api/v1/classroom/batches/${batchId}`, {
      method: "DELETE",
      headers: getAuthHeaders(),
    });
    if (res.ok) {
      if (activeBatchDetail && activeBatchDetail.id === batchId && batchResultPanel) {
        batchResultPanel.classList.add("hidden");
        activeBatchDetail = null;
      }
      showToast(`Đã xóa đợt chấm #${batchId}.`, "success", 2500);
      loadSavedBatches();
    } else {
      const err = await res.json().catch(() => ({}));
      showToast(err.detail || "Không thể xóa đợt chấm này.", "error");
    }
  } catch (err) {
    showToast("Lỗi xóa đợt chấm: " + err.message, "error");
  }
};

window.downloadBatchExport = async function(batchId, fmt = "xlsx") {
  try {
    const res = await fetch(`${API_BASE}/api/v1/classroom/batches/${batchId}/export?format=${fmt}`, {
      headers: getAuthHeaders(),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || "Không thể xuất bảng điểm.");
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `Bang_Diem_Kiem_Dinh_Lop_${String(batchId).padStart(4, "0")}.${fmt}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    showToast(`Đã tải xuống bảng điểm .${fmt.toUpperCase()} thành công!`, "success", 2800);
  } catch (err) {
    showToast("Lỗi xuất bảng điểm: " + err.message, "error");
  }
};


// ==============================================================================
// 8. CỔNG XÁC THỰC CHỐNG GIẢ MẠO BIÊN BẢN PDF (HMAC-SHA256 + QR CODE)
// ==============================================================================

function initVerifyCertificateModal() {
  if (!verifyModal) return;

  const closeVerify = () => {
    verifyModal.classList.add("hidden");
  };

  if (btnOpenVerify) {
    btnOpenVerify.addEventListener("click", () => {
      verifyModal.classList.remove("hidden");
      if (verifyCodeInput && currentAuditCode && !verifyCodeInput.value.trim()) {
        verifyCodeInput.value = currentAuditCode;
      }
      verifyCodeInput?.focus();
    });
  }

  if (btnCloseVerifyModal) {
    btnCloseVerifyModal.addEventListener("click", closeVerify);
  }

  verifyModal.addEventListener("click", (e) => {
    if (e.target === verifyModal) closeVerify();
  });

  if (formVerifyCert) {
    formVerifyCert.addEventListener("submit", async (e) => {
      e.preventDefault();
      const rawCode = verifyCodeInput ? verifyCodeInput.value.trim() : "";
      if (!rawCode) return;
      await verifyAuditCode(rawCode);
    });
  }

  // Hỗ trợ tự động mở & điều hướng theo query params từ Showcase (/), PDF QR & Chrome Extension
  try {
    const params = new URLSearchParams(window.location.search);
    const verifyParam = params.get("verify");
    const actionParam = (params.get("action") || "").trim().toLowerCase();
    const tabParam = (params.get("tab") || "").trim().toLowerCase();
    const langParam = (params.get("lang") || "").trim().toLowerCase();

    if (verifyParam && verifyParam.trim()) {
      window.openVerifyWithCode(verifyParam.trim());
    } else if (actionParam === "verify") {
      window.openVerifyWithCode("");
    } else if (actionParam === "auth") {
      const btnOpenAuth = document.getElementById("btn-open-auth");
      if (btnOpenAuth && !currentUser) btnOpenAuth.click();
    }

    if (tabParam && ["inspect", "classroom", "history", "architecture"].includes(tabParam)) {
      window.activateWorkspaceTab?.(`tab-${tabParam}`);
    }

    if (langParam === "vi" || langParam === "en") {
      const sampleBtn = langParam === "vi" ? btnSampleAiVi : btnSampleAi;
      if (sampleBtn && textInput && !textInput.value.trim()) {
        sampleBtn.click();
      }
    }
  } catch (e) {}
}

window.openVerifyWithCode = function(code) {
  if (!verifyModal) return;
  verifyModal.classList.remove("hidden");
  if (verifyCodeInput) {
    verifyCodeInput.value = (code || "").trim().toUpperCase();
  }
  if (code && code.trim()) {
    verifyAuditCode(code.trim());
  }
};

async function verifyAuditCode(rawCode) {
  if (!verifyResultBox) return;
  const cleanCode = rawCode.trim().toUpperCase();
  if (btnSubmitVerify) btnSubmitVerify.disabled = true;
  verifyResultBox.className = "verify-result-box";
  verifyResultBox.innerHTML = `<span style="display:inline-flex;align-items:center;gap:8px;"><span class="ui-dot ui-dot-amber"></span><span>Đang đối chiếu chữ ký mật mã HMAC-SHA256 với SQL Server VeriTextAI...</span></span>`;
  verifyResultBox.classList.remove("hidden");

  try {
    const res = await fetch(`${API_BASE}/api/v1/verify/${encodeURIComponent(cleanCode)}`);
    const data = await res.json();

    if (res.ok && data.valid && data.certificate) {
      const c = data.certificate;
      const aiPct = ((Number(c.ai_probability) || 0) * 100).toFixed(2);
      const isAi = c.verdict ? c.verdict === "AI-generated" : Number(c.ai_probability) >= 0.5;
      const verdictStr = isAi ? "VĂN BẢN DO AI SINH" : "DO CON NGƯỜI VIẾT";
      const langStr = c.language === "vi" ? "Tiếng Việt (Hybrid v4)" : "Tiếng Anh (Hybrid v4)";
      const tierStr = TIER_SHORT_LABELS[c.authorship_tier] || c.authorship_tier || "--";
      const bypassStr = c.has_bypass_warning ? "Có phát hiện ký tự bất thường" : "Sạch (Không phát hiện)";
      const reviewLabelMap = {
        approved: "Đạt yêu cầu (Đã duyệt)",
        revise: "Cần chỉnh sửa & nộp lại",
        interview: "Mời trao đổi học thuật",
      };
      const reviewLabel = c.review_status && reviewLabelMap[c.review_status] ? reviewLabelMap[c.review_status] : "";
      const reviewExtras = [
        c.teacher_grade ? `Điểm: ${escapeHtml(c.teacher_grade)}` : "",
        c.reviewed_by ? `GV: ${escapeHtml(c.reviewed_by)}` : "",
      ].filter(Boolean).join(" • ");
      const reviewRowHtml = reviewLabel
        ? `<div><span>Phê duyệt Giảng viên</span><strong>${escapeHtml(reviewLabel)}${reviewExtras ? ` (${reviewExtras})` : ""}</strong></div>`
        : "";
      const classRowHtml = c.class_code
        ? `<div><span>Lớp học phần</span><strong>${escapeHtml(c.class_code)}</strong></div>`
        : "";

      verifyResultBox.className = "verify-result-box verify-valid";
      verifyResultBox.innerHTML = `
        <div style="font-weight: 700; font-size: 13.5px; margin-bottom: 4px;">
          BIÊN BẢN KIỂM ĐỊNH THẬT — CHỮ KÝ SỐ HỢP LỆ 100%
        </div>
        <div style="font-size: 12px; opacity: 0.92;">${escapeHtml(data.message || "")}</div>
        <div class="verify-cert-grid">
          <div><span>Mã chứng thực</span><strong style="font-family: var(--font-mono);">${escapeHtml(data.audit_code)}</strong></div>
          <div><span>Thời điểm lưu trữ</span><strong>${escapeHtml(c.timestamp || "--")}</strong></div>
          <div><span>Kết luận gốc</span><strong>${verdictStr} (${aiPct}% AI)</strong></div>
          <div><span>Phân loại 4 mức</span><strong>${escapeHtml(tierStr)}</strong></div>
          <div><span>Ngôn ngữ &amp; Độ dài</span><strong>${langStr} • ${Number(c.word_count || 0).toLocaleString()} từ</strong></div>
          <div><span>Kiểm tra Anti-Bypass</span><strong>${bypassStr}</strong></div>
          <div><span>Tài liệu / Tiêu đề</span><strong>${escapeHtml(c.title || c.filename || "Văn bản trực tiếp")}</strong></div>
          <div><span>Tài khoản thẩm định</span><strong>${escapeHtml(c.author_name || "Khách vãng lai")}</strong></div>
          ${classRowHtml}
          ${reviewRowHtml}
        </div>
      `;
    } else if (data && data.ai_hidden_by_teacher) {
      verifyResultBox.className = "verify-result-box";
      verifyResultBox.innerHTML = `
        <div style="font-weight: 700; font-size: 13.5px; margin-bottom: 4px; color: var(--color-warning, #B45309);">
          BIÊN BẢN HỢP LỆ — ĐANG TẠM ẨN ĐIỂM AI THEO CẤU HÌNH GIẢNG VIÊN
        </div>
        <div>${escapeHtml(data.message || "Giảng viên đang tắt chế độ công khai điểm AI cho bài nộp này.")}</div>
      `;
    } else {
      verifyResultBox.className = "verify-result-box verify-invalid";
      verifyResultBox.innerHTML = `
        <div style="font-weight: 700; font-size: 13.5px; margin-bottom: 4px;">
          KHÔNG HỢP LỆ — NGHI VẤN BIÊN BẢN ĐÃ BỊ CHỈNH SỬA
        </div>
        <div>${escapeHtml(extractApiError(data, "Không thể xác thực mã kiểm định này."))}</div>
      `;
    }
  } catch (err) {
    verifyResultBox.className = "verify-result-box verify-invalid";
    verifyResultBox.innerHTML = `<strong>Lỗi kết nối máy chủ:</strong> ${escapeHtml(err.message || "Không thể kiểm tra.")}`;
  } finally {
    if (btnSubmitVerify) btnSubmitVerify.disabled = false;
  }
}


// ==============================================================================
// 9. THANH TRƯỢT HỌC THUẬT TRÁI (HỒ SƠ, AVATAR, TRƯỜNG/LỚP, TIỆN ÍCH & GẦN ĐÂY)
// ==============================================================================

let drawerActiveTab = "profile";
let draftAvatarUrl = null; // null = giữ nguyên currentUser.avatar_url

function openAcademicDrawer(tabName) {
  const drawer = document.getElementById("academic-drawer");
  const rail = document.getElementById("academic-rail");
  const backdrop = document.getElementById("academic-drawer-backdrop");
  if (!drawer) return;

  if (tabName) switchAcademicDrawerTab(tabName);
  drawer.classList.add("open");
  drawer.setAttribute("aria-hidden", "false");
  rail?.classList.add("drawer-is-open");
  backdrop?.classList.remove("hidden");

  if (drawerActiveTab === "recent") loadSidebarRecentScans();
  if (drawerActiveTab === "tools") loadSidebarQuickStats();
}

function closeAcademicDrawer() {
  const drawer = document.getElementById("academic-drawer");
  const rail = document.getElementById("academic-rail");
  const backdrop = document.getElementById("academic-drawer-backdrop");
  if (!drawer) return;

  drawer.classList.remove("open");
  drawer.setAttribute("aria-hidden", "true");
  rail?.classList.remove("drawer-is-open");
  backdrop?.classList.add("hidden");
  document.querySelectorAll(".rail-icon-btn[data-drawer-tab]").forEach((b) => b.classList.remove("active"));
}

function switchAcademicDrawerTab(tabName) {
  drawerActiveTab = tabName || "profile";
  document.querySelectorAll(".drawer-tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.drawerTab === drawerActiveTab);
  });
  document.querySelectorAll(".rail-icon-btn[data-drawer-tab]").forEach((b) => {
    b.classList.toggle("active", b.dataset.drawerTab === drawerActiveTab);
  });
  document.querySelectorAll(".drawer-pane").forEach((pane) => {
    pane.classList.toggle("active", pane.id === `drawer-pane-${drawerActiveTab}`);
  });

  if (drawerActiveTab === "recent") loadSidebarRecentScans();
  if (drawerActiveTab === "tools") loadSidebarQuickStats();
}

function compressAvatarImageFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Không thể đọc tệp ảnh."));
    reader.onload = (ev) => {
      const img = new Image();
      img.onerror = () => reject(new Error("Tệp không phải hình ảnh hợp lệ."));
      img.onload = () => {
        const size = 160;
        const canvas = document.createElement("canvas");
        canvas.width = size;
        canvas.height = size;
        const ctx = canvas.getContext("2d");
        const minSide = Math.min(img.width, img.height);
        const sx = (img.width - minSide) / 2;
        const sy = (img.height - minSide) / 2;
        ctx.fillStyle = "#FFFFFF";
        ctx.fillRect(0, 0, size, size);
        ctx.drawImage(img, sx, sy, minSide, minSide, 0, 0, size, size);
        resolve(canvas.toDataURL("image/jpeg", 0.86));
      };
      img.src = ev.target.result;
    };
    reader.readAsDataURL(file);
  });
}

function renderAvatarIntoElement(el, avatarUrl, fullName, isTeacher) {
  if (!el) return;
  el.textContent = "";
  if (isSafeAvatarUrl(avatarUrl)) {
    const img = document.createElement("img");
    img.src = avatarUrl;
    img.alt = "Avatar";
    img.referrerPolicy = "no-referrer";
    el.appendChild(img);
  } else if (fullName) {
    el.textContent = fullName.trim().charAt(0).toUpperCase();
  } else {
    el.textContent = isTeacher ? "G" : "U";
  }
}

function applyPresetOnMainWorkspace(presetKey, options = {}) {
  const { applyRecommendedFilters = false } = options;
  const meta = getPresetMeta(presetKey) || getPresetMeta("balanced");
  if (!meta) return;
  const pct = Math.round(Number(meta.threshold) * 100);
  currentStrictnessPreset = meta.key;
  if (thresholdRange) thresholdRange.value = String(pct);
  if (thresholdVal) thresholdVal.textContent = `${pct}%`;
  if (scanPresetSelect) {
    const customOpt = scanPresetSelect.querySelector('option[value="custom"]');
    if (customOpt) customOpt.hidden = true;
    scanPresetSelect.value = meta.key;
  }
  if (applyRecommendedFilters) {
    if (chkFilterQuotes) chkFilterQuotes.checked = Boolean(meta.recommended_filter_quotes);
    if (chkFilterReferences) chkFilterReferences.checked = Boolean(meta.recommended_filter_references);
  }
  updateScanPresetHint(meta.key, pct);
}

async function saveUserProfilePatch(patchPayload, successMsg = "Đã lưu hồ sơ vào SQL Server!") {
  if (!currentUser) {
    showToast("Vui lòng đăng nhập để lưu thông tin cá nhân!", "warning");
    return false;
  }
  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/profile`, {
      method: "PUT",
      headers: { "Content-Type": "application/json", ...getAuthHeaders() },
      body: JSON.stringify(patchPayload),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || "Không thể lưu hồ sơ.");

    localStorage.setItem("veritext_token", data.access_token);
    localStorage.setItem("veritext_user", JSON.stringify(data.user));
    currentUser = data.user;
    draftAvatarUrl = null;
    updateAuthUI(currentUser);
    if (successMsg) showToast(successMsg, "success", 2800);
    return true;
  } catch (err) {
    showToast(err.message || "Lỗi lưu hồ sơ.", "error", 4200);
    return false;
  }
}

function syncAcademicSidebar() {
  const railAvatar = document.getElementById("rail-avatar-content");
  const headAvatar = document.getElementById("drawer-head-avatar");
  const headName = document.getElementById("drawer-head-name");
  const headRolePill = document.getElementById("drawer-head-role-pill");
  const headSub = document.getElementById("drawer-head-sub");
  const guestCard = document.getElementById("drawer-guest-card");
  const profForm = document.getElementById("drawer-profile-form");
  const classesBadge = document.getElementById("rail-classes-badge");
  const addClassWrap = document.getElementById("sb-add-class-wrap");
  const gotoActionBtn = document.getElementById("btn-sb-goto-action");

  const isTeacher = currentUser && currentUser.role === "teacher";
  const activeAvatar = draftAvatarUrl !== null ? draftAvatarUrl : (currentUser?.avatar_url || "");

  renderAvatarIntoElement(railAvatar, activeAvatar, currentUser?.full_name, isTeacher);
  renderAvatarIntoElement(headAvatar, activeAvatar, currentUser?.full_name, isTeacher);

  if (currentUser) {
    if (headName) headName.textContent = currentUser.full_name || currentUser.email;
    if (headRolePill) {
      headRolePill.textContent = isTeacher ? "Giảng viên" : "Sinh viên";
      headRolePill.className = "drawer-role-pill" + (isTeacher ? " role-teacher" : "");
    }
    const subParts = [currentUser.class_name, currentUser.school_name].filter(Boolean);
    if (headSub) headSub.textContent = subParts.length ? subParts.join(" • ") : currentUser.email;

    guestCard?.classList.add("hidden");
    profForm?.classList.remove("hidden");
    addClassWrap?.classList.remove("hidden");

    renderAvatarIntoElement(document.getElementById("sb-avatar-preview"), activeAvatar, currentUser.full_name, isTeacher);
    const setVal = (id, v) => { const el = document.getElementById(id); if (el) el.value = v || ""; };
    setVal("sb-fullname", currentUser.full_name);
    setVal("sb-role", currentUser.role || "student");
    setVal("sb-code", currentUser.academic_code);
    setVal("sb-school", currentUser.school_name);
    setVal("sb-dept", currentUser.department_name);
    setVal("sb-class", currentUser.class_name);

    const codeLbl = document.getElementById("sb-code-label");
    const classLbl = document.getElementById("sb-class-label");
    if (codeLbl) codeLbl.textContent = isTeacher ? "Mã Giảng viên (MSGV)" : "Mã Sinh viên (MSSV)";
    if (classLbl) classLbl.textContent = isTeacher ? "Cố vấn / Lớp phụ trách" : "Lớp sinh hoạt";

    const unifiedCourses = getUnifiedCoursesList();
    if (classesBadge) {
      classesBadge.textContent = String(unifiedCourses.length);
      classesBadge.classList.toggle("hidden", unifiedCourses.length === 0);
    }

    const defPreset = currentUser.default_preset || "balanced";
    const sbPresetSel = document.getElementById("sb-default-preset-select");
    if (sbPresetSel && getPresetMeta(defPreset)) {
      sbPresetSel.value = defPreset;
      updateDrawerPresetDesc(defPreset);
    }

    if (gotoActionBtn) {
      gotoActionBtn.textContent = isTeacher ? "Mở Lớp học & Chấm bài" : "Mở Lớp học & Nộp bài";
    }
    if (typeof loadDriveCourses === "function") {
      loadDriveCourses(false);
    }
    if (typeof loadNotificationsSummary === "function") {
      loadNotificationsSummary();
    }
  } else {
    if (typeof resetNotificationsUI === "function") {
      resetNotificationsUI();
    }
    if (headName) headName.textContent = "Khách vãng lai";
    if (headRolePill) {
      headRolePill.textContent = "Khách";
      headRolePill.className = "drawer-role-pill";
    }
    if (headSub) headSub.textContent = "Đăng nhập để lưu hồ sơ & lớp học";
    guestCard?.classList.remove("hidden");
    profForm?.classList.add("hidden");
    addClassWrap?.classList.add("hidden");
    classesBadge?.classList.add("hidden");
    if (gotoActionBtn) gotoActionBtn.textContent = "Tải tệp / Ảnh để kiểm tra";
  }

  renderSidebarClasses();
  renderSidebarChecklist();
  if (typeof syncPersonalizationUI === "function") {
    syncPersonalizationUI();
  }
  if (typeof loadClassSummariesAndSync === "function") {
    loadClassSummariesAndSync();
  }
  if (lastRenderedResult && typeof renderRoleEvaluationPanels === "function") {
    renderRoleEvaluationPanels(lastRenderedResult);
  }
}

function getUnifiedCoursesList() {
  const out = [];
  const seen = new Set();
  const driveList = Array.isArray(_driveCourses) ? _driveCourses : [];
  driveList.forEach((c) => {
    const code = String(c.course_code || "").trim();
    if (!code) return;
    seen.add(code.toLowerCase());
    out.push({
      isDrive: true,
      id: c.id,
      code,
      name: c.course_name || code,
      semester: c.semester || "HK1 2026-2027",
      join_code: c.join_code || "",
      student_count: Number(c.student_count || 0),
      assignment_count: Number(c.assignment_count || 0),
      submission_count: Number(c.submission_count || 0),
      preset: "balanced",
    });
  });
  const legacyList = Array.isArray(currentUser?.managed_classes) ? currentUser.managed_classes : [];
  legacyList.forEach((cls, idx) => {
    const code = String(cls.code || "").trim();
    if (!code || seen.has(code.toLowerCase())) return;
    seen.add(code.toLowerCase());
    out.push({
      isDrive: false,
      legacyIdx: idx,
      code,
      name: cls.name || code,
      semester: cls.semester || "HK1 2026-2027",
      join_code: "",
      student_count: Number(cls.student_count || 0),
      assignment_count: 0,
      submission_count: 0,
      preset: cls.preset || "balanced",
    });
  });
  return out;
}

function renderSidebarClasses() {
  const titleEl = document.getElementById("sb-classes-title");
  const subEl = document.getElementById("sb-classes-subtitle");
  const listEl = document.getElementById("sb-classes-list");
  const addTitle = document.getElementById("sb-add-class-title");
  const joinBox = document.getElementById("sb-join-class-fields");
  const createBox = document.getElementById("sb-create-class-fields");
  const classesBadge = document.getElementById("rail-classes-badge");
  if (!listEl) return;

  const isTeacher = isTeacherRole(currentUser);
  if (titleEl) {
    titleEl.textContent = isTeacher ? "Lớp học phần (Classroom Drive)" : "Lớp học phần đã tham gia";
  }
  if (subEl) {
    subEl.textContent = isTeacher
      ? "Nguồn đồng bộ duy nhất với Lớp Học & Nộp Bài — mở thư mục lớp, chấm .ZIP hoặc lọc lịch sử."
      : "Mở lớp để nộp bài trực tuyến, gắn mã lớp khi tự kiểm tra hoặc nhập mã mời mới.";
  }
  if (addTitle) {
    addTitle.textContent = isTeacher ? "Tạo lớp học phần mới (Classroom Drive)" : "Tham gia lớp học bằng mã mời";
  }
  if (joinBox) joinBox.classList.toggle("hidden", isTeacher);
  if (createBox) createBox.classList.toggle("hidden", !isTeacher);

  if (!currentUser) {
    listEl.innerHTML = `<div class="drawer-empty-note">Đăng nhập tài khoản Giảng viên hoặc Sinh viên để đồng bộ lớp học phần trên SQL Server.</div>`;
    return;
  }

  const classes = getUnifiedCoursesList();
  if (classesBadge) {
    classesBadge.textContent = String(classes.length);
    classesBadge.classList.toggle("hidden", classes.length === 0);
  }
  if (classes.length === 0) {
    listEl.innerHTML = isTeacher
      ? `<div class="drawer-empty-note">Chưa có lớp học nào. Hãy tạo lớp mới ngay bên dưới để nhận mã mời cho sinh viên.</div>`
      : `<div class="drawer-empty-note">Chưa tham gia lớp nào. Nhập mã mời (ví dụ <code>VT-23D5</code>) ở bên dưới để vào lớp.</div>`;
    return;
  }

  listEl.innerHTML = "";
  classes.forEach((cls, idx) => {
    const card = document.createElement("div");
    card.className = "sb-class-card";
    const countTxt = cls.isDrive
      ? ` • ${cls.student_count} SV • ${cls.assignment_count} đợt`
      : (cls.student_count ? ` • ${cls.student_count} SV` : "");
    const liveStat = classSummariesCache[cls.code];
    const statsHtml = liveStat
      ? `<div class="sb-class-live-stats"><span>${liveStat.total_scans} lượt chấm</span> · <span>TB ${liveStat.avg_ai_pct}% AI</span></div>`
      : `<div class="sb-class-live-stats" style="color: var(--text-muted);">${cls.isDrive ? `Mã mời: ${escapeHtml(cls.join_code)}` : "Nhãn lớp cá nhân"}</div>`;
    const primaryBtn = cls.isDrive
      ? `<button type="button" class="btn-drawer-primary" data-drive-open="${cls.id}">${isTeacher ? "Mở Lớp học" : "Vào nộp bài"}</button>`
      : `<button type="button" class="btn-drawer-primary" data-class-run="${idx}">${isTeacher ? "Chấm .ZIP" : "Tự rà bài"}</button>`;
    const extraZipBtn = (isTeacher && cls.isDrive)
      ? `<button type="button" class="btn-drawer-mini" data-class-zip="${idx}" title="Chuyển sang chấm nhanh .ZIP gắn lớp này">.ZIP</button>`
      : "";
    const delBtn = (!cls.isDrive && cls.legacyIdx !== undefined)
      ? `<button type="button" class="btn-drawer-mini text-danger" data-class-del="${cls.legacyIdx}" title="Xóa nhãn lớp cũ">Xóa</button>`
      : "";
    card.innerHTML = `
      <div class="sb-class-card-top">
        <span class="sb-class-code">${escapeHtml(cls.code)}</span>
        <span style="font-size: 11px; color: var(--text-muted);">${cls.isDrive ? escapeHtml(cls.join_code) : "Nhãn cũ"}</span>
      </div>
      <div class="sb-class-name">${escapeHtml(cls.name)}</div>
      <div class="sb-class-meta">${escapeHtml(cls.semester)}${countTxt}</div>
      ${statsHtml}
      <div class="sb-class-actions">
        ${primaryBtn}
        ${extraZipBtn}
        <button type="button" class="btn-drawer-mini" data-class-hist="${idx}" title="Xem lịch sử bài nộp thuộc lớp này">Lịch sử</button>
        ${delBtn}
      </div>
    `;
    listEl.appendChild(card);
  });

  listEl.querySelectorAll("[data-drive-open]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cid = Number(btn.dataset.driveOpen);
      if (!cid) return;
      document.querySelector('[data-tab="tab-classroom"]')?.click();
      applyClassroomSubMode("drive");
      openDriveCourse(cid);
      closeAcademicDrawer();
    });
  });

  listEl.querySelectorAll("[data-class-zip]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cls = classes[Number(btn.dataset.classZip)];
      if (!cls) return;
      const batchClassSel = document.getElementById("batch-class-select");
      if (batchClassSel) batchClassSel.value = cls.code;
      if (batchNameInput) batchNameInput.value = `${cls.code} - ${cls.name}`;
      document.querySelector('[data-tab="tab-classroom"]')?.click();
      applyClassroomSubMode("zip");
      closeAcademicDrawer();
      showToast(`Đã chọn lớp ${cls.code} vào Chấm nhanh .ZIP.`, "info", 2800);
    });
  });

  listEl.querySelectorAll("[data-class-run]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cls = classes[Number(btn.dataset.classRun)];
      if (!cls) return;
      const scanClassSel = document.getElementById("scan-class-select");
      const batchClassSel = document.getElementById("batch-class-select");
      if (isTeacher) {
        if (batchClassSel) batchClassSel.value = cls.code;
        if (batchNameInput) batchNameInput.value = `${cls.code} - ${cls.name}`;
        if (batchPresetSelect) batchPresetSelect.value = cls.preset || "balanced";
        document.querySelector('[data-tab="tab-classroom"]')?.click();
        applyClassroomSubMode("zip");
        closeAcademicDrawer();
        showToast(`Đã chọn lớp ${cls.code} (${cls.name}) vào Chấm nhanh .ZIP!`, "success", 3200);
      } else {
        if (scanClassSel) scanClassSel.value = cls.code;
        applyPresetOnMainWorkspace(cls.preset || "balanced");
        document.querySelector('[data-tab="tab-inspect"]')?.click();
        closeAcademicDrawer();
        textInput?.focus();
        showToast(`Đã gắn môn ${cls.code}!`, "info", 2800);
      }
    });
  });

  listEl.querySelectorAll("[data-class-hist]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const cls = classes[Number(btn.dataset.classHist)];
      if (!cls) return;
      const histFilterClass = document.getElementById("hist-filter-class");
      if (histFilterClass) {
        if (!Array.from(histFilterClass.options).some((o) => o.value === cls.code)) {
          const opt = document.createElement("option");
          opt.value = cls.code;
          opt.textContent = cls.code;
          histFilterClass.appendChild(opt);
        }
        histFilterClass.value = cls.code;
      }
      document.querySelector('[data-tab="tab-history"]')?.click();
      closeAcademicDrawer();
      loadHistoryAndStats();
      showToast(`Đang lọc lịch sử riêng của lớp ${cls.code}.`, "info", 2400);
    });
  });

  listEl.querySelectorAll("[data-class-del]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const idx = Number(btn.dataset.classDel);
      const next = [...(currentUser?.managed_classes || [])];
      const removed = next.splice(idx, 1)[0];
      await saveUserProfilePatch({ managed_classes: next }, `Đã xóa nhãn lớp ${removed?.code || ""}.`);
    });
  });
}

function renderSidebarChecklist() {
  const titleEl = document.getElementById("sb-checklist-title");
  const progEl = document.getElementById("sb-checklist-progress");
  const wrapEl = document.getElementById("sb-checklist-items");
  if (!wrapEl) return;

  const isTeacher = currentUser && currentUser.role === "teacher";
  const storageKey = isTeacher ? "veritext_check_teacher" : "veritext_check_student";
  const items = isTeacher
    ? [
        "Giữ bật 'Bỏ Tài liệu tham khảo' trước khi chấm bài",
        "Xem có cảnh báo chèn ký tự ẩn hoặc chữ bất thường không",
        "Đọc kỹ các câu được tô màu đỏ/vàng trong bài làm",
        "Tải Biên bản PDF có mã QR để lưu hồ sơ hoặc trao đổi",
      ]
    : [
        "Tách rõ mục Tài liệu tham khảo & các đoạn trích dẫn nguồn",
        "Xem các câu được tô màu đỏ/vàng để rà lại đoạn viết khuôn mẫu",
        "Diễn đạt lại bằng lập luận và văn phong tự nhiên của bản thân",
        "Kiểm tra lại tệp hoặc ảnh bài làm trước khi nộp lên hệ thống",
      ];

  if (titleEl) {
    titleEl.textContent = isTeacher ? "Danh sách rà soát (Giảng viên)" : "Danh sách kiểm tra trước khi nộp";
  }

  let saved = {};
  try { saved = JSON.parse(localStorage.getItem(storageKey) || "{}"); } catch (e) {}

  const updateCount = () => {
    const done = items.filter((_, i) => Boolean(saved[i])).length;
    if (progEl) progEl.textContent = `${done}/${items.length}`;
  };

  wrapEl.innerHTML = "";
  items.forEach((txt, i) => {
    const label = document.createElement("label");
    label.className = "drawer-check-row" + (saved[i] ? " checked" : "");
    label.innerHTML = `<input type="checkbox" ${saved[i] ? "checked" : ""}><span>${escapeHtml(txt)}</span>`;
    const cb = label.querySelector("input");
    cb.addEventListener("change", () => {
      saved[i] = cb.checked;
      label.classList.toggle("checked", cb.checked);
      try { localStorage.setItem(storageKey, JSON.stringify(saved)); } catch (e) {}
      updateCount();
    });
    wrapEl.appendChild(label);
  });
  updateCount();
}

async function loadSidebarQuickStats() {
  const sEl = document.getElementById("sb-kpi-scans");
  const aEl = document.getElementById("sb-kpi-ai");
  const wEl = document.getElementById("sb-kpi-words");
  if (!sEl) return;
  if (!currentUser) {
    sEl.textContent = "--";
    if (aEl) aEl.textContent = "--%";
    if (wEl) wEl.textContent = "--";
    return;
  }
  try {
    const res = await fetch(`${API_BASE}/api/v1/stats`, { headers: getAuthHeaders() });
    if (!res.ok) return;
    const st = await res.json();
    sEl.textContent = (st.total_scans || 0).toLocaleString();
    if (aEl) aEl.textContent = `${Number(st.ai_percentage || 0).toFixed(1)}%`;
    if (wEl) wEl.textContent = (st.total_words_scanned || 0).toLocaleString();
  } catch (e) {}
}

async function loadSidebarRecentScans() {
  const listEl = document.getElementById("sb-recent-list");
  if (!listEl) return;
  if (!currentUser) {
    listEl.innerHTML = `
      <div class="sb-recent-guest-wrap">
        <p>Chế độ Khách chỉ kiểm tra nhanh (như Extension), không lưu lịch sử. Đăng nhập để xem lại các bài đã quét.</p>
        <button type="button" id="btn-sb-recent-login" class="btn-drawer-primary" style="width: 100%;">Đăng nhập ngay</button>
      </div>
    `;
    document.getElementById("btn-sb-recent-login")?.addEventListener("click", () => {
      closeAcademicDrawer();
      showAuthModal("login");
    });
    return;
  }
  listEl.innerHTML = `<div class="drawer-empty-note">Đang tải lượt quét gần đây...</div>`;
  try {
    const res = await fetch(`${API_BASE}/api/v1/history?limit=6`, { headers: getAuthHeaders() });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    const items = data.history || [];
    if (items.length === 0) {
      listEl.innerHTML = `<div class="drawer-empty-note">Chưa có lượt quét nào gần đây.</div>`;
      return;
    }
    listEl.innerHTML = "";
    items.forEach((it) => {
      const aiProb = Number(it.ai_probability) || 0;
      const pct = (aiProb * 100).toFixed(1);
      const toneClass = aiProb >= 0.65 ? "is-ai" : aiProb >= 0.4 ? "is-mid" : "is-human";
      const langLabel = it.language === "vi" ? "Tiếng Việt" : "Tiếng Anh";
      const timeShort = String(it.timestamp || "").replace(/^\d{4}-/, "");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "sb-recent-item";
      btn.innerHTML = `
        <div class="sb-recent-main">
          <div class="sb-recent-title-row">
            <span class="sb-recent-dot ${toneClass}" aria-hidden="true"></span>
            <span class="sb-recent-title">${escapeHtml(it.title || it.filename || "Văn bản")}</span>
          </div>
          <div class="sb-recent-meta">${langLabel} · ${Number(it.word_count) || 0} từ · ${escapeHtml(timeShort)}${it.has_bypass_warning ? " · Ký tự bất thường" : ""}</div>
        </div>
        <span class="sb-recent-score ${toneClass}">${pct}%</span>
      `;
      btn.addEventListener("click", () => {
        closeAcademicDrawer();
        window.viewHistoryItem(it.id);
      });
      listEl.appendChild(btn);
    });
  } catch (err) {
    listEl.innerHTML = `<div class="drawer-empty-note">Không thể tải lượt quét gần đây.</div>`;
  }
}

function initAcademicSidebar() {
  const rail = document.getElementById("academic-rail");
  const drawer = document.getElementById("academic-drawer");
  const backdrop = document.getElementById("academic-drawer-backdrop");
  const btnToggle = document.getElementById("btn-rail-toggle");
  const btnClose = document.getElementById("btn-close-drawer");
  if (!rail || !drawer) return;

  // Rail clicks -> mở drawer đúng tab hoặc đóng nếu bấm lại tab đang mở
  rail.querySelectorAll("[data-drawer-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetTab = btn.dataset.drawerTab;
      if (drawer.classList.contains("open") && drawerActiveTab === targetTab) {
        closeAcademicDrawer();
      } else {
        openAcademicDrawer(targetTab);
      }
    });
  });

  btnToggle?.addEventListener("click", () => {
    if (drawer.classList.contains("open")) {
      closeAcademicDrawer();
    } else {
      openAcademicDrawer(drawerActiveTab || "profile");
    }
  });
  btnClose?.addEventListener("click", closeAcademicDrawer);
  backdrop?.addEventListener("click", closeAcademicDrawer);

  // Drawer internal tab switching
  document.querySelectorAll(".drawer-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchAcademicDrawerTab(btn.dataset.drawerTab));
  });

  // Guest quick actions
  document.getElementById("btn-drawer-quick-teacher")?.addEventListener("click", () => handleLogin("giangvien@veritext.ai", "123456"));
  document.getElementById("btn-drawer-quick-student")?.addEventListener("click", () => handleLogin("sinhvien@veritext.ai", "123456"));
  document.getElementById("btn-drawer-open-auth")?.addEventListener("click", () => {
    closeAcademicDrawer();
    showAuthModal("login");
  });

  // Upload custom Avatar image (compressed 160x160 JPEG Data URL)
  const avatarInput = document.getElementById("sb-avatar-file");
  document.getElementById("btn-sb-upload-avatar")?.addEventListener("click", () => avatarInput?.click());
  avatarInput?.addEventListener("change", async () => {
    const file = avatarInput.files && avatarInput.files[0];
    if (!file) return;
    try {
      const compressed = await compressAvatarImageFile(file);
      draftAvatarUrl = compressed;
      renderAvatarIntoElement(document.getElementById("sb-avatar-preview"), compressed, currentUser?.full_name, currentUser?.role === "teacher");
      showToast("Đã chọn ảnh đại diện mới — nhấn 'Lưu Hồ Sơ' để lưu!", "info", 2800);
    } catch (err) {
      showToast(err.message || "Không thể xử lý ảnh đại diện.", "error");
    } finally {
      avatarInput.value = "";
    }
  });

  document.getElementById("btn-sb-clear-avatar")?.addEventListener("click", () => {
    draftAvatarUrl = "";
    renderAvatarIntoElement(document.getElementById("sb-avatar-preview"), "", currentUser?.full_name, currentUser?.role === "teacher");
  });

  // Save Profile Form
  const profForm = document.getElementById("drawer-profile-form");
  profForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const saveBtn = document.getElementById("btn-sb-save-profile");
    if (saveBtn) saveBtn.disabled = true;
    const payload = {
      full_name: document.getElementById("sb-fullname")?.value.trim(),
      academic_code: document.getElementById("sb-code")?.value.trim() || "",
      school_name: document.getElementById("sb-school")?.value.trim() || "",
      department_name: document.getElementById("sb-dept")?.value.trim() || "",
      class_name: document.getElementById("sb-class")?.value.trim() || "",
    };
    if (draftAvatarUrl !== null) {
      payload.avatar_url = draftAvatarUrl;
    }
    await saveUserProfilePatch(payload, "Đã cập nhật Hồ sơ & Avatar lên SQL Server!");
    if (saveBtn) saveBtn.disabled = false;
  });

  // Open Change Password tab in Profile Modal & Logout from Drawer
  document.getElementById("btn-sb-open-pwd")?.addEventListener("click", () => {
    closeAcademicDrawer();
    document.getElementById("btn-open-profile")?.click();
    setTimeout(() => document.getElementById("tab-btn-prof-pwd")?.click(), 60);
  });
  document.getElementById("btn-sb-logout")?.addEventListener("click", openLogoutConfirmModal);

  // Create real Classroom Drive course from Left Drawer (Teacher)
  document.getElementById("btn-sb-add-class")?.addEventListener("click", async () => {
    const code = (document.getElementById("sb-new-class-code")?.value || "").trim();
    const name = (document.getElementById("sb-new-class-name")?.value || "").trim();
    const semester = (document.getElementById("sb-new-class-sem")?.value || "HK1 2026-2027").trim();

    if (!code || !name) {
      showToast("Vui lòng nhập đầy đủ Mã lớp và Tên môn học!", "warning");
      return;
    }
    const btn = document.getElementById("btn-sb-add-class");
    if (btn) btn.disabled = true;
    try {
      const res = await fetch(`${API_BASE}/api/v1/courses`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify({ course_code: code, course_name: name, semester }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(extractApiError(data, "Không thể tạo lớp học."));
      if (document.getElementById("sb-new-class-code")) document.getElementById("sb-new-class-code").value = "";
      if (document.getElementById("sb-new-class-name")) document.getElementById("sb-new-class-name").value = "";
      showToast(`Đã tạo lớp ${code} — Mã mời: ${data.course?.join_code || ""}`, "success", 3600);
      await loadDriveCourses(false);
    } catch (err) {
      showToast(err.message || "Lỗi tạo lớp học.", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  // Join Classroom Drive course by join_code from Left Drawer (Student)
  document.getElementById("btn-sb-join-class")?.addEventListener("click", async () => {
    const codeInput = document.getElementById("sb-join-code-input");
    const joinCode = (codeInput?.value || "").trim().toUpperCase();
    if (joinCode.length < 4) {
      showToast("Vui lòng nhập mã mời lớp hợp lệ (VD: VT-23D5).", "warning");
      return;
    }
    const btn = document.getElementById("btn-sb-join-class");
    if (btn) btn.disabled = true;
    try {
      const res = await fetch(`${API_BASE}/api/v1/courses/join`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify({ join_code: joinCode }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Không thể tham gia lớp học.");
      if (codeInput) codeInput.value = "";
      showToast(data.message || "Đã tham gia lớp học thành công!", "success", 3200);
      await loadDriveCourses(false);
    } catch (err) {
      showToast(err.message || "Lỗi tham gia lớp.", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  // Default Preset Selector (đồng bộ thể loại kiểm tra AI với thanh trượt & bộ lọc cá nhân)
  const sbDefaultPresetSelect = document.getElementById("sb-default-preset-select");
  sbDefaultPresetSelect?.addEventListener("change", () => {
    const presetKey = sbDefaultPresetSelect.value;
    if (!presetKey || presetKey === "custom") return;
    const meta = getPresetMeta(presetKey);
    const pct = getPresetPct(presetKey, 50);
    const rangeEl = document.getElementById("sb-pref-threshold-range");
    const valEl = document.getElementById("sb-pref-threshold-val");
    if (rangeEl) rangeEl.value = String(pct);
    if (valEl) valEl.textContent = `${pct}%`;
    if (meta) {
      const sbQ = document.getElementById("sb-pref-filter-quotes");
      const sbR = document.getElementById("sb-pref-filter-refs");
      if (sbQ) sbQ.checked = Boolean(meta.recommended_filter_quotes);
      if (sbR) sbR.checked = Boolean(meta.recommended_filter_references);
    }
    updateDrawerPresetDesc(presetKey, pct);
    applyPresetOnMainWorkspace(presetKey, { applyRecommendedFilters: true });
  });

  // Đồng bộ gợi ý bộ lọc khi đổi thể loại ở Chấm .ZIP và Tạo đợt nộp bài
  batchPresetSelect?.addEventListener("change", () => {
    const meta = getPresetMeta(batchPresetSelect.value);
    if (!meta) return;
    if (batchFilterQuotes) batchFilterQuotes.checked = Boolean(meta.recommended_filter_quotes);
    if (batchFilterReferences) batchFilterReferences.checked = Boolean(meta.recommended_filter_references);
  });
  document.getElementById("drive-input-assign-preset")?.addEventListener("change", (e) => {
    const meta = getPresetMeta(e.target.value);
    if (!meta) return;
    const qEl = document.getElementById("drive-input-assign-quotes");
    const rEl = document.getElementById("drive-input-assign-refs");
    if (qEl) qEl.checked = Boolean(meta.recommended_filter_quotes);
    if (rEl) rEl.checked = Boolean(meta.recommended_filter_references);
  });

  // Khởi tạo toàn bộ bảng Cấu hình Cá nhân hoá, Lớp học phần & Đánh giá 2 vai trò (Đợt 1)
  initPersonalizationAndRolePanels();

  // Quick tools actions
  document.getElementById("btn-sb-goto-verify")?.addEventListener("click", () => {
    closeAcademicDrawer();
    btnOpenVerify?.click();
  });
  document.getElementById("btn-sb-goto-action")?.addEventListener("click", () => {
    closeAcademicDrawer();
    if (currentUser) {
      document.querySelector('[data-tab="tab-classroom"]')?.click();
      applyClassroomSubMode("drive");
    } else {
      document.querySelector('[data-tab="tab-inspect"]')?.click();
      fileInput?.click();
    }
  });

  // Nút quay lại Đợt nộp bài khi xem XAI từ Classroom Drive
  document.getElementById("btn-inspect-return-drive")?.addEventListener("click", () => {
    const ctx = window._inspectDriveReturnContext;
    setInspectDriveReturnBanner(null);
    document.querySelector('[data-tab="tab-classroom"]')?.click();
    applyClassroomSubMode("drive");
    if (ctx && ctx.assignmentId) {
      openDriveAssignment(ctx.assignmentId);
    }
  });

  document.getElementById("btn-sb-refresh-recent")?.addEventListener("click", loadSidebarRecentScans);
  document.getElementById("btn-sb-view-all-history")?.addEventListener("click", () => {
    closeAcademicDrawer();
    document.querySelector('[data-tab="tab-history"]')?.click();
  });

  // Chỉ gọi đồng bộ lần đầu khi chưa đăng nhập (nếu đã đăng nhập, initAuth đã gọi sẵn)
  if (!currentUser) {
    syncAcademicSidebar();
  }
}


// ==============================================================================
// 10. EDITORIAL FAQ ACCORDION
// ==============================================================================

function initLandingShowcase() {
  const faqList = document.getElementById("vt-faq-list");
  if (!faqList) return;
  faqList.querySelectorAll(".vt-faq-q").forEach((btn) => {
    btn.addEventListener("click", () => {
      const item = btn.closest(".vt-faq-item");
      if (!item) return;
      const willOpen = !item.classList.contains("open");
      faqList.querySelectorAll(".vt-faq-item").forEach((other) => {
        other.classList.remove("open");
        other.querySelector(".vt-faq-q")?.setAttribute("aria-expanded", "false");
      });
      if (willOpen) {
        item.classList.add("open");
        btn.setAttribute("aria-expanded", "true");
      }
    });
  });
}

// ==============================================================================
// 11. CÁ NHÂN HOÁ SÂU, LỚP HỌC PHẦN & ĐÁNH GIÁ THÍCH ỨNG 2 VAI TRÒ (ĐỢT 1)
// ==============================================================================

const DEFAULT_GUEST_PREFS = {
  default_threshold: 0.5,
  default_filter_quotes: false,
  default_filter_references: true,
  default_language: "auto",
  domain_whitelist: [],
  theme: "system",
  reading_font_size: "standard",
  default_result_view: "sentences",
  quick_comment_templates: [
    "Bài làm đạt yêu cầu học thuật, lập luận rõ ràng và văn phong tự nhiên.",
    "Đề nghị tự viết lại các đoạn được đánh dấu đỏ bằng diễn đạt cá nhân kèm dẫn chứng cụ thể.",
    "Mời sinh viên trao đổi trực tiếp với giảng viên để giải trình quy trình thực hiện và nguồn tài liệu.",
    "Cần bổ sung trích dẫn nguồn chuẩn xác và kiểm tra lại mục Tài liệu tham khảo.",
  ],
};

let classSummariesCache = {};
let draftDomainWhitelist = [];
let activeReviewStatus = "";
let _personalizationBound = false;

function getEffectivePreferences() {
  if (currentUser && currentUser.preferences && typeof currentUser.preferences === "object") {
    return { ...DEFAULT_GUEST_PREFS, ...currentUser.preferences };
  }
  try {
    const raw = localStorage.getItem("veritext_guest_prefs");
    if (raw) {
      const parsed = JSON.parse(raw);
      if (parsed && typeof parsed === "object") {
        return { ...DEFAULT_GUEST_PREFS, ...parsed };
      }
    }
  } catch (e) {}
  return { ...DEFAULT_GUEST_PREFS };
}

function applyReadingFontSize(size) {
  const clean = size === "large" ? "large" : "standard";
  document.documentElement.setAttribute("data-reading-size", clean);
  document.querySelectorAll("#sb-pref-font-group .drawer-seg-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.fontSize === clean);
  });
}

function syncPersonalizationUI() {
  const prefs = getEffectivePreferences();
  const threshPct = Math.round(Math.max(10, Math.min(90, (Number(prefs.default_threshold) || 0.5) * 100)));

  // 1. Áp dụng lên khu vực quét chính
  const matchedPreset = findPresetByPct(threshPct);
  if (thresholdRange && thresholdVal) {
    thresholdRange.value = String(threshPct);
    thresholdVal.textContent = `${threshPct}%`;
  }
  currentStrictnessPreset = matchedPreset;
  if (scanPresetSelect) {
    const customOpt = scanPresetSelect.querySelector('option[value="custom"]');
    if (matchedPreset) {
      scanPresetSelect.value = matchedPreset;
      if (customOpt) customOpt.hidden = true;
    } else {
      if (customOpt) {
        customOpt.textContent = `Tùy chỉnh ngưỡng (${threshPct}%)`;
        customOpt.hidden = false;
      }
      scanPresetSelect.value = "custom";
    }
  }
  updateScanPresetHint(matchedPreset, threshPct);

  if (chkFilterQuotes) chkFilterQuotes.checked = Boolean(prefs.default_filter_quotes);
  if (chkFilterReferences) chkFilterReferences.checked = Boolean(prefs.default_filter_references);
  const scanLangSel = document.getElementById("scan-lang-select");
  if (scanLangSel && ["auto", "vi", "en"].includes(prefs.default_language)) {
    scanLangSel.value = prefs.default_language;
  }

  // 2. Cỡ chữ đọc bài
  applyReadingFontSize(prefs.reading_font_size);

  // 3. Đồng bộ lên ngăn Tiện ích (Left Drawer)
  const sbRange = document.getElementById("sb-pref-threshold-range");
  const sbVal = document.getElementById("sb-pref-threshold-val");
  const sbPresetSel = document.getElementById("sb-default-preset-select");
  if (sbRange) sbRange.value = String(threshPct);
  if (sbVal) sbVal.textContent = `${threshPct}%`;
  if (sbPresetSel) {
    const cOpt = sbPresetSel.querySelector('option[value="custom"]');
    if (matchedPreset) {
      sbPresetSel.value = matchedPreset;
      if (cOpt) cOpt.hidden = true;
    } else {
      if (cOpt) {
        cOpt.textContent = `Ngưỡng tùy chỉnh (${threshPct}%)`;
        cOpt.hidden = false;
      }
      sbPresetSel.value = "custom";
    }
  }
  updateDrawerPresetDesc(matchedPreset, threshPct);

  const sbQuotes = document.getElementById("sb-pref-filter-quotes");
  const sbRefs = document.getElementById("sb-pref-filter-refs");
  const sbLang = document.getElementById("sb-pref-language");
  if (sbQuotes) sbQuotes.checked = Boolean(prefs.default_filter_quotes);
  if (sbRefs) sbRefs.checked = Boolean(prefs.default_filter_references);
  if (sbLang) sbLang.value = prefs.default_language || "auto";

  draftDomainWhitelist = Array.isArray(prefs.domain_whitelist) ? [...prefs.domain_whitelist] : [];
  renderDomainWhitelistChips();
  syncClassSelectors();
}

function renderDomainWhitelistChips() {
  const wrap = document.getElementById("sb-whitelist-chips");
  const countEl = document.getElementById("sb-whitelist-count");
  if (countEl) countEl.textContent = String(draftDomainWhitelist.length);
  if (!wrap) return;

  wrap.innerHTML = "";
  if (draftDomainWhitelist.length === 0) {
    wrap.innerHTML = `<span style="font-size: 11.5px; color: var(--text-muted);">Chưa có thuật ngữ miễn trừ nào.</span>`;
    return;
  }

  draftDomainWhitelist.forEach((term, idx) => {
    const chip = document.createElement("span");
    chip.className = "whitelist-chip";
    chip.innerHTML = `<span>${escapeHtml(term)}</span><button type="button" class="whitelist-chip-del" data-wl-idx="${idx}" title="Xóa thuật ngữ">&times;</button>`;
    wrap.appendChild(chip);
  });

  wrap.querySelectorAll(".whitelist-chip-del").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.wlIdx);
      draftDomainWhitelist.splice(idx, 1);
      renderDomainWhitelistChips();
    });
  });
}

async function saveUserPreferencesPatch(patch, successMsg = "Đã lưu cấu hình cá nhân hoá!") {
  if (!currentUser) {
    const nextGuest = { ...getEffectivePreferences(), ...patch };
    try {
      localStorage.setItem("veritext_guest_prefs", JSON.stringify(nextGuest));
    } catch (e) {}
    syncPersonalizationUI();
    showToast(`${successMsg} (Lưu cục bộ trên trình duyệt — đăng nhập để đồng bộ SQL Server)`, "info", 3200);
    return true;
  }

  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/preferences`, {
      method: "PUT",
      headers: { "Content-Type": "application/json", ...getAuthHeaders() },
      body: JSON.stringify(patch),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || "Không thể lưu cấu hình cá nhân.");
    }
    if (data.user) {
      currentUser = data.user;
      localStorage.setItem("veritext_user", JSON.stringify(currentUser));
    }
    syncPersonalizationUI();
    showToast(successMsg, "success", 2800);
    return true;
  } catch (err) {
    showToast(err.message || "Lỗi lưu cấu hình cá nhân.", "error", 3600);
    return false;
  }
}

let _classSummaryPromise = null;
async function loadClassSummariesAndSync() {
  if (!currentUser) {
    classSummariesCache = {};
    renderSidebarClasses();
    syncClassSelectors();
    return;
  }
  if (_classSummaryPromise) return _classSummaryPromise;
  _classSummaryPromise = (async () => {
    try {
      const res = await fetch(`${API_BASE}/api/v1/classes/summary`, {
        headers: getAuthHeaders(),
      });
      if (res.ok) {
        const data = await res.json();
        classSummariesCache = data.classes || {};
        renderSidebarClasses();
        syncClassSelectors();
      }
    } catch (e) {
    } finally {
      _classSummaryPromise = null;
    }
  })();
  return _classSummaryPromise;
}

function syncClassSelectors() {
  const classes = getUnifiedCoursesList();
  const summaryCodes = Object.keys(classSummariesCache || {});

  // 1. Dropdown chọn lớp ở khung quét chính
  const scanSel = document.getElementById("scan-class-select");
  if (scanSel) {
    const prevVal = scanSel.value;
    scanSel.innerHTML = `<option value="">Không gắn lớp</option>`;
    classes.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.code;
      opt.textContent = `${c.code} — ${c.name}`;
      scanSel.appendChild(opt);
    });
    if (classes.length > 0) {
      scanSel.classList.remove("hidden");
      if (prevVal && classes.some((c) => c.code === prevVal)) scanSel.value = prevVal;
    } else {
      scanSel.classList.add("hidden");
    }
  }

  // 2. Dropdown chọn lớp ở khung Chấm lớp .ZIP
  const batchSel = document.getElementById("batch-class-select");
  if (batchSel) {
    const prevVal = batchSel.value;
    batchSel.innerHTML = `<option value="">Không gắn lớp</option>`;
    classes.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c.code;
      opt.textContent = `${c.code} — ${c.name}`;
      batchSel.appendChild(opt);
    });
    if (prevVal && classes.some((c) => c.code === prevVal)) batchSel.value = prevVal;
  }

  // 3. Dropdown lọc lớp trong Lịch Sử & Thống Kê
  const histSel = document.getElementById("hist-filter-class");
  if (histSel) {
    const prevVal = histSel.value;
    const allCodes = [];
    const seen = new Set();
    classes.forEach((c) => {
      if (c.code && !seen.has(c.code)) {
        seen.add(c.code);
        allCodes.push({ code: c.code, label: `${c.code} (${c.name})` });
      }
    });
    summaryCodes.forEach((code) => {
      if (code && !seen.has(code)) {
        seen.add(code);
        allCodes.push({ code, label: code });
      }
    });
    histSel.innerHTML = `<option value="">Mọi lớp học</option>`;
    allCodes.forEach((item) => {
      const opt = document.createElement("option");
      opt.value = item.code;
      opt.textContent = item.label;
      histSel.appendChild(opt);
    });
    if (prevVal && seen.has(prevVal)) histSel.value = prevVal;
  }
}

const REVIEW_STATUS_META = {
  approved: { label: "Đạt yêu cầu", cls: "status-approved", dot: "ui-dot-green" },
  revise: { label: "Cần chỉnh sửa lại", cls: "status-revise", dot: "ui-dot-amber" },
  interview: { label: "Yêu cầu giải trình", cls: "status-interview", dot: "ui-dot-red" },
};

function renderRoleEvaluationPanels(data) {
  const teacherCard = document.getElementById("teacher-review-card");
  const studentCard = document.getElementById("student-coach-card");
  const quickSubmitBtn = document.getElementById("btn-submit-scan-to-drive");
  if (quickSubmitBtn) {
    const canQuickSubmit = Boolean(
      currentUser &&
      currentUser.role === "student" &&
      currentScanId &&
      !(data && data.guest_mode)
    );
    quickSubmitBtn.classList.toggle("hidden", !canQuickSubmit);
  }
  if (!teacherCard || !studentCard) return;

  if (!currentUser || Boolean(data && data.guest_mode) || !currentScanId) {
    teacherCard.classList.add("hidden");
    studentCard.classList.add("hidden");
    return;
  }

  const isTeacher = Boolean(currentUser && (currentUser.role === "teacher" || currentUser.role === "admin"));
  const reviewStatus = (data && data.review_status) || "";
  const teacherNote = (data && data.teacher_note) || "";
  const classCode = (data && data.class_code) || "";

  if (isTeacher) {
    teacherCard.classList.remove("hidden");
    studentCard.classList.add("hidden");

    activeReviewStatus = reviewStatus;
    document.querySelectorAll("#teacher-review-status-group .review-status-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.reviewStatus === activeReviewStatus);
    });

    const noteEl = document.getElementById("teacher-note-input");
    if (noteEl) noteEl.value = teacherNote;

    const classTag = document.getElementById("teacher-review-class-tag");
    if (classTag) {
      if (classCode) {
        classTag.textContent = `Lớp: ${classCode}`;
        classTag.classList.remove("hidden");
      } else {
        classTag.classList.add("hidden");
      }
    }

    const savedBadge = document.getElementById("teacher-review-saved-badge");
    if (savedBadge) {
      if (reviewStatus && REVIEW_STATUS_META[reviewStatus]) {
        const m = REVIEW_STATUS_META[reviewStatus];
        savedBadge.className = `review-status-pill ${m.cls}`;
        savedBadge.innerHTML = `<span class="ui-dot ${m.dot}"></span>${escapeHtml(m.label)}`;
        savedBadge.classList.remove("hidden");
      } else {
        savedBadge.classList.add("hidden");
      }
    }

    const metaEl = document.getElementById("teacher-review-meta");
    if (metaEl) {
      metaEl.textContent = data && data.reviewed_at
        ? `Cập nhật lần cuối bởi ${data.reviewed_by || "Giảng viên"} lúc ${data.reviewed_at}.`
        : "Lời phê được lưu vào SQL Server và in thẳng vào Biên bản PDF khi xuất.";
    }

    renderTeacherQuickTemplates();
  } else {
    teacherCard.classList.add("hidden");
    studentCard.classList.remove("hidden");

    // Nếu giảng viên đã phê duyệt/nhận xét bài này -> hiện khung đọc nhận xét
    const fbBox = document.getElementById("student-teacher-feedback-box");
    const fbStatus = document.getElementById("student-feedback-status");
    const fbNote = document.getElementById("student-feedback-note");
    const fbMeta = document.getElementById("student-feedback-meta");
    if (fbBox) {
      if (reviewStatus || teacherNote) {
        fbBox.classList.remove("hidden");
        const m = REVIEW_STATUS_META[reviewStatus];
        if (fbStatus) {
          if (m) {
            fbStatus.className = `review-status-pill ${m.cls}`;
            fbStatus.innerHTML = `<span class="ui-dot ${m.dot}"></span>${escapeHtml(m.label)}`;
          } else {
            fbStatus.className = "review-status-pill";
            fbStatus.textContent = "Đã nhận xét";
          }
        }
        if (fbNote) fbNote.textContent = teacherNote || "Giảng viên đã cập nhật trạng thái đánh giá cho bài nộp này.";
        if (fbMeta) {
          const parts = [data.reviewed_by, data.reviewed_by_org, data.reviewed_at].filter(Boolean);
          fbMeta.textContent = parts.join(" · ");
        }
      } else {
        fbBox.classList.add("hidden");
      }
    }

    // Hiển thị Gợi ý Tự rà soát & Cải thiện Diễn đạt (Self-Check Coach)
    const coachList = document.getElementById("student-coach-list");
    if (coachList) {
      const tips = Array.isArray(data && data.self_check_tips) ? data.self_check_tips : [];
      coachList.innerHTML = "";
      if (tips.length === 0) {
        coachList.innerHTML = `<div class="student-coach-item"><span class="ui-dot ui-dot-green"></span><div class="student-coach-content"><span class="student-coach-title">Chưa có gợi ý bổ sung</span><span class="student-coach-detail">Thực hiện kiểm tra văn bản để nhận nhận xét cải thiện diễn đạt theo từng chỉ số.</span></div></div>`;
      } else {
        const dotMap = { high: "ui-dot-red", medium: "ui-dot-amber", low: "ui-dot-amber", ok: "ui-dot-green" };
        tips.forEach((tip) => {
          const item = document.createElement("div");
          item.className = "student-coach-item";
          const dotCls = dotMap[tip.severity] || "ui-dot-amber";
          item.innerHTML = `
            <span class="ui-dot ${dotCls}"></span>
            <div class="student-coach-content">
              <span class="student-coach-title">${escapeHtml(tip.category || "Gợi ý")}</span>
              <span class="student-coach-detail">${escapeHtml(tip.detail || "")}</span>
            </div>
          `;
          coachList.appendChild(item);
        });
      }
    }
  }
}

function renderTeacherQuickTemplates() {
  const wrap = document.getElementById("teacher-quick-templates");
  if (!wrap) return;
  const prefs = getEffectivePreferences();
  const templates = Array.isArray(prefs.quick_comment_templates) ? prefs.quick_comment_templates : [];

  wrap.innerHTML = "";
  if (templates.length === 0) {
    wrap.innerHTML = `<span style="font-size: 12px; color: var(--text-muted);">Chưa có mẫu lời phê cá nhân. Bấm "+ Thêm mẫu mới" để tạo.</span>`;
    return;
  }

  templates.forEach((tpl, idx) => {
    const chip = document.createElement("div");
    chip.className = "tpl-chip-item";
    const shortTxt = tpl.length > 68 ? tpl.slice(0, 68) + "…" : tpl;
    chip.innerHTML = `
      <button type="button" class="tpl-chip-apply" data-tpl-idx="${idx}" title="${escapeHtml(tpl)}">${escapeHtml(shortTxt)}</button>
      <button type="button" class="tpl-chip-del" data-tpl-del="${idx}" title="Xóa mẫu lời phê">&times;</button>
    `;
    wrap.appendChild(chip);
  });

  wrap.querySelectorAll(".tpl-chip-apply").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.tplIdx);
      const text = templates[idx];
      const noteEl = document.getElementById("teacher-note-input");
      if (noteEl && text) {
        const cur = noteEl.value.trim();
        noteEl.value = cur ? `${cur}\n${text}` : text;
        noteEl.focus();
      }
    });
  });

  wrap.querySelectorAll(".tpl-chip-del").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const idx = Number(btn.dataset.tplDel);
      const next = [...templates];
      next.splice(idx, 1);
      await saveUserPreferencesPatch({ quick_comment_templates: next }, "Đã xóa mẫu lời phê.");
      renderTeacherQuickTemplates();
    });
  });
}

function initPersonalizationAndRolePanels() {
  if (_personalizationBound) return;
  _personalizationBound = true;

  // 1. Thanh trượt ngưỡng mặc định trong ngăn Tiện ích
  const sbRange = document.getElementById("sb-pref-threshold-range");
  const sbVal = document.getElementById("sb-pref-threshold-val");
  sbRange?.addEventListener("input", () => {
    const pct = Number(sbRange.value || 50);
    if (sbVal) sbVal.textContent = `${pct}%`;
    const matched = findPresetByPct(pct);
    const sbPresetSel = document.getElementById("sb-default-preset-select");
    if (sbPresetSel) {
      const cOpt = sbPresetSel.querySelector('option[value="custom"]');
      if (matched) {
        sbPresetSel.value = matched;
        if (cOpt) cOpt.hidden = true;
      } else {
        if (cOpt) {
          cOpt.textContent = `Ngưỡng tùy chỉnh (${pct}%)`;
          cOpt.hidden = false;
        }
        sbPresetSel.value = "custom";
      }
    }
    updateDrawerPresetDesc(matched, pct);
  });

  // 2. Nút chuyển đổi cỡ chữ đọc bài (áp dụng tức thì)
  document.querySelectorAll("#sb-pref-font-group .drawer-seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      applyReadingFontSize(btn.dataset.fontSize || "standard");
    });
  });

  // 3. Thêm thuật ngữ vào Từ điển miễn trừ (Domain Whitelist)
  const addWhitelistTerm = () => {
    if (!currentUser) {
      showToast("Đăng nhập để lưu Từ điển thuật ngữ miễn trừ vào tài khoản.", "warning", 3200);
      closeAcademicDrawer();
      showAuthModal("login");
      return;
    }
    const inp = document.getElementById("sb-whitelist-input");
    const raw = (inp?.value || "").trim();
    if (!raw || raw.length < 2) return;
    if (!draftDomainWhitelist.some((w) => w.toLowerCase() === raw.toLowerCase())) {
      draftDomainWhitelist.push(raw.slice(0, 80));
      renderDomainWhitelistChips();
    }
    if (inp) inp.value = "";
  };
  document.getElementById("btn-sb-add-whitelist")?.addEventListener("click", addWhitelistTerm);
  document.getElementById("sb-whitelist-input")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      addWhitelistTerm();
    }
  });

  // 4. Lưu toàn bộ cấu hình cá nhân hoá lên SQL Server
  document.getElementById("btn-sb-save-prefs")?.addEventListener("click", async () => {
    if (!currentUser) {
      showToast("Đăng nhập để lưu cấu hình cá nhân hoá lên SQL Server.", "warning", 3200);
      closeAcademicDrawer();
      showAuthModal("login");
      return;
    }
    const btn = document.getElementById("btn-sb-save-prefs");
    if (btn) btn.disabled = true;
    const pct = Number(document.getElementById("sb-pref-threshold-range")?.value || 50);
    const selPreset = document.getElementById("sb-default-preset-select")?.value;
    const activeFontBtn = document.querySelector("#sb-pref-font-group .drawer-seg-btn.active");
    const patch = {
      default_threshold: Math.round(pct) / 100,
      default_filter_quotes: Boolean(document.getElementById("sb-pref-filter-quotes")?.checked),
      default_filter_references: Boolean(document.getElementById("sb-pref-filter-refs")?.checked),
      default_language: document.getElementById("sb-pref-language")?.value || "auto",
      reading_font_size: activeFontBtn?.dataset.fontSize || "standard",
      domain_whitelist: [...draftDomainWhitelist],
    };
    if (selPreset && selPreset !== "custom") {
      patch.default_preset = selPreset;
    }
    await saveUserPreferencesPatch(patch, "Đã lưu cấu hình cá nhân hoá thành công!");
    if (btn) btn.disabled = false;
  });

  // 5. Khi chọn lớp ở khung nhập chính -> tự áp dụng ngưỡng của lớp đó
  document.getElementById("scan-class-select")?.addEventListener("change", (e) => {
    const code = e.target.value;
    if (!code) return;
    const cls = (currentUser?.managed_classes || []).find((c) => c.code === code);
    if (cls && cls.preset) {
      applyPresetOnMainWorkspace(cls.preset, { applyRecommendedFilters: true });
      showToast(`Đã áp dụng cấu hình lớp ${cls.code} (${getPresetFullLabel(cls.preset)}).`, "info", 2400);
    }
  });

  // 6. Khi chọn lớp ở khung Chấm bài lớp học (.ZIP) -> tự điền tên đợt & ngưỡng lớp (ưu tiên nguồn duy nhất /courses)
  document.getElementById("batch-class-select")?.addEventListener("change", (e) => {
    const code = e.target.value;
    if (!code) return;
    const unified = typeof getUnifiedCoursesList === "function" ? getUnifiedCoursesList() : (currentUser?.managed_classes || []);
    const cls = unified.find((c) => c.code === code) || (currentUser?.managed_classes || []).find((c) => c.code === code);
    if (cls) {
      if (batchNameInput) batchNameInput.value = `${cls.code} - ${cls.name}`;
      if (batchPresetSelect && cls.preset) batchPresetSelect.value = cls.preset;
    }
  });

  // 7. Thanh chọn trạng thái duyệt của Giảng viên
  document.querySelectorAll("#teacher-review-status-group .review-status-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const nextStatus = btn.dataset.reviewStatus || "";
      activeReviewStatus = activeReviewStatus === nextStatus ? "" : nextStatus;
      document.querySelectorAll("#teacher-review-status-group .review-status-btn").forEach((b) => {
        b.classList.toggle("active", b.dataset.reviewStatus === activeReviewStatus);
      });
    });
  });

  // 8. Thêm mẫu lời phê cá nhân của Giảng viên
  document.getElementById("btn-toggle-add-tpl")?.addEventListener("click", () => {
    const row = document.getElementById("teacher-add-tpl-row");
    row?.classList.toggle("hidden");
    if (row && !row.classList.contains("hidden")) {
      document.getElementById("teacher-new-tpl-input")?.focus();
    }
  });

  document.getElementById("btn-save-new-tpl")?.addEventListener("click", async () => {
    const inp = document.getElementById("teacher-new-tpl-input");
    const txt = (inp?.value || "").trim();
    if (txt.length < 3) {
      showToast("Mẫu lời phê cần ít nhất 3 ký tự.", "warning");
      return;
    }
    const curTpls = [...(getEffectivePreferences().quick_comment_templates || [])];
    curTpls.unshift(txt.slice(0, 280));
    const ok = await saveUserPreferencesPatch({ quick_comment_templates: curTpls.slice(0, 12) }, "Đã lưu mẫu lời phê cá nhân!");
    if (ok) {
      if (inp) inp.value = "";
      document.getElementById("teacher-add-tpl-row")?.classList.add("hidden");
      renderTeacherQuickTemplates();
    }
  });

  // 9. Lưu đánh giá & lời phê Giảng viên lên SQL Server (đồng bộ PDF QR)
  document.getElementById("btn-save-teacher-review")?.addEventListener("click", async () => {
    if (!currentScanId) {
      showToast("Chưa có lượt quét nào được chọn để lưu đánh giá.", "warning");
      return;
    }
    const saveBtn = document.getElementById("btn-save-teacher-review");
    if (saveBtn) saveBtn.disabled = true;
    const noteText = (document.getElementById("teacher-note-input")?.value || "").trim();
    const scanClassCode = (document.getElementById("scan-class-select")?.value || "").trim();

    try {
      const res = await fetch(`${API_BASE}/api/v1/history/${currentScanId}/review`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify({
          review_status: activeReviewStatus,
          teacher_note: noteText,
          class_code: scanClassCode || undefined,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(extractApiError(data, "Không thể lưu đánh giá giảng viên."));
      }
      if (lastRenderedResult && data.review) {
        lastRenderedResult.review_status = data.review.review_status;
        lastRenderedResult.teacher_note = data.review.teacher_note;
        lastRenderedResult.reviewed_by = data.review.reviewed_by;
        lastRenderedResult.reviewed_by_org = data.review.reviewed_by_org;
        lastRenderedResult.reviewed_at = data.review.reviewed_at;
        if (data.review.class_code) lastRenderedResult.class_code = data.review.class_code;
        renderRoleEvaluationPanels(lastRenderedResult);
      }
      loadHistoryAndStats();
      loadClassSummariesAndSync();
      if (typeof loadNotificationsSummary === "function") loadNotificationsSummary();
      if (_driveActiveAssignment?.id) {
        fetch(`${API_BASE}/api/v1/assignments/${_driveActiveAssignment.id}`, { headers: getAuthHeaders() })
          .then((r) => (r.ok ? r.json() : null))
          .then((updatedAssign) => {
            if (updatedAssign) {
              _driveActiveAssignment = updatedAssign;
              renderDriveAssignmentDetail(updatedAssign);
            }
          })
          .catch(() => {});
      }
      showToast("Đã lưu đánh giá & đồng bộ 2 chiều với Đợt nộp bài + PDF QR!", "success", 3400);
    } catch (err) {
      showToast(err.message || "Lỗi lưu đánh giá.", "error", 3600);
    } finally {
      if (saveBtn) saveBtn.disabled = false;
    }
  });

  // Áp dụng cấu hình cá nhân ngay khi khởi tạo & khởi tạo Đợt 2 (So sánh 2 bản) + Đợt 4 (Ctrl + K)
  syncPersonalizationUI();
  initVersionCompareModal();
  initCommandPalette();
}


// ==============================================================================
// 12. ĐỢT 2: BẢN ĐỒ CHƯƠNG/MỤC, ĐỌC HIỂU & SO SÁNH 2 PHIÊN BẢN BÀI VIẾT
// ==============================================================================

function renderReadabilityAndSections(data) {
  // 1. Dải chỉ số phụ trợ Đọc hiểu & Trích dẫn học thuật
  const readStrip = document.getElementById("readability-metrics-strip");
  const secCard = document.getElementById("section-breakdown-card");
  const secList = document.getElementById("section-breakdown-list");
  if (!currentUser || Boolean(data && data.guest_mode)) {
    if (readStrip) readStrip.classList.add("hidden");
    if (secCard) secCard.classList.add("hidden");
    if (secList) secList.innerHTML = "";
    return;
  }
  const readRep = data && data.readability_report;
  if (readStrip) {
    if (readRep && typeof readRep === "object") {
      readStrip.classList.remove("hidden");
      const timeEl = document.getElementById("read-time-val");
      const avgEl = document.getElementById("read-avg-sent-val");
      const citeEl = document.getElementById("read-citations-val");
      const riskEl = document.getElementById("read-high-risk-val");
      if (timeEl) timeEl.textContent = readRep.reading_time_label || "--";
      if (avgEl) avgEl.textContent = `${readRep.avg_sentence_words || 0} từ/câu`;
      if (citeEl) citeEl.textContent = `${readRep.citation_count || 0} trích dẫn`;
      if (riskEl) {
        riskEl.textContent = `${readRep.high_risk_sentence_count || 0}/${readRep.sentence_count || 0} (${readRep.high_risk_sentence_pct || 0}%)`;
      }

      const citeWrap = document.getElementById("readability-citations-wrap");
      const citeRow = document.getElementById("readability-citations-row");
      const samples = Array.isArray(readRep.citation_samples) ? readRep.citation_samples : [];
      if (citeWrap && citeRow) {
        if (samples.length > 0) {
          citeWrap.classList.remove("hidden");
          citeRow.innerHTML = "";
          samples.forEach((c) => {
            const chip = document.createElement("span");
            chip.className = "citation-chip";
            chip.textContent = c;
            citeRow.appendChild(chip);
          });
        } else {
          citeWrap.classList.add("hidden");
          citeRow.innerHTML = "";
        }
      }
    } else {
      readStrip.classList.add("hidden");
    }
  }

  // 2. Bản đồ Tỷ lệ AI theo từng Chương / Mục
  const secCount = document.getElementById("section-breakdown-count");
  const sections = Array.isArray(data && data.section_breakdown) ? data.section_breakdown : [];

  if (secCard && secList) {
    if (sections.length >= 2) {
      secCard.classList.remove("hidden");
      if (secCount) secCount.textContent = `${sections.length} mục`;
      secList.innerHTML = "";
      sections.forEach((sec) => {
        const risk = ["high", "moderate", "safe"].includes(sec.risk_level) ? sec.risk_level : "safe";
        const dotCls = risk === "high" ? "ui-dot-red" : risk === "moderate" ? "ui-dot-amber" : "ui-dot-green";
        const pctNum = Math.max(2, Math.min(100, Math.round((Number(sec.ai_probability) || 0) * 100)));
        const row = document.createElement("div");
        row.className = "section-row-item";
        row.innerHTML = `
          <div class="section-row-top">
            <div class="section-row-title">
              <span class="ui-dot ${dotCls}"></span>
              <span title="${escapeHtml(sec.heading)}">${escapeHtml(sec.heading)}</span>
            </div>
            <div class="section-row-meta">
              <span>${Number(sec.sentence_count || 0)} câu · ${Number(sec.word_count || 0)} từ</span>
              <span class="section-row-pct risk-${risk}">${escapeHtml(sec.ai_percentage || "0.0%")} AI</span>
            </div>
          </div>
          <div class="section-bar-track">
            <div class="section-bar-fill risk-${risk}" style="width: ${pctNum}%;"></div>
          </div>
        `;
        secList.appendChild(row);
      });
    } else {
      secCard.classList.add("hidden");
      secList.innerHTML = "";
    }
  }
}

let compareActiveMode = "history";
let compareLastData = null;
let compareActiveFilter = "all";
let _compareModalBound = false;

function initVersionCompareModal() {
  if (_compareModalBound) return;
  _compareModalBound = true;

  const modal = document.getElementById("compare-modal");
  const btnClose = document.getElementById("btn-close-compare-modal");
  const tabHist = document.getElementById("tab-compare-history");
  const tabText = document.getElementById("tab-compare-text");
  const paneHist = document.getElementById("compare-pane-history");
  const paneText = document.getElementById("compare-pane-text");
  const alertEl = document.getElementById("compare-alert");
  const resultArea = document.getElementById("compare-result-area");

  const showCmpAlert = (msg) => {
    if (!alertEl) return;
    alertEl.textContent = msg;
    alertEl.className = "auth-alert auth-alert-error";
    alertEl.classList.remove("hidden");
  };
  const clearCmpAlert = () => {
    if (!alertEl) return;
    alertEl.classList.add("hidden");
    alertEl.textContent = "";
  };

  const switchCompareMode = (mode) => {
    compareActiveMode = mode === "text" ? "text" : "history";
    tabHist?.classList.toggle("active", compareActiveMode === "history");
    tabText?.classList.toggle("active", compareActiveMode === "text");
    paneHist?.classList.toggle("hidden", compareActiveMode !== "history");
    paneText?.classList.toggle("hidden", compareActiveMode !== "text");
    clearCmpAlert();
  };

  const populateCompareHistorySelects = async () => {
    const oldSel = document.getElementById("compare-old-scan");
    const newSel = document.getElementById("compare-new-scan");
    if (!oldSel || !newSel) return;

    oldSel.innerHTML = `<option value="">Đang tải lịch sử...</option>`;
    newSel.innerHTML = `<option value="">Đang tải lịch sử...</option>`;

    try {
      const res = await fetch(`${API_BASE}/api/v1/history?limit=40`, { headers: getAuthHeaders() });
      const data = await res.json();
      const items = (res.ok && Array.isArray(data.history)) ? data.history : [];
      if (items.length === 0) {
        oldSel.innerHTML = `<option value="">Chưa có lượt quét nào trong lịch sử</option>`;
        newSel.innerHTML = `<option value="">Chưa có lượt quét nào trong lịch sử</option>`;
        return;
      }

      const buildOptions = (sel, defaultIdx) => {
        sel.innerHTML = "";
        items.forEach((it, idx) => {
          const opt = document.createElement("option");
          opt.value = String(it.id);
          const aiPct = ((Number(it.ai_probability) || 0) * 100).toFixed(1);
          const shortTitle = String(it.title || "Văn bản").slice(0, 42);
          opt.textContent = `#${it.id} · ${shortTitle} (${aiPct}% AI · ${it.word_count} từ)`;
          if (idx === defaultIdx) opt.selected = true;
          sel.appendChild(opt);
        });
      };

      // Mặc định chọn bản cũ hơn (index 1) làm Bản cũ, bản mới nhất (index 0) làm Bản mới
      buildOptions(oldSel, items.length > 1 ? 1 : 0);
      buildOptions(newSel, 0);
    } catch (e) {
      oldSel.innerHTML = `<option value="">Lỗi tải danh sách lịch sử</option>`;
      newSel.innerHTML = `<option value="">Lỗi tải danh sách lịch sử</option>`;
    }
  };

  window.openCompareModal = function (preferredMode = "history") {
    if (!currentUser) {
      showToast("Vui lòng đăng nhập để sử dụng công cụ So sánh 2 phiên bản bài viết.", "warning", 3200);
      showAuthModal("login");
      return;
    }
    if (!modal) return;
    clearCmpAlert();
    resultArea?.classList.add("hidden");
    switchCompareMode(preferredMode);
    modal.classList.remove("hidden");
    populateCompareHistorySelects();
  };

  // Cầu nối Đợt 3 -> Đợt 2: Mở thẳng Modal So sánh cho 1 cặp sinh viên trùng lặp chéo trong lớp học
  window.openCompareWithScanIds = async function (scanIdA, scanIdB) {
    if (!currentUser) {
      showToast("Vui lòng đăng nhập để sử dụng công cụ So sánh 2 phiên bản bài viết.", "warning", 3200);
      showAuthModal("login");
      return;
    }
    if (!modal) return;
    clearCmpAlert();
    resultArea?.classList.add("hidden");
    switchCompareMode("history");
    modal.classList.remove("hidden");
    await populateCompareHistorySelects();
    const oldSel = document.getElementById("compare-old-scan");
    const newSel = document.getElementById("compare-new-scan");
    const ensureOpt = (sel, id) => {
      if (!sel) return;
      const val = String(id);
      if (!Array.from(sel.options).some((o) => o.value === val)) {
        const opt = document.createElement("option");
        opt.value = val;
        opt.textContent = `Bài nộp #${val}`;
        sel.appendChild(opt);
      }
      sel.value = val;
    };
    ensureOpt(oldSel, scanIdA);
    ensureOpt(newSel, scanIdB);
    document.getElementById("btn-run-compare")?.click();
  };

  const closeCompareModal = () => {
    modal?.classList.add("hidden");
    clearCmpAlert();
  };

  document.getElementById("btn-open-compare")?.addEventListener("click", () => window.openCompareModal("text"));
  document.getElementById("btn-history-compare")?.addEventListener("click", () => window.openCompareModal("history"));
  document.getElementById("btn-sb-open-compare")?.addEventListener("click", () => {
    closeAcademicDrawer();
    window.openCompareModal("history");
  });

  btnClose?.addEventListener("click", closeCompareModal);
  modal?.addEventListener("click", (e) => {
    if (e.target === modal) closeCompareModal();
  });

  tabHist?.addEventListener("click", () => switchCompareMode("history"));
  tabText?.addEventListener("click", () => switchCompareMode("text"));

  document.getElementById("btn-compare-swap-hist")?.addEventListener("click", () => {
    const oldSel = document.getElementById("compare-old-scan");
    const newSel = document.getElementById("compare-new-scan");
    if (oldSel && newSel) {
      const tmp = oldSel.value;
      oldSel.value = newSel.value;
      newSel.value = tmp;
    }
  });

  document.getElementById("btn-compare-swap-text")?.addEventListener("click", () => {
    const oldEl = document.getElementById("compare-old-text");
    const newEl = document.getElementById("compare-new-text");
    if (oldEl && newEl) {
      const tmp = oldEl.value;
      oldEl.value = newEl.value;
      newEl.value = tmp;
    }
  });

  document.getElementById("btn-compare-load-sample")?.addEventListener("click", () => {
    const oldEl = document.getElementById("compare-old-text");
    const newEl = document.getElementById("compare-new-text");
    if (oldEl) {
      oldEl.value =
        "Trí tuệ nhân tạo đang đóng vai trò then chốt trong bối cảnh chuyển đổi số giáo dục hiện nay. " +
        "Không thể phủ nhận rằng các mô hình ngôn ngữ lớn mang lại nhiều lợi ích vượt trội cho quá trình học tập. " +
        "Tóm lại, việc ứng dụng công nghệ một cách toàn diện là hướng đi vô cùng cấp thiết.";
    }
    if (newEl) {
      newEl.value =
        "Bộ Giáo dục và Đào tạo vừa công bố phương án tổ chức kỳ thi tốt nghiệp trung học phổ thông từ năm 2025. " +
        "Theo đó, thí sinh sẽ thi bắt buộc hai môn Toán, Ngữ văn và hai môn tự chọn trong số các môn học còn lại. " +
        "Phương án này nhằm giảm áp lực thi cử và tăng tính tự chủ cho học sinh.";
    }
  });

  document.querySelectorAll("#compare-diff-filters .compare-filter-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      compareActiveFilter = btn.dataset.cmpFilter || "all";
      document.querySelectorAll("#compare-diff-filters .compare-filter-pill").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      if (compareLastData) renderCompareDiffList(compareLastData.comparison.diff_items || []);
    });
  });

  document.getElementById("btn-run-compare")?.addEventListener("click", async () => {
    clearCmpAlert();
    const payload = {
      threshold: parseFloat(thresholdRange?.value || "50") / 100,
    };

    if (compareActiveMode === "history") {
      const oldId = Number(document.getElementById("compare-old-scan")?.value || 0);
      const newId = Number(document.getElementById("compare-new-scan")?.value || 0);
      if (!oldId || !newId) {
        showCmpAlert("Vui lòng chọn đầy đủ 2 lượt quét để so sánh.");
        return;
      }
      if (oldId === newId) {
        showCmpAlert("Vui lòng chọn 2 lượt quét khác nhau để thấy sự thay đổi.");
        return;
      }
      payload.old_scan_id = oldId;
      payload.new_scan_id = newId;
    } else {
      const oldTxt = (document.getElementById("compare-old-text")?.value || "").trim();
      const newTxt = (document.getElementById("compare-new-text")?.value || "").trim();
      if (oldTxt.length < 10 || newTxt.length < 10) {
        showCmpAlert("Mỗi phiên bản văn bản cần có ít nhất 10 ký tự để phân tích.");
        return;
      }
      payload.old_text = oldTxt;
      payload.new_text = newTxt;
    }

    const runBtn = document.getElementById("btn-run-compare");
    const runSpin = document.getElementById("compare-spinner");
    const runTxt = runBtn?.querySelector(".btn-text");
    if (runBtn) runBtn.disabled = true;
    if (runSpin) runSpin.classList.remove("hidden");
    if (runTxt) runTxt.textContent = "Đang phân tích & đối chiếu...";

    try {
      const res = await fetch(`${API_BASE}/api/v1/compare`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Không thể so sánh 2 phiên bản.");
      }
      compareLastData = data;
      compareActiveFilter = "all";
      document.querySelectorAll("#compare-diff-filters .compare-filter-pill").forEach((b) => {
        b.classList.toggle("active", b.dataset.cmpFilter === "all");
      });
      renderCompareResult(data);
    } catch (err) {
      showCmpAlert(err.message || "Lỗi kết nối máy chủ khi so sánh.");
    } finally {
      if (runBtn) runBtn.disabled = false;
      if (runSpin) runSpin.classList.add("hidden");
      if (runTxt) runTxt.textContent = "Phân tích & Đối chiếu 2 phiên bản";
    }
  });
}

function renderCompareResult(data) {
  const area = document.getElementById("compare-result-area");
  const banner = document.getElementById("compare-verdict-banner");
  const cmp = data && data.comparison;
  if (!area || !cmp) return;

  area.classList.remove("hidden");

  if (banner) {
    banner.textContent = cmp.summary_verdict || "";
    banner.className = `compare-verdict-banner tone-${cmp.summary_tone || "neutral"}`;
  }

  const deltaEl = document.getElementById("cmp-kpi-ai-delta");
  const pairEl = document.getElementById("cmp-kpi-ai-pair");
  if (deltaEl) {
    const sign = cmp.delta_ai_pct > 0 ? "+" : "";
    deltaEl.textContent = `${sign}${cmp.delta_ai_pct}%`;
    deltaEl.className = `compare-kpi-val ${cmp.delta_ai_pct <= -3 ? "cmp-tone-green" : cmp.delta_ai_pct >= 3 ? "cmp-tone-red" : ""}`;
  }
  if (pairEl) pairEl.textContent = `${cmp.old_ai_pct}% → ${cmp.new_ai_pct}%`;

  const wDeltaEl = document.getElementById("cmp-kpi-word-delta");
  const wPairEl = document.getElementById("cmp-kpi-word-pair");
  if (wDeltaEl) {
    const wSign = cmp.word_delta > 0 ? "+" : "";
    wDeltaEl.textContent = `${wSign}${cmp.word_delta} từ`;
  }
  if (wPairEl) wPairEl.textContent = `${cmp.old_word_count} → ${cmp.new_word_count} từ`;

  const impEl = document.getElementById("cmp-kpi-improved");
  const riskEl = document.getElementById("cmp-kpi-risk");
  if (impEl) impEl.textContent = String(cmp.improved_count || 0);
  if (riskEl) riskEl.textContent = String(cmp.remaining_risk_count || 0);

  renderCompareDiffList(cmp.diff_items || []);
}

function renderCompareDiffList(items) {
  const listEl = document.getElementById("compare-diff-list");
  if (!listEl) return;

  const filtered = items.filter((it) => {
    if (compareActiveFilter === "all") return true;
    if (compareActiveFilter === "improved") return it.status === "improved" || it.status === "added_safe";
    if (compareActiveFilter === "risk") return ["unchanged_risk", "still_risk", "added_risk"].includes(it.status);
    if (compareActiveFilter === "changed") return ["removed", "added_safe", "added_risk"].includes(it.status);
    return true;
  });

  listEl.innerHTML = "";
  if (filtered.length === 0) {
    listEl.innerHTML = `<div class="drawer-empty-note" style="padding: 16px; text-align: center;">Không có câu nào thuộc nhóm lọc này.</div>`;
    return;
  }

  const statusMeta = {
    improved: { label: "Đã viết lại & giảm AI", dot: "ui-dot-green", card: "diff-improved" },
    modified_safe: { label: "Đã chỉnh sửa (tự nhiên)", dot: "ui-dot-green", card: "diff-improved" },
    still_risk: { label: "Đã sửa nhưng vẫn nghi AI", dot: "ui-dot-red", card: "diff-risk" },
    unchanged_risk: { label: "Giữ nguyên câu nghi AI", dot: "ui-dot-red", card: "diff-risk" },
    unchanged_safe: { label: "Giữ nguyên (tự nhiên)", dot: "ui-dot-green", card: "diff-safe" },
    added_safe: { label: "Mới thêm (tự nhiên)", dot: "ui-dot-green", card: "diff-added" },
    added_risk: { label: "Mới thêm (nghi AI)", dot: "ui-dot-red", card: "diff-risk" },
    removed: { label: "Đã lược bỏ khỏi bản cũ", dot: "ui-dot-amber", card: "diff-removed" },
  };

  filtered.forEach((it) => {
    const m = statusMeta[it.status] || statusMeta.unchanged_safe;
    const card = document.createElement("div");
    card.className = `diff-item-card ${m.card}`;

    let scoreText = "";
    if (it.old_ai_pct !== null && it.new_ai_pct !== null) {
      const dSign = it.delta_pct > 0 ? "+" : "";
      scoreText = `${it.old_ai_pct}% → ${it.new_ai_pct}% (${dSign}${it.delta_pct}%)`;
    } else if (it.old_ai_pct !== null) {
      scoreText = `Bản cũ: ${it.old_ai_pct}% AI`;
    } else if (it.new_ai_pct !== null) {
      scoreText = `Bản mới: ${it.new_ai_pct}% AI`;
    }

    const bodyHtml = (it.old_sentence && it.new_sentence && it.old_sentence !== it.new_sentence)
      ? `
        <div class="diff-pair-grid">
          <div class="diff-side-box">
            <span class="diff-side-label">Bản cũ</span>
            ${escapeHtml(it.old_sentence)}
          </div>
          <div class="diff-side-box">
            <span class="diff-side-label">Bản mới</span>
            ${escapeHtml(it.new_sentence)}
          </div>
        </div>
      `
      : `<div class="diff-single-text">${escapeHtml(it.new_sentence || it.old_sentence || "")}</div>`;

    card.innerHTML = `
      <div class="diff-item-head">
        <span class="diff-status-badge"><span class="ui-dot ${m.dot}"></span>${escapeHtml(m.label)}</span>
        <span class="diff-score-delta">${escapeHtml(scoreText)}</span>
      </div>
      ${bodyHtml}
    `;
    listEl.appendChild(card);
  });
}


// ==============================================================================
// 13. ĐỢT 4: BẢNG LỆNH NHANH CTRL + K (QUICK COMMAND PALETTE)
// ==============================================================================

let _cmdPaletteBound = false;
let _cmdActiveIdx = 0;
let _cmdVisibleActions = [];
let _cmdHistoryResults = [];
let _cmdSearchTimer = null;
let _cmdSearchAbort = null;

const CMD_ICONS = {
  nav: `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polyline points="9 18 15 12 9 6"/></svg>`,
  compare: `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M16 3h5v5"/><path d="M8 3H3v5"/><path d="M12 22v-8.3a4 4 0 0 0-1.172-2.872L3 3"/><path d="m15 9 6-6"/></svg>`,
  verify: `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/></svg>`,
  classIcon: `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M22 10v6M2 10l10-5 10 5-10 5z"/><path d="M6 12v5c3 3 9 3 12 0v-5"/></svg>`,
  sliders: `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/></svg>`,
  exportIcon: `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>`,
  theme: `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2"/></svg>`,
  type: `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polyline points="4 7 4 4 20 4 20 7"/><line x1="9" y1="20" x2="15" y2="20"/><line x1="12" y1="4" x2="12" y2="20"/></svg>`,
  file: `<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7.5L14.5 2z"/><polyline points="14 2 14 8 20 8"/></svg>`,
};

function _normSearchVi(str) {
  return String(str || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .toLowerCase()
    .trim();
}

function initCommandPalette() {
  if (_cmdPaletteBound) return;
  _cmdPaletteBound = true;

  const modal = document.getElementById("cmd-palette-modal");
  const input = document.getElementById("cmd-palette-input");
  const listEl = document.getElementById("cmd-palette-list");
  if (!modal || !input || !listEl) return;

  const closePalette = () => {
    modal.classList.add("hidden");
    if (_cmdSearchTimer) clearTimeout(_cmdSearchTimer);
    if (_cmdSearchAbort) _cmdSearchAbort.abort();
  };

  const openPalette = () => {
    modal.classList.remove("hidden");
    input.value = "";
    _cmdHistoryResults = [];
    _cmdActiveIdx = 0;
    renderPalette("");
    requestAnimationFrame(() => input.focus());
  };

  window.openCommandPalette = openPalette;

  document.getElementById("btn-open-cmd-palette")?.addEventListener("click", openPalette);
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closePalette();
  });

  // Phím tắt toàn cục Ctrl + K / Cmd + K
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (modal.classList.contains("hidden")) {
        openPalette();
      } else {
        closePalette();
      }
    }
  });

  const buildBaseCommands = () => {
    const isLargeFont = document.documentElement.getAttribute("data-reading-size") === "large";
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    const isLoggedIn = Boolean(currentUser);
    const isTeacher = Boolean(currentUser && (currentUser.role === "teacher" || currentUser.role === "admin"));

    const cmds = [
      {
        group: "Điều hướng nhanh",
        title: "Kiểm tra & Thẩm định Văn bản",
        sub: "Mở khung nhập văn bản, tải tệp PDF/DOCX và OCR ảnh",
        keywords: "tham dinh kiem tra van ban ocr scan inspect",
        icon: CMD_ICONS.nav,
        badge: "Tab 1",
        run: () => {
          document.querySelector('[data-tab="tab-inspect"]')?.click();
          textInput?.focus();
        },
      },
      {
        group: "Điều hướng nhanh",
        title: "Lớp Học & Nộp Bài Trực Tuyến (Drive & .ZIP)",
        sub: isTeacher
          ? "Quản lý lớp học phần, mở đợt nộp, nhập .ZIP, phê duyệt & xuất Excel 4 sheet"
          : (isLoggedIn ? "Tham gia lớp bằng mã mời, nộp bài v1 → v2 & xem lời phê GV" : "Yêu cầu đăng nhập tài khoản Sinh viên hoặc Giảng viên"),
        keywords: "lop hoc nop bai drive cham bai zip excel classroom batch trung lap",
        icon: CMD_ICONS.classIcon,
        badge: "Tab 2",
        run: () => {
          document.querySelector('[data-tab="tab-classroom"]')?.click();
          applyClassroomSubMode("drive");
        },
      },
      {
        group: "Điều hướng nhanh",
        title: "Lịch Sử & Thống Kê (SQL Server)",
        sub: isLoggedIn ? "Xem nhật ký quét, lọc đa chiều, ghim bài & xuất Excel" : "Yêu cầu đăng nhập để lưu & xem lịch sử",
        keywords: "lich su thong ke history ghim filter",
        icon: CMD_ICONS.nav,
        badge: isLoggedIn ? "Tab 3" : "Đăng nhập",
        run: () => document.querySelector('[data-tab="tab-history"]')?.click(),
      },
      {
        group: "Điều hướng nhanh",
        title: "Kiến Trúc Hệ Thống & Chỉ số Benchmark",
        sub: "Xem chi tiết lõi AI Hybrid v4 (8 mô hình), 11/11 cổng Unseen & SQL Server 8 bảng",
        keywords: "kien truc benchmark phobert hybrid v4 ensemble architecture",
        icon: CMD_ICONS.nav,
        badge: "Thanh trái",
        run: () => window.activateWorkspaceTab?.("tab-architecture", true),
      },
      {
        group: "Công cụ & Tiện ích",
        title: "So sánh 2 Phiên bản Bài viết (Version Diff)",
        sub: isLoggedIn ? "Đối chiếu mức giảm % AI giữa Bản cũ và Bản sửa mới" : "Yêu cầu đăng nhập",
        keywords: "so sanh phien ban diff compare ban nhap",
        icon: CMD_ICONS.compare,
        badge: isLoggedIn ? "Diff" : "Đăng nhập",
        run: () => window.openCompareModal?.("history"),
      },
      {
        group: "Công cụ & Tiện ích",
        title: "Xác thực Biên bản PDF (QR / HMAC-SHA256)",
        sub: "Kiểm chứng mã VT-... chống chỉnh sửa biên bản",
        keywords: "xac thuc pdf qr verify hmac ma chung thuc",
        icon: CMD_ICONS.verify,
        badge: "QR",
        run: () => btnOpenVerify?.click(),
      },
      {
        group: "Công cụ & Tiện ích",
        title: "Xuất Lịch sử hiện tại ra tệp Excel (.XLSX)",
        sub: isLoggedIn ? "Tải bảng Excel 2 sheet kèm thống kê theo bộ lọc đang dùng" : "Yêu cầu đăng nhập",
        keywords: "xuat excel export xlsx csv lich su",
        icon: CMD_ICONS.exportIcon,
        badge: isLoggedIn ? ".XLSX" : "Đăng nhập",
        run: () => downloadHistoryExport?.("xlsx"),
      },
      {
        group: "Công cụ & Tiện ích",
        title: "Mở Cấu hình Cá nhân hoá & Từ điển miễn trừ",
        sub: isLoggedIn ? "Chỉnh thể loại văn bản, ngưỡng nhận diện AI mặc định và Từ điển miễn trừ" : "Yêu cầu đăng nhập để đồng bộ cá nhân hoá",
        keywords: "ca nhan hoa cau hinh tu dien mien tru whitelist preferences",
        icon: CMD_ICONS.sliders,
        badge: isLoggedIn ? "Tiện ích" : "Đăng nhập",
        run: () => openAcademicDrawer?.("tools"),
      },
      {
        group: "Công cụ & Tiện ích",
        title: isLargeFont ? "Chuyển Cỡ chữ đọc bài về Tiêu chuẩn" : "Bật Cỡ chữ Lớn dễ đọc (dành cho bài dài)",
        sub: "Phóng to cỡ chữ vùng đọc văn bản và mạch văn tô màu",
        keywords: "co chu lon tieu chuan font size doc bai",
        icon: CMD_ICONS.type,
        badge: isLargeFont ? "Đang lớn" : "Tiêu chuẩn",
        run: () => {
          const nextSize = isLargeFont ? "standard" : "large";
          applyReadingFontSize?.(nextSize);
          saveUserPreferencesPatch?.(
            { reading_font_size: nextSize },
            nextSize === "large" ? "Đã bật Cỡ chữ Lớn dễ đọc!" : "Đã chuyển về Cỡ chữ Tiêu chuẩn."
          );
        },
      },
      {
        group: "Công cụ & Tiện ích",
        title: isDark ? "Chuyển sang Giao diện Sáng (Light Mode)" : "Chuyển sang Giao diện Tối (Dark Mode)",
        sub: "Thay đổi tông màu nền ngay lập tức",
        keywords: "giao dien sang toi dark light theme mode",
        icon: CMD_ICONS.theme,
        badge: isDark ? "Tối → Sáng" : "Sáng → Tối",
        run: () => document.getElementById("btn-theme-toggle")?.click(),
      },
    ];

    // Danh sách chuyển nhanh Lớp học phần (đồng bộ từ nguồn duy nhất /api/v1/courses)
    const classes = getUnifiedCoursesList();
    classes.forEach((cls) => {
      const badgeTxt = cls.isDrive ? (cls.join_code || "Drive") : "Nhãn lớp";
      cmds.push({
        group: "Chuyển nhanh Lớp học phần",
        title: `${cls.code} — ${cls.name}`,
        sub: cls.isDrive
          ? `Mở thư mục Lớp học phần (${cls.student_count} SV · ${cls.assignment_count} đợt nộp)`
          : `Gắn mã lớp ${cls.code} vào khung kiểm tra`,
        keywords: `lop hoc mon ${cls.code} ${cls.name} ${cls.join_code || ""} ${cls.semester || ""}`,
        icon: CMD_ICONS.classIcon,
        badge: badgeTxt,
        run: () => {
          if (cls.isDrive && cls.id) {
            document.querySelector('[data-tab="tab-classroom"]')?.click();
            applyClassroomSubMode("drive");
            openDriveCourse(cls.id);
          } else {
            const scanSel = document.getElementById("scan-class-select");
            if (scanSel) scanSel.value = cls.code;
            document.querySelector('[data-tab="tab-inspect"]')?.click();
          }
          showToast(`Đã mở lớp ${cls.code}.`, "info", 2200);
        },
      });
    });

    return cmds;
  };

  const renderPalette = (rawQuery) => {
    const qRaw = String(rawQuery || "").trim();
    const qNorm = _normSearchVi(qRaw);
    const itemsToShow = [];

    // 1. Nhận diện mã chứng thực VT-... để tra cứu HMAC tức thì
    if (/^vt-\d/i.test(qRaw)) {
      const upperCode = qRaw.toUpperCase();
      itemsToShow.push({
        group: "Tra cứu Chứng thực PDF",
        title: `Kiểm chứng mã "${upperCode}"`,
        sub: "Đối chiếu chữ ký số HMAC-SHA256 trực tiếp với SQL Server",
        icon: CMD_ICONS.verify,
        badge: "HMAC",
        run: () => window.openVerifyWithCode?.(upperCode),
      });
    }

    // 2. Lọc lệnh tĩnh + lớp học phần
    const baseCmds = buildBaseCommands();
    baseCmds.forEach((cmd) => {
      if (!qNorm) {
        itemsToShow.push(cmd);
      } else {
        const hay = _normSearchVi(`${cmd.title} ${cmd.sub} ${cmd.keywords || ""}`);
        if (hay.includes(qNorm)) {
          itemsToShow.push(cmd);
        }
      }
    });

    // 3. Kết quả tìm kiếm Lịch sử bài quét theo RBAC
    if (qRaw.length >= 2 && _cmdHistoryResults.length > 0) {
      _cmdHistoryResults.forEach((h) => {
        const pct = ((Number(h.ai_probability) || 0) * 100).toFixed(1);
        const clsPart = h.class_code ? ` · ${h.class_code}` : "";
        itemsToShow.push({
          group: "Bài quét trong Lịch sử",
          title: `#${h.id} · ${h.title || "Văn bản"}`,
          sub: `${h.author_name || "Khách"}${clsPart} · ${h.timestamp || ""}`,
          icon: CMD_ICONS.file,
          badge: `${pct}% AI`,
          run: () => window.viewHistoryItem?.(h.id),
        });
      });
    }

    _cmdVisibleActions = itemsToShow;
    if (_cmdActiveIdx >= _cmdVisibleActions.length) _cmdActiveIdx = 0;

    listEl.innerHTML = "";
    if (_cmdVisibleActions.length === 0) {
      listEl.innerHTML = `<div class="cmd-palette-empty">Không tìm thấy lệnh hoặc bài quét nào khớp với "${escapeHtml(qRaw)}".</div>`;
      return;
    }

    let lastGroup = "";
    _cmdVisibleActions.forEach((act, idx) => {
      if (act.group !== lastGroup) {
        lastGroup = act.group;
        const gEl = document.createElement("div");
        gEl.className = "cmd-group-heading";
        gEl.textContent = act.group;
        listEl.appendChild(gEl);
      }

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `cmd-item-btn ${idx === _cmdActiveIdx ? "active" : ""}`;
      btn.dataset.cmdIdx = String(idx);
      btn.setAttribute("role", "option");
      btn.innerHTML = `
        <div class="cmd-item-left">
          <span class="cmd-item-icon">${act.icon || CMD_ICONS.nav}</span>
          <div class="cmd-item-text">
            <span class="cmd-item-title">${escapeHtml(act.title)}</span>
            <span class="cmd-item-sub">${escapeHtml(act.sub || "")}</span>
          </div>
        </div>
        ${act.badge ? `<span class="cmd-item-badge">${escapeHtml(act.badge)}</span>` : ""}
      `;
      btn.addEventListener("mouseenter", () => {
        _cmdActiveIdx = idx;
        updateActiveHighlight();
      });
      btn.addEventListener("click", () => executeAction(idx));
      listEl.appendChild(btn);
    });
  };

  const updateActiveHighlight = () => {
    listEl.querySelectorAll(".cmd-item-btn").forEach((el) => {
      const isAct = Number(el.dataset.cmdIdx) === _cmdActiveIdx;
      el.classList.toggle("active", isAct);
      if (isAct) el.scrollIntoView({ block: "nearest" });
    });
  };

  const executeAction = (idx) => {
    const act = _cmdVisibleActions[idx];
    if (!act) return;
    closePalette();
    try {
      act.run();
    } catch (err) {
      console.error("Command palette action error:", err);
    }
  };

  input.addEventListener("input", () => {
    const val = input.value.trim();
    _cmdActiveIdx = 0;
    renderPalette(val);

    if (_cmdSearchTimer) clearTimeout(_cmdSearchTimer);
    if (_cmdSearchAbort) _cmdSearchAbort.abort();

    if (val.length < 2 || !currentUser) {
      _cmdHistoryResults = [];
      return;
    }

    _cmdSearchTimer = setTimeout(async () => {
      _cmdSearchAbort = new AbortController();
      try {
        const res = await fetch(
          `${API_BASE}/api/v1/history?limit=6&q=${encodeURIComponent(val)}`,
          { headers: getAuthHeaders(), signal: _cmdSearchAbort.signal }
        );
        if (res.ok) {
          const data = await res.json();
          _cmdHistoryResults = Array.isArray(data.history) ? data.history : [];
          renderPalette(input.value);
        }
      } catch (e) {}
    }, 180);
  });

  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (_cmdVisibleActions.length > 0) {
        _cmdActiveIdx = (_cmdActiveIdx + 1) % _cmdVisibleActions.length;
        updateActiveHighlight();
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (_cmdVisibleActions.length > 0) {
        _cmdActiveIdx = (_cmdActiveIdx - 1 + _cmdVisibleActions.length) % _cmdVisibleActions.length;
        updateActiveHighlight();
      }
    } else if (e.key === "Enter") {
      e.preventDefault();
      executeAction(_cmdActiveIdx);
    }
  });
}


// ==============================================================================
// 14. LỚP HỌC & KHO NỘP BÀI TRỰC TUYẾN (CLASSROOM DRIVE — OPTION A)
// ==============================================================================

let _driveInitialized = false;
let _driveCourses = [];
let _driveActiveCourse = null;
let _driveActiveAssignment = null;
let _driveSelectedFile = null;
let _driveLastLoadedUserKey = "";
let _driveDeleteArmedCourseId = null;
let _driveDeleteArmedAssignmentId = null;

const DRIVE_SUBMISSION_STATUS_META = {
  submitted: { label: "Chờ duyệt", cls: "status-pending" },
  approved: { label: "Đạt yêu cầu", cls: "status-approved" },
  revise: { label: "Cần sửa lại", cls: "status-revise" },
  interview: { label: "Mời trao đổi", cls: "status-interview" },
};

function resetClassroomDriveState() {
  _driveCourses = [];
  _driveActiveCourse = null;
  _driveActiveAssignment = null;
  _driveSelectedFile = null;
  _driveLastLoadedUserKey = "";
  _driveDeleteArmedCourseId = null;
  _driveDeleteArmedAssignmentId = null;
  setDriveView("courses");
}

function setDriveView(viewName) {
  const vCourses = document.getElementById("drive-view-courses");
  const vCourse = document.getElementById("drive-view-course-detail");
  const vAssign = document.getElementById("drive-view-assignment-detail");
  if (vCourses) vCourses.classList.toggle("hidden", viewName !== "courses");
  if (vCourse) vCourse.classList.toggle("hidden", viewName !== "course");
  if (vAssign) vAssign.classList.toggle("hidden", viewName !== "assignment");
}

function openDriveModal(modalId) {
  const el = document.getElementById(modalId);
  if (el) el.classList.remove("hidden");
}

function closeDriveModal(modalId) {
  const el = document.getElementById(modalId);
  if (el) el.classList.add("hidden");
}

function formatBytesHuman(bytes) {
  const n = Number(bytes || 0);
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

function initClassroomDriveUI() {
  if (_driveInitialized) return;
  _driveInitialized = true;

  // Đóng modal bằng nút × hoặc bấm nền mờ
  document.querySelectorAll("[data-close-drive-modal]").forEach((btn) => {
    btn.addEventListener("click", () => closeDriveModal(btn.dataset.closeDriveModal));
  });
  const DRIVE_MODAL_IDS = [
    "drive-course-modal",
    "drive-assignment-modal",
    "drive-edit-assignment-modal",
    "drive-review-modal",
    "drive-diff-modal",
    "drive-quick-submit-modal",
  ];
  DRIVE_MODAL_IDS.forEach((mid) => {
    const overlay = document.getElementById(mid);
    if (overlay) {
      overlay.addEventListener("click", (e) => {
        if (e.target === overlay) closeDriveModal(mid);
      });
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      DRIVE_MODAL_IDS.forEach(closeDriveModal);
    }
  });

  // Làm mới & điều hướng Breadcrumb
  document.getElementById("btn-drive-refresh-courses")?.addEventListener("click", () => loadDriveCourses(true));
  document.getElementById("btn-drive-back-courses")?.addEventListener("click", () => {
    _driveActiveCourse = null;
    _driveActiveAssignment = null;
    setDriveView("courses");
    loadDriveCourses(false);
  });
  document.getElementById("btn-drive-back-courses-2")?.addEventListener("click", () => {
    _driveActiveCourse = null;
    _driveActiveAssignment = null;
    setDriveView("courses");
    loadDriveCourses(false);
  });
  document.getElementById("btn-drive-back-course-detail")?.addEventListener("click", () => {
    if (_driveActiveCourse?.id) {
      openDriveCourse(_driveActiveCourse.id);
    } else if (_driveActiveAssignment?.course_id) {
      openDriveCourse(_driveActiveAssignment.course_id);
    } else {
      setDriveView("courses");
    }
  });

  // Sinh viên nhập mã mời tham gia lớp
  document.getElementById("drive-join-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = document.getElementById("drive-join-code-input");
    const btn = document.getElementById("btn-drive-join-submit");
    const code = (input?.value || "").trim().toUpperCase();
    if (!code) {
      showToast("Vui lòng nhập mã mời lớp học (VD: VT-23D5).", "warning");
      return;
    }
    if (btn) btn.disabled = true;
    try {
      const res = await fetch(`${API_BASE}/api/v1/courses/join`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify({ join_code: code }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(extractApiError(data, "Không thể tham gia lớp."));
      showToast(data.message || "Đã tham gia lớp học thành công!", "success");
      if (input) input.value = "";
      await loadDriveCourses(true);
      if (data.course?.id) {
        openDriveCourse(data.course.id);
      }
    } catch (err) {
      showToast(err.message || "Lỗi tham gia lớp học.", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  // Giảng viên mở modal Tạo lớp học
  document.getElementById("btn-drive-open-create-course")?.addEventListener("click", () => {
    document.getElementById("drive-create-course-form")?.reset();
    const semEl = document.getElementById("drive-input-course-sem");
    if (semEl) semEl.value = "HK1 2026-2027";
    openDriveModal("drive-course-modal");
  });

  document.getElementById("drive-create-course-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("btn-drive-submit-course");
    const payload = {
      course_code: (document.getElementById("drive-input-course-code")?.value || "").trim(),
      course_name: (document.getElementById("drive-input-course-name")?.value || "").trim(),
      semester: (document.getElementById("drive-input-course-sem")?.value || "HK1 2026-2027").trim(),
      description: (document.getElementById("drive-input-course-desc")?.value || "").trim(),
    };
    if (!payload.course_code || !payload.course_name) {
      showToast("Vui lòng nhập Mã lớp và Tên lớp học phần.", "warning");
      return;
    }
    if (btn) btn.disabled = true;
    try {
      const res = await fetch(`${API_BASE}/api/v1/courses`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(extractApiError(data, "Không thể tạo lớp học."));
      closeDriveModal("drive-course-modal");
      showToast(`Đã tạo lớp ${data.course.course_code} — Mã mời: ${data.course.join_code}`, "success");
      await loadDriveCourses(true);
      if (data.course?.id) openDriveCourse(data.course.id);
    } catch (err) {
      showToast(err.message || "Lỗi tạo lớp học.", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  // Sao chép mã mời lớp
  document.getElementById("btn-drive-copy-join-code")?.addEventListener("click", async () => {
    const code = _driveActiveCourse?.join_code || "";
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code);
      showToast(`Đã sao chép mã mời lớp: ${code}`, "success");
    } catch (err) {
      showToast(`Mã mời lớp: ${code}`, "info");
    }
  });

  // Xóa lớp học (xác nhận 2 bước trực tiếp trên nút — không dùng window.confirm)
  document.getElementById("btn-drive-delete-course")?.addEventListener("click", async () => {
    const cid = _driveActiveCourse?.id;
    if (!cid) return;
    const btn = document.getElementById("btn-drive-delete-course");
    if (_driveDeleteArmedCourseId !== cid) {
      _driveDeleteArmedCourseId = cid;
      if (btn) btn.querySelector("span").textContent = "Nhấn lần nữa để xác nhận xóa";
      showToast("Nhấn nút 'Xóa lớp' lần nữa trong 5 giây để xác nhận xóa toàn bộ lớp và bài nộp.", "warning");
      setTimeout(() => {
        if (_driveDeleteArmedCourseId === cid) {
          _driveDeleteArmedCourseId = null;
          if (btn) btn.querySelector("span").textContent = "Xóa lớp";
        }
      }, 5000);
      return;
    }
    _driveDeleteArmedCourseId = null;
    if (btn) btn.disabled = true;
    try {
      const res = await fetch(`${API_BASE}/api/v1/courses/${cid}`, {
        method: "DELETE",
        headers: getAuthHeaders(),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Không thể xóa lớp học.");
      showToast("Đã xóa lớp học phần và dọn sạch kho tệp bài nộp.", "success");
      _driveActiveCourse = null;
      setDriveView("courses");
      loadDriveCourses(true);
    } catch (err) {
      showToast(err.message || "Lỗi xóa lớp.", "error");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.querySelector("span").textContent = "Xóa lớp";
      }
    }
  });

  // Giảng viên mở modal Tạo đợt bài tập
  document.getElementById("btn-drive-open-create-assignment")?.addEventListener("click", () => {
    document.getElementById("drive-create-assignment-form")?.reset();
    const dRef = document.getElementById("drive-input-assign-refs");
    const dSee = document.getElementById("drive-input-assign-see-ai");
    const dResub = document.getElementById("drive-input-assign-resubmit");
    if (dRef) dRef.checked = true;
    if (dSee) dSee.checked = true;
    if (dResub) dResub.checked = true;
    openDriveModal("drive-assignment-modal");
  });

  document.getElementById("drive-create-assignment-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const cid = _driveActiveCourse?.id;
    if (!cid) return;
    const btn = document.getElementById("btn-drive-submit-assignment");
    const preset = document.getElementById("drive-input-assign-preset")?.value || "balanced";
    const payload = {
      title: (document.getElementById("drive-input-assign-title")?.value || "").trim(),
      instructions: (document.getElementById("drive-input-assign-inst")?.value || "").trim(),
      due_at: (document.getElementById("drive-input-assign-due")?.value || "").trim() || null,
      strictness_preset: preset,
      threshold: getPresetThreshold(preset, 0.5),
      filter_quotes: Boolean(document.getElementById("drive-input-assign-quotes")?.checked),
      filter_references: Boolean(document.getElementById("drive-input-assign-refs")?.checked),
      allow_student_see_ai: Boolean(document.getElementById("drive-input-assign-see-ai")?.checked),
      allow_resubmit: Boolean(document.getElementById("drive-input-assign-resubmit")?.checked),
    };
    if (!payload.title) {
      showToast("Vui lòng nhập tên đợt bài tập.", "warning");
      return;
    }
    if (btn) btn.disabled = true;
    try {
      const res = await fetch(`${API_BASE}/api/v1/courses/${cid}/assignments`, {
        method: "POST",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(extractApiError(data, "Không thể tạo đợt bài tập."));
      closeDriveModal("drive-assignment-modal");
      showToast(`Đã mở đợt nộp bài "${data.assignment.title}".`, "success");
      await openDriveCourse(cid);
    } catch (err) {
      showToast(err.message || "Lỗi tạo đợt bài tập.", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  // Giảng viên điều khiển đợt nộp (Nhập .ZIP, Đóng/Mở, Ẩn/Hiện % AI, Xuất Excel/ZIP, Làm mới)
  const importZipInput = document.getElementById("drive-import-zip-input");
  const importZipBtn = document.getElementById("btn-drive-import-zip");
  const importZipLbl = document.getElementById("drive-import-zip-label");
  importZipBtn?.addEventListener("click", () => {
    if (!_driveActiveAssignment?.id) return;
    importZipInput?.click();
  });
  importZipInput?.addEventListener("change", async () => {
    const a = _driveActiveAssignment;
    const files = Array.from(importZipInput.files || []);
    importZipInput.value = "";
    if (!a || files.length === 0) return;

    if (importZipBtn) importZipBtn.disabled = true;
    if (importZipLbl) importZipLbl.textContent = "Đang nhập & chấm AI...";
    try {
      const fd = new FormData();
      files.forEach((f) => fd.append("files", f));
      const res = await fetch(`${API_BASE}/api/v1/assignments/${a.id}/import-zip`, {
        method: "POST",
        headers: getAuthHeaders(),
        body: fd,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(extractApiError(data, "Không thể nhập tệp .ZIP vào đợt nộp."));
      const importedCnt = Number(data.imported_count || 0);
      const skippedArr = Array.isArray(data.skipped_files) ? data.skipped_files : [];
      if (importedCnt === 0) {
        const skipReason = skippedArr.slice(0, 3).map((s) => `${s.filename}: ${s.reason}`).join("; ");
        showToast(skipReason ? `Không nhập được bài nào (${skipReason}).` : "Không nhập được bài nộp hợp lệ nào từ gói tải lên.", "warning", 5500);
      } else if (skippedArr.length > 0) {
        showToast(`Đã nhập ${importedCnt} bài nộp (bỏ qua ${skippedArr.length} tệp không hợp lệ).`, "warning", 4800);
      } else {
        showToast(data.message || `Đã nhập ${importedCnt} bài nộp vào đợt!`, "success", 4200);
      }
      if (data.assignment) {
        _driveActiveAssignment = data.assignment;
        renderDriveAssignmentDetail(data.assignment);
      } else {
        await openDriveAssignment(a.id);
      }
      loadDriveCourses(false);
      if (typeof loadNotificationsSummary === "function") loadNotificationsSummary();
    } catch (err) {
      showToast(err.message || "Lỗi nhập .ZIP vào đợt nộp.", "error", 4200);
    } finally {
      if (importZipBtn) importZipBtn.disabled = false;
      if (importZipLbl) importZipLbl.textContent = "Nhập .ZIP vào đợt nộp";
    }
  });

  document.getElementById("btn-drive-edit-assignment")?.addEventListener("click", () => {
    const a = _driveActiveAssignment;
    if (!a) return;
    const setVal = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.value = v;
    };
    const setChk = (id, v) => {
      const el = document.getElementById(id);
      if (el) el.checked = Boolean(v);
    };
    setVal("drive-edit-assign-title", a.title || "");
    setVal("drive-edit-assign-inst", a.instructions || "");
    const rawDue = String(a.due_at || "").trim();
    const dtLocal = rawDue ? rawDue.replace(" ", "T").slice(0, 16) : "";
    setVal("drive-edit-assign-due", dtLocal);
    const normPreset = getPresetMeta(a.strictness_preset) ? a.strictness_preset : "balanced";
    setVal("drive-edit-assign-preset", normPreset);
    setChk("drive-edit-assign-see-ai", a.allow_student_see_ai);
    setChk("drive-edit-assign-resubmit", a.allow_resubmit);
    setChk("drive-edit-assign-quotes", a.filter_quotes);
    setChk("drive-edit-assign-refs", a.filter_references !== false);
    openDriveModal("drive-edit-assignment-modal");
  });

  document.getElementById("btn-drive-clear-edit-due")?.addEventListener("click", () => {
    const dueEl = document.getElementById("drive-edit-assign-due");
    if (dueEl) dueEl.value = "";
  });

  document.getElementById("drive-edit-assignment-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const a = _driveActiveAssignment;
    if (!a) return;
    const btn = document.getElementById("btn-drive-save-edit-assignment");
    const titleVal = (document.getElementById("drive-edit-assign-title")?.value || "").trim();
    if (titleVal.length < 2) {
      showToast("Tên đợt bài tập cần tối thiểu 2 ký tự.", "warning");
      return;
    }
    const presetVal = document.getElementById("drive-edit-assign-preset")?.value || "balanced";
    const dueVal = (document.getElementById("drive-edit-assign-due")?.value || "").trim();
    const patchPayload = {
      title: titleVal,
      instructions: (document.getElementById("drive-edit-assign-inst")?.value || "").trim(),
      due_at: dueVal || "",
      strictness_preset: presetVal,
      threshold: getPresetThreshold(presetVal, 0.5),
      allow_student_see_ai: Boolean(document.getElementById("drive-edit-assign-see-ai")?.checked),
      allow_resubmit: Boolean(document.getElementById("drive-edit-assign-resubmit")?.checked),
      filter_quotes: Boolean(document.getElementById("drive-edit-assign-quotes")?.checked),
      filter_references: Boolean(document.getElementById("drive-edit-assign-refs")?.checked),
    };
    if (btn) btn.disabled = true;
    try {
      await patchDriveAssignment(a.id, patchPayload, "Đã lưu cấu hình đợt nộp bài!");
      closeDriveModal("drive-edit-assignment-modal");
      loadDriveCourses(false);
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  // Thanh tìm kiếm & lọc nhanh bài nộp của sinh viên trong Đợt bài tập (Giảng viên)
  document.getElementById("drive-sub-search-input")?.addEventListener("input", () => {
    if (_driveActiveAssignment) renderDriveSubmissionsTableRows(_driveActiveAssignment);
  });
  document.getElementById("drive-sub-filter-status")?.addEventListener("change", () => {
    if (_driveActiveAssignment) renderDriveSubmissionsTableRows(_driveActiveAssignment);
  });
  document.getElementById("drive-sub-filter-risk")?.addEventListener("change", () => {
    if (_driveActiveAssignment) renderDriveSubmissionsTableRows(_driveActiveAssignment);
  });
  document.getElementById("btn-drive-sub-reset-filter")?.addEventListener("click", () => {
    const qEl = document.getElementById("drive-sub-search-input");
    const stEl = document.getElementById("drive-sub-filter-status");
    const rkEl = document.getElementById("drive-sub-filter-risk");
    if (qEl) qEl.value = "";
    if (stEl) stEl.value = "all";
    if (rkEl) rkEl.value = "all";
    if (_driveActiveAssignment) renderDriveSubmissionsTableRows(_driveActiveAssignment);
  });

  document.getElementById("btn-drive-toggle-status")?.addEventListener("click", async () => {
    const a = _driveActiveAssignment;
    if (!a) return;
    const nextStatus = a.status === "open" ? "closed" : "open";
    await patchDriveAssignment(a.id, { status: nextStatus }, nextStatus === "closed" ? "Đã đóng đợt nộp bài." : "Đã mở lại đợt nộp bài.");
  });
  document.getElementById("btn-drive-toggle-see-ai")?.addEventListener("click", async () => {
    const a = _driveActiveAssignment;
    if (!a) return;
    const nextSee = !a.allow_student_see_ai;
    await patchDriveAssignment(a.id, { allow_student_see_ai: nextSee }, nextSee ? "Đã bật hiển thị % AI cho sinh viên." : "Đã tạm ẩn % AI với sinh viên.");
  });
  document.getElementById("btn-drive-export-xlsx")?.addEventListener("click", () => {
    if (_driveActiveAssignment?.id) downloadDriveAssignmentExport(_driveActiveAssignment.id, "xlsx");
  });
  document.getElementById("btn-drive-export-zip")?.addEventListener("click", () => {
    if (_driveActiveAssignment?.id) downloadDriveAssignmentExport(_driveActiveAssignment.id, "zip");
  });
  document.getElementById("btn-drive-delete-assignment")?.addEventListener("click", async () => {
    const aid = _driveActiveAssignment?.id;
    const parentCourseId = _driveActiveAssignment?.course_id || _driveActiveCourse?.id;
    if (!aid) return;
    const btn = document.getElementById("btn-drive-delete-assignment");
    const span = btn?.querySelector("span");
    if (_driveDeleteArmedAssignmentId !== aid) {
      _driveDeleteArmedAssignmentId = aid;
      if (span) span.textContent = "Nhấn lần nữa để xác nhận xóa";
      showToast("Nhấn nút 'Xóa đợt nộp' lần nữa trong 5 giây để xác nhận xóa đợt bài và tệp nộp.", "warning");
      setTimeout(() => {
        if (_driveDeleteArmedAssignmentId === aid) {
          _driveDeleteArmedAssignmentId = null;
          if (span) span.textContent = "Xóa đợt nộp";
        }
      }, 5000);
      return;
    }
    _driveDeleteArmedAssignmentId = null;
    if (btn) btn.disabled = true;
    try {
      const res = await fetch(`${API_BASE}/api/v1/assignments/${aid}`, {
        method: "DELETE",
        headers: getAuthHeaders(),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(extractApiError(data, "Không thể xóa đợt nộp bài."));
      showToast("Đã xóa đợt nộp bài và dọn sạch thư mục tệp nộp.", "success");
      _driveActiveAssignment = null;
      if (parentCourseId) {
        await openDriveCourse(parentCourseId);
      } else {
        setDriveView("courses");
      }
      loadDriveCourses(false);
      if (typeof loadNotificationsSummary === "function") loadNotificationsSummary();
    } catch (err) {
      showToast(err.message || "Lỗi xóa đợt nộp bài.", "error");
    } finally {
      if (btn) btn.disabled = false;
      if (span) span.textContent = "Xóa đợt nộp";
    }
  });
  document.getElementById("btn-drive-refresh-assign")?.addEventListener("click", () => {
    if (_driveActiveAssignment?.id) openDriveAssignment(_driveActiveAssignment.id);
  });

  // Sinh viên kéo thả / chọn tệp nộp bài
  const svDrop = document.getElementById("drive-sv-drop-zone");
  const svInput = document.getElementById("drive-sv-file-input");
  if (svDrop && svInput) {
    svDrop.addEventListener("click", () => svInput.click());
    svDrop.addEventListener("dragover", (e) => {
      e.preventDefault();
      svDrop.classList.add("dragover");
    });
    svDrop.addEventListener("dragleave", () => svDrop.classList.remove("dragover"));
    svDrop.addEventListener("drop", (e) => {
      e.preventDefault();
      svDrop.classList.remove("dragover");
      if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
        setDriveSelectedFile(e.dataTransfer.files[0]);
      }
    });
    svInput.addEventListener("change", () => {
      if (svInput.files && svInput.files.length > 0) {
        setDriveSelectedFile(svInput.files[0]);
        svInput.value = "";
      }
    });
  }
  document.getElementById("btn-drive-sv-submit")?.addEventListener("click", submitDriveStudentAssignment);

  // Modal Phê duyệt bài nộp (Giảng viên)
  document.querySelectorAll("#drive-review-quick-chips [data-quick-fb]").forEach((chip) => {
    chip.addEventListener("click", () => {
      const ta = document.getElementById("drive-review-feedback");
      if (ta) ta.value = chip.dataset.quickFb || "";
    });
  });
  document.getElementById("drive-review-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const subId = Number(document.getElementById("drive-review-sub-id")?.value || 0);
    if (!subId) return;
    const btn = document.getElementById("btn-drive-submit-review");
    const payload = {
      submission_status: document.getElementById("drive-review-status")?.value || "approved",
      teacher_grade: (document.getElementById("drive-review-grade")?.value || "").trim(),
      teacher_feedback: (document.getElementById("drive-review-feedback")?.value || "").trim(),
    };
    if (btn) btn.disabled = true;
    try {
      const res = await fetch(`${API_BASE}/api/v1/submissions/${subId}/review`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", ...getAuthHeaders() },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Không thể lưu phê duyệt.");
      closeDriveModal("drive-review-modal");
      showToast(data.message || "Đã lưu phê duyệt & đồng bộ Biên bản PDF QR!", "success");
      if (_driveActiveAssignment?.id) await openDriveAssignment(_driveActiveAssignment.id);
      if (typeof loadNotificationsSummary === "function") loadNotificationsSummary();
    } catch (err) {
      showToast(err.message || "Lỗi lưu phê duyệt.", "error");
    } finally {
      if (btn) btn.disabled = false;
    }
  });
}

function setDriveSelectedFile(file) {
  _driveSelectedFile = file || null;
  const chip = document.getElementById("drive-sv-file-chip");
  if (!chip) return;
  if (!_driveSelectedFile) {
    chip.classList.add("hidden");
    chip.innerHTML = "";
    return;
  }
  chip.classList.remove("hidden");
  chip.innerHTML = `
    <span><b>${escapeHtml(_driveSelectedFile.name)}</b> <span style="color:var(--text-muted);">(${formatBytesHuman(_driveSelectedFile.size)})</span></span>
    <button type="button" class="btn-text-only text-danger" onclick="clearDriveSelectedFile()">Bỏ chọn</button>
  `;
}

window.clearDriveSelectedFile = function() {
  setDriveSelectedFile(null);
};

function syncClassroomDriveUI() {
  if (!currentUser || !currentUser.id) return;
  const isTeacher = isTeacherRole(currentUser);
  const joinForm = document.getElementById("drive-join-form");
  const btnCreateCourse = document.getElementById("btn-drive-open-create-course");
  const heading = document.getElementById("drive-courses-heading");
  const sub = document.getElementById("drive-courses-sub");

  if (joinForm) joinForm.classList.toggle("hidden", isTeacher);
  if (btnCreateCourse) btnCreateCourse.classList.toggle("hidden", !isTeacher);
  if (heading) heading.textContent = isTeacher ? "Lớp Học Phần Của Tôi (Giảng Viên)" : "Lớp Học Phần Đã Tham Gia";
  if (sub) {
    sub.textContent = isTeacher
      ? "Tạo lớp học, chia sẻ mã mời cho sinh viên và mở thư mục thu bài có rà soát AI tự động."
      : "Nhập mã mời từ Giảng viên (VD: VT-23D5) hoặc mở lớp bên dưới để nộp bài và xem phản hồi.";
  }

  const userKey = `${currentUser.id}:${currentUser.role}`;
  if (_driveLastLoadedUserKey !== userKey) {
    _driveLastLoadedUserKey = userKey;
    _driveActiveCourse = null;
    _driveActiveAssignment = null;
    setDriveView("courses");
    loadDriveCourses(true);
  }
}

async function loadDriveCourses(showLoading = false) {
  const stateBox = document.getElementById("drive-courses-state");
  const grid = document.getElementById("drive-courses-grid");
  if (!grid || !stateBox) return;

  if (showLoading) {
    grid.innerHTML = "";
    stateBox.classList.remove("hidden");
    stateBox.innerHTML = `<div class="spinner" style="margin:0 auto 10px auto;"></div><div>Đang tải danh sách lớp học từ SQL Server...</div>`;
  }

  try {
    const res = await fetch(`${API_BASE}/api/v1/courses`, { headers: getAuthHeaders() });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Không tải được danh sách lớp.");
    _driveCourses = Array.isArray(data.courses) ? data.courses : [];
    renderDriveCoursesGrid();
    renderSidebarClasses();
    syncClassSelectors();
  } catch (err) {
    grid.innerHTML = "";
    stateBox.classList.remove("hidden");
    stateBox.innerHTML = `
      <div style="margin-bottom:10px;color:var(--text-main);font-weight:600;">${escapeHtml(err.message || "Lỗi kết nối máy chủ.")}</div>
      <button type="button" class="btn-action-pill" onclick="loadDriveCourses(true)">Thử lại</button>
    `;
  }
}

function renderDriveCoursesGrid() {
  const stateBox = document.getElementById("drive-courses-state");
  const grid = document.getElementById("drive-courses-grid");
  if (!grid || !stateBox) return;

  const isTeacher = isTeacherRole(currentUser);
  if (_driveCourses.length === 0) {
    grid.innerHTML = "";
    stateBox.classList.remove("hidden");
    stateBox.innerHTML = isTeacher
      ? `<div>Chưa có lớp học phần nào. Hãy bấm <b>Tạo lớp học mới</b> để lấy mã mời chia sẻ cho sinh viên.</div>`
      : `<div>Bạn chưa tham gia lớp học phần nào. Hãy nhập mã mời từ Giảng viên (ví dụ <code>VT-23D5</code>) ở ô phía trên để vào lớp.</div>`;
    return;
  }

  stateBox.classList.add("hidden");
  grid.innerHTML = "";
  _driveCourses.forEach((c) => {
    const card = document.createElement("div");
    card.className = "drive-course-card";
    card.addEventListener("click", () => openDriveCourse(c.id));
    const subLabel = isTeacher
      ? `${Number(c.submission_count || 0)} bài đã thu`
      : `Đã nộp ${Number(c.submission_count || 0)}/${Number(c.assignment_count || 0)} đợt`;

    card.innerHTML = `
      <div>
        <div class="drive-course-card-top">
          <span class="drive-code-pill">${escapeHtml(c.course_code)}</span>
          <span class="drive-meta-pill">${escapeHtml(c.semester || "HK1")}</span>
        </div>
        <h4 class="drive-course-title">${escapeHtml(c.course_name)}</h4>
        <div class="drive-course-teacher">GV: ${escapeHtml(c.teacher_name || "Giảng viên")}</div>
      </div>
      <div>
        <div class="drive-course-stats">
          <span>${Number(c.student_count || 0)} sinh viên</span>
          <span>•</span>
          <span>${Number(c.assignment_count || 0)} đợt bài tập</span>
          <span>•</span>
          <span>${subLabel}</span>
        </div>
        <div class="drive-course-footer" style="margin-top:10px;">
          <span class="drive-join-chip">Mã: ${escapeHtml(c.join_code)}</span>
          <span style="font-size:12.5px;font-weight:600;color:var(--text-main);">Mở thư mục →</span>
        </div>
      </div>
    `;
    grid.appendChild(card);
  });
}

async function openDriveCourse(courseId) {
  setDriveView("course");
  const listEl = document.getElementById("drive-assignments-list");
  if (listEl) {
    listEl.innerHTML = `<div class="drive-state-box"><div class="spinner" style="margin:0 auto 8px auto;"></div><div>Đang mở lớp học...</div></div>`;
  }
  try {
    const res = await fetch(`${API_BASE}/api/v1/courses/${courseId}`, { headers: getAuthHeaders() });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Không thể mở lớp học.");
    _driveActiveCourse = data;
    renderDriveCourseDetail(data);
  } catch (err) {
    if (listEl) {
      listEl.innerHTML = `<div class="drive-state-box">${escapeHtml(err.message || "Lỗi tải lớp học.")}</div>`;
    }
  }
}

function renderDriveCourseDetail(c) {
  const isTeacher = isTeacherRole(currentUser);
  const el = (id) => document.getElementById(id);

  if (el("drive-crumb-course-name")) el("drive-crumb-course-name").textContent = `${c.course_code} — ${c.course_name}`;
  if (el("drive-cd-code")) el("drive-cd-code").textContent = c.course_code || "";
  if (el("drive-cd-semester")) el("drive-cd-semester").textContent = c.semester || "";
  if (el("drive-cd-students-count")) el("drive-cd-students-count").textContent = `${Number(c.student_count || 0)} sinh viên`;
  if (el("drive-cd-title")) el("drive-cd-title").textContent = c.course_name || "";
  if (el("drive-cd-desc")) el("drive-cd-desc").textContent = c.description || `Giảng viên phụ trách: ${c.teacher_name || ""}`;

  if (el("drive-cd-join-box")) el("drive-cd-join-box").classList.toggle("hidden", !isTeacher);
  if (el("drive-cd-join-code")) el("drive-cd-join-code").textContent = c.join_code || "";
  if (el("btn-drive-open-create-assignment")) el("btn-drive-open-create-assignment").classList.toggle("hidden", !isTeacher);
  if (el("btn-drive-delete-course")) el("btn-drive-delete-course").classList.toggle("hidden", !isTeacher);

  const listEl = el("drive-assignments-list");
  const assigns = Array.isArray(c.assignments) ? c.assignments : [];
  if (listEl) {
    if (assigns.length === 0) {
      listEl.innerHTML = `<div class="drive-state-box">${isTeacher ? "Lớp chưa có đợt nộp bài nào. Bấm <b>Tạo đợt nộp bài</b> để mở thư mục thu bài đầu tiên." : "Giảng viên chưa mở đợt bài tập nào trong lớp này."}</div>`;
    } else {
      listEl.innerHTML = "";
      assigns.forEach((a) => {
        const row = document.createElement("div");
        row.className = "drive-assign-row";
        row.addEventListener("click", () => openDriveAssignment(a.id));

        const statusBadge = a.status === "open"
          ? `<span class="drive-status-pill status-open">Đang mở</span>`
          : `<span class="drive-status-pill status-closed">Đã đóng</span>`;

        let rightHtml = "";
        if (isTeacher) {
          const simTag = Number(a.similarity_pair_count || 0) > 0
            ? `<span class="badge-sim-table">${a.similarity_pair_count} cặp trùng</span>`
            : "";
          rightHtml = `
            ${simTag}
            <span class="drive-meta-pill">Đã nộp: ${Number(a.submitted_count || 0)}/${Number(a.enrolled_count || 0)}</span>
            <span class="table-btn">Mở chấm bài →</span>
          `;
        } else {
          const ms = a.my_submission;
          if (!ms) {
            rightHtml = `<span class="drive-meta-pill">Chưa nộp bài</span><span class="table-btn">Nộp bài →</span>`;
          } else {
            const stMeta = DRIVE_SUBMISSION_STATUS_META[ms.submission_status] || DRIVE_SUBMISSION_STATUS_META.submitted;
            const aiTag = (!ms.ai_hidden_by_teacher && ms.ai_probability !== null && ms.ai_probability !== undefined)
              ? `<span class="drive-meta-pill">${(Number(ms.ai_probability) * 100).toFixed(1)}% AI</span>`
              : "";
            rightHtml = `
              ${aiTag}
              <span class="review-status-pill ${stMeta.cls}">v${ms.version_number} · ${stMeta.label}</span>
              <span class="table-btn">Xem chi tiết →</span>
            `;
          }
        }

        row.innerHTML = `
          <div class="drive-assign-row-main">
            <div class="drive-assign-row-title">
              <span>${escapeHtml(a.title)}</span>
              ${statusBadge}
            </div>
            <div class="drive-assign-row-meta">
              <span>Hạn nộp: ${escapeHtml(a.due_at || "Không giới hạn")}</span>
              <span>•</span>
              <span>${escapeHtml(a.preset_label || `${getPresetShortLabel(a.strictness_preset)} (${Math.round(Number(a.threshold || 0.5) * 100)}%)`)}</span>
              ${a.allow_resubmit ? "<span>• Cho nộp lại bản sửa</span>" : ""}
            </div>
          </div>
          <div class="drive-assign-row-right">${rightHtml}</div>
        `;
        listEl.appendChild(row);
      });
    }
  }

  // Bảng sĩ số sinh viên (chỉ Giảng viên thấy)
  const rosterCard = el("drive-roster-card");
  const rosterTbody = el("drive-roster-tbody");
  const students = Array.isArray(c.students) ? c.students : [];
  if (rosterCard && rosterTbody) {
    rosterCard.classList.toggle("hidden", !isTeacher);
    if (el("drive-roster-title")) el("drive-roster-title").textContent = `Danh Sách Sinh Viên Đã Tham Gia (${students.length})`;
    if (students.length === 0) {
      rosterTbody.innerHTML = `<tr><td colspan="6" class="text-center" style="padding:18px;color:var(--text-muted);">Chưa có sinh viên nào tham gia. Hãy gửi mã <code>${escapeHtml(c.join_code || "")}</code> cho lớp.</td></tr>`;
    } else {
      rosterTbody.innerHTML = students.map((st, idx) => `
        <tr>
          <td class="table-num-cell">${idx + 1}</td>
          <td class="table-num-cell"><code>${escapeHtml(st.academic_code || "--")}</code></td>
          <td><b>${escapeHtml(st.full_name || "")}</b></td>
          <td>${escapeHtml(st.email || "")}</td>
          <td>${escapeHtml(st.class_name || "--")}</td>
          <td class="table-num-cell">${escapeHtml(st.enrolled_at || "")}</td>
        </tr>
      `).join("");
    }
  }
}

async function openDriveAssignment(assignmentId) {
  setDriveView("assignment");
  setDriveSelectedFile(null);
  const txtInput = document.getElementById("drive-sv-text-input");
  if (txtInput) txtInput.value = "";

  try {
    const res = await fetch(`${API_BASE}/api/v1/assignments/${assignmentId}`, { headers: getAuthHeaders() });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(extractApiError(data, "Không thể mở đợt bài tập."));
    _driveActiveAssignment = data;
    renderDriveAssignmentDetail(data);
  } catch (err) {
    showToast(err.message || "Lỗi tải chi tiết đợt bài tập.", "error");
    setDriveView(_driveActiveCourse ? "course" : "courses");
  }
}

function renderDriveAssignmentDetail(a) {
  const isTeacher = isTeacherRole(currentUser);
  const el = (id) => document.getElementById(id);
  _driveDeleteArmedAssignmentId = null;
  const delSpan = el("btn-drive-delete-assignment")?.querySelector("span");
  if (delSpan) delSpan.textContent = "Xóa đợt nộp";

  if (el("drive-crumb-parent-course")) el("drive-crumb-parent-course").textContent = a.course_code || "Lớp học";
  if (el("drive-crumb-assign-title")) el("drive-crumb-assign-title").textContent = a.title || "Đợt bài tập";
  if (el("drive-ad-title")) el("drive-ad-title").textContent = a.title || "";
  if (el("drive-ad-instructions")) {
    el("drive-ad-instructions").textContent = a.instructions || "Nộp tệp bài làm (.DOCX, .PDF, .TXT hoặc ảnh) vào thư mục đợt bài tập này.";
  }

  const stPill = el("drive-ad-status-pill");
  if (stPill) {
    stPill.textContent = a.status === "open" ? "Đang mở nộp" : "Đã đóng";
    stPill.className = `drive-status-pill ${a.status === "open" ? "status-open" : "status-closed"}`;
  }
  if (el("drive-ad-due-pill")) el("drive-ad-due-pill").textContent = `Hạn nộp: ${a.due_at || "Không giới hạn"}`;
  if (el("drive-ad-preset-pill")) {
    const presetDesc = a.preset_label || `${getPresetShortLabel(a.strictness_preset)} (${Math.round(Number(a.threshold || 0.5) * 100)}%)`;
    el("drive-ad-preset-pill").textContent = `Kiểm tra AI: ${presetDesc}`;
  }

  if (el("drive-ad-teacher-actions")) el("drive-ad-teacher-actions").classList.toggle("hidden", !isTeacher);
  if (el("btn-drive-toggle-status")) el("btn-drive-toggle-status").textContent = a.status === "open" ? "Đóng đợt nộp" : "Mở lại đợt nộp";
  if (el("btn-drive-toggle-see-ai")) el("btn-drive-toggle-see-ai").textContent = a.allow_student_see_ai ? "Ẩn % AI với SV" : "Hiện % AI cho SV";

  if (el("drive-student-assign-panel")) el("drive-student-assign-panel").classList.toggle("hidden", isTeacher);
  if (el("drive-teacher-assign-panel")) el("drive-teacher-assign-panel").classList.toggle("hidden", !isTeacher);

  if (isTeacher) {
    renderDriveTeacherAssignmentView(a);
  } else {
    renderDriveStudentAssignmentView(a);
  }
}

function renderDriveStudentAssignmentView(a) {
  const el = (id) => document.getElementById(id);
  const latest = a.latest_submission;
  const versions = Array.isArray(a.my_submissions) ? a.my_submissions : [];

  const latestCard = el("drive-student-latest-card");
  const submitCard = el("drive-student-submit-card");
  const versionsCard = el("drive-student-versions-card");

  if (latest && latestCard) {
    latestCard.classList.remove("hidden");
    const stMeta = DRIVE_SUBMISSION_STATUS_META[latest.submission_status] || DRIVE_SUBMISSION_STATUS_META.submitted;
    const badge = el("drive-sv-latest-badge");
    if (badge) {
      badge.textContent = stMeta.label;
      badge.className = `review-status-pill ${stMeta.cls}`;
    }

    const aiDisplay = latest.ai_hidden_by_teacher
      ? `<span style="font-size:13px;color:var(--text-sub);font-weight:500;">Giảng viên đang tạm ẩn điểm % AI</span>`
      : `${(Number(latest.ai_probability || 0) * 100).toFixed(1)}% AI <span style="font-size:12px;color:var(--text-sub);font-weight:500;">(${escapeHtml(latest.verdict || "")})</span>`;

    const feedbackHtml = (latest.teacher_feedback || latest.teacher_grade)
      ? `
        <div class="drive-feedback-box">
          <div style="font-weight:700;margin-bottom:4px;">
            Phản hồi của Giảng viên ${latest.reviewed_by ? `(${escapeHtml(latest.reviewed_by)})` : ""}
            ${latest.teacher_grade ? ` • Điểm tham khảo: <span style="font-family:var(--font-mono);">${escapeHtml(latest.teacher_grade)}</span>` : ""}
          </div>
          <div>${escapeHtml(latest.teacher_feedback || "Đã ghi nhận trạng thái duyệt.")}</div>
        </div>
      `
      : "";

    const actionBtns = [
      `<button type="button" class="btn-action-pill" data-submission-id="${Number(latest.id)}" data-filename="${escapeHtml(latest.original_filename || "")}" onclick="downloadDriveSubmissionFromBtn(this)">Tải tệp gốc (v${latest.version_number})</button>`,
    ];
    if (!latest.ai_hidden_by_teacher && latest.scan_id) {
      actionBtns.push(`<button type="button" class="btn-action-pill" onclick="viewHistoryItem(${latest.scan_id}, { fromDrive: true })">Xem phân tích XAI từng câu</button>`);
      actionBtns.push(`<button type="button" class="btn-action-pill" onclick="downloadPdf(${latest.scan_id})">Tải Biên bản PDF + QR</button>`);
    }
    if (!latest.ai_hidden_by_teacher && latest.has_previous_version) {
      actionBtns.push(`<button type="button" class="btn-action-pill" onclick="openDriveDiffModal(${latest.id})">So sánh thay đổi v${latest.version_number - 1} → v${latest.version_number}</button>`);
    }

    el("drive-sv-latest-body").innerHTML = `
      <div class="drive-sv-summary-grid">
        <div class="drive-sv-stat-box">
          <span class="drive-sv-stat-label">Tệp đã nộp (Phiên bản v${latest.version_number})</span>
          <div class="drive-sv-stat-val">${escapeHtml(latest.original_filename)}</div>
          <div class="drive-table-submeta">${formatBytesHuman(latest.file_size_bytes)} • ${escapeHtml(latest.submitted_at || "")} ${latest.is_late ? "• Nộp muộn" : "• Đúng hạn"}</div>
        </div>
        <div class="drive-sv-stat-box">
          <span class="drive-sv-stat-label">Kết quả rà soát AI (Tham khảo)</span>
          <div class="drive-sv-stat-val">${aiDisplay}</div>
          <div class="drive-table-submeta">${Number(latest.word_count || 0)} từ ${latest.audit_code ? `• Mã: ${escapeHtml(latest.audit_code)}` : ""}</div>
        </div>
      </div>
      ${feedbackHtml}
      <div class="drive-action-strip">${actionBtns.join("")}</div>
    `;
  } else if (latestCard) {
    latestCard.classList.add("hidden");
  }

  // Điều khiển thẻ Nộp bài / Nộp lại
  const canSubmit = a.status === "open" && (!latest || a.allow_resubmit);
  if (submitCard) {
    submitCard.classList.toggle("hidden", !canSubmit);
    if (canSubmit) {
      const nextVer = latest ? Number(latest.version_number || 1) + 1 : 1;
      if (el("drive-sv-submit-heading")) {
        el("drive-sv-submit-heading").textContent = latest
          ? `Nộp Lại Bản Chỉnh Sửa (Phiên bản v${nextVer})`
          : "Nộp Bài Vào Thư Mục Đợt Nộp";
      }
      if (el("drive-sv-submit-btn-text")) {
        el("drive-sv-submit-btn-text").textContent = latest ? `Nộp Phiên Bản v${nextVer}` : "Nộp Bài Vào Lớp";
      }
    }
  }

  // Lịch sử phiên bản v1, v2...
  if (versionsCard) {
    versionsCard.classList.toggle("hidden", versions.length <= 1);
    if (versions.length > 1) {
      el("drive-sv-versions-list").innerHTML = versions.map((v) => {
        const aiTxt = (!v.ai_hidden_by_teacher && v.ai_probability !== null && v.ai_probability !== undefined)
          ? `${(Number(v.ai_probability) * 100).toFixed(1)}% AI`
          : "Ẩn điểm AI";
        return `
          <div class="drive-version-item">
            <div>
              <b>Phiên bản v${v.version_number}</b> — ${escapeHtml(v.original_filename)}
              <div class="drive-table-submeta">${escapeHtml(v.submitted_at || "")} • ${aiTxt}</div>
            </div>
            <div class="drive-action-strip">
              <button type="button" class="table-btn" data-submission-id="${Number(v.id)}" data-filename="${escapeHtml(v.original_filename || "")}" onclick="downloadDriveSubmissionFromBtn(this)">Tải tệp</button>
              ${!v.ai_hidden_by_teacher && v.has_previous_version ? `<button type="button" class="table-btn" onclick="openDriveDiffModal(${v.id})">So sánh v${v.version_number - 1}→v${v.version_number}</button>` : ""}
              ${!v.ai_hidden_by_teacher && v.scan_id ? `<button type="button" class="table-btn" onclick="viewHistoryItem(${v.scan_id}, { fromDrive: true })">XAI</button>` : ""}
            </div>
          </div>
        `;
      }).join("");
    }
  }
}

function renderDriveTeacherAssignmentView(a) {
  const el = (id) => document.getElementById(id);
  const subs = Array.isArray(a.submissions) ? a.submissions : [];
  const notSub = Array.isArray(a.not_submitted_students) ? a.not_submitted_students : [];
  const simPairs = Array.isArray(a.similarity_pairs) ? a.similarity_pairs : [];

  if (el("dkpi-progress")) el("dkpi-progress").textContent = `${Number(a.submitted_count || 0)}/${Number(a.enrolled_count || 0)}`;
  if (el("dkpi-high")) el("dkpi-high").textContent = Number(a.high_risk_count || 0);
  if (el("dkpi-mod")) el("dkpi-mod").textContent = Number(a.moderate_risk_count || 0);
  if (el("dkpi-safe")) el("dkpi-safe").textContent = Number(a.safe_count || 0);
  if (el("dkpi-bypass")) el("dkpi-bypass").textContent = Number(a.bypass_count || 0);
  if (el("dkpi-sim")) el("dkpi-sim").textContent = simPairs.length;

  const simCard = el("drive-sim-card");
  const simList = el("drive-sim-list");
  if (simCard && simList) {
    if (simPairs.length > 0) {
      simCard.classList.remove("hidden");
      if (el("drive-sim-count")) el("drive-sim-count").textContent = `${simPairs.length} cặp`;
      simList.innerHTML = simPairs.map((p) => {
        const cmpBtn = (p.scan_id_a && p.scan_id_b)
          ? `<button type="button" class="table-btn" onclick="openCompareWithScanIds(${Number(p.scan_id_a)}, ${Number(p.scan_id_b)})">So sánh 2 bài</button>`
          : "";
        return `
          <div class="sim-pair-row">
            <div class="sim-pair-info">
              <div class="sim-pair-names"><b>${escapeHtml(p.student_a || "")}</b> ↔ <b>${escapeHtml(p.student_b || "")}</b></div>
              <div class="sim-pair-reason">${escapeHtml(p.reason || "")} (${Number(p.shared_word_count || 0)} từ chung)</div>
            </div>
            <div class="sim-pair-actions">
              <span class="sim-pct-badge ${p.level === "critical" ? "level-critical" : "level-high"}">${Number(p.similarity_pct || 0).toFixed(1)}%</span>
              ${cmpBtn}
            </div>
          </div>
        `;
      }).join("");
    } else {
      simCard.classList.add("hidden");
      simList.innerHTML = "";
    }
  }

  renderDriveSubmissionsTableRows(a);

  const nsCard = el("drive-not-submitted-card");
  const nsTbody = el("drive-not-submitted-tbody");
  if (nsCard && nsTbody) {
    nsCard.classList.toggle("hidden", notSub.length === 0);
    if (el("drive-not-submitted-title")) el("drive-not-submitted-title").textContent = `Sinh Viên Chưa Nộp Bài (${notSub.length})`;
    nsTbody.innerHTML = notSub.map((st, idx) => `
      <tr>
        <td class="table-num-cell">${idx + 1}</td>
        <td class="table-num-cell"><code>${escapeHtml(st.student_code || "--")}</code></td>
        <td><b>${escapeHtml(st.student_name || "")}</b></td>
        <td>${escapeHtml(st.student_email || "")}</td>
        <td>${escapeHtml(st.student_class || "--")}</td>
      </tr>
    `).join("");
  }
}

function normalizeViFold(str) {
  return String(str || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .toLowerCase()
    .trim();
}

function renderDriveSubmissionsTableRows(a) {
  const el = (id) => document.getElementById(id);
  const tbody = el("drive-submissions-tbody");
  if (!tbody) return;
  const subs = Array.isArray(a?.submissions) ? a.submissions : [];
  const rawQuery = (el("drive-sub-search-input")?.value || "").trim();
  const foldQuery = normalizeViFold(rawQuery);
  const statusFilter = el("drive-sub-filter-status")?.value || "all";
  const riskFilter = el("drive-sub-filter-risk")?.value || "all";
  const hasFilter = Boolean(foldQuery || statusFilter !== "all" || riskFilter !== "all");

  const filtered = subs.filter((s) => {
    if (statusFilter !== "all" && (s.submission_status || "submitted") !== statusFilter) {
      return false;
    }
    if (riskFilter === "bypass") {
      if (!s.has_bypass_warning) return false;
    } else if (riskFilter !== "all" && (s.risk_level || "safe") !== riskFilter) {
      return false;
    }
    if (foldQuery) {
      const hay = normalizeViFold(
        `${s.student_name || ""} ${s.student_code || ""} ${s.student_class || ""} ${s.student_email || ""} ${s.original_filename || ""}`
      );
      if (!hay.includes(foldQuery)) return false;
    }
    return true;
  });

  const countEl = el("drive-sub-filter-count");
  if (countEl) {
    countEl.textContent = hasFilter ? `Hiển thị ${filtered.length}/${subs.length} bài` : `${subs.length} bài nộp`;
  }
  el("btn-drive-sub-reset-filter")?.classList.toggle("hidden", !hasFilter);

  if (subs.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" class="text-center" style="padding:22px;color:var(--text-muted);">Chưa có sinh viên nào nộp bài cho đợt này.</td></tr>`;
    return;
  }
  if (filtered.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" class="text-center" style="padding:22px;color:var(--text-muted);">Không có bài nộp nào khớp với điều kiện tìm kiếm / bộ lọc hiện tại.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered.map((s) => {
    const riskCls = s.risk_level === "high" ? "risk-high" : s.risk_level === "moderate" ? "risk-moderate" : "risk-safe";
    const riskDot = s.risk_level === "high" ? "ui-dot-red" : s.risk_level === "moderate" ? "ui-dot-amber" : "ui-dot-green";
    const riskTxt = s.risk_level === "high" ? "Nguy cơ cao" : s.risk_level === "moderate" ? "Cần xem xét" : "An toàn";
    const stMeta = DRIVE_SUBMISSION_STATUS_META[s.submission_status] || DRIVE_SUBMISSION_STATUS_META.submitted;
    const bpBadge = s.has_bypass_warning ? `<span class="badge-bypass-table">Bypass</span>` : "";
    const lateTag = s.is_late ? `<span class="badge-bypass-table">Muộn</span>` : "";

    return `
      <tr>
        <td>
          <b>${escapeHtml(s.student_name || "Sinh viên")}</b> ${bpBadge}
          <div class="drive-table-submeta">MSSV: <code>${escapeHtml(s.student_code || "--")}</code> • ${escapeHtml(s.student_class || "")}</div>
        </td>
        <td>
          <div><b>v${s.version_number}</b> · ${escapeHtml(s.original_filename || "")} ${lateTag}</div>
          <div class="drive-table-submeta">${Number(s.word_count || 0)} từ • ${escapeHtml(s.submitted_at || "")}</div>
        </td>
        <td class="table-num-cell">
          <div><b style="font-family:var(--font-mono);">${s.ai_probability !== null && s.ai_probability !== undefined ? `${(Number(s.ai_probability) * 100).toFixed(1)}%` : "--"}</b></div>
          <span class="risk-pill ${riskCls}" style="margin-top:3px;"><span class="ui-dot ${riskDot}"></span>${riskTxt}</span>
        </td>
        <td>
          <span class="review-status-pill ${stMeta.cls}">${stMeta.label}</span>
          ${s.teacher_grade ? `<div class="drive-table-submeta">Điểm: <b>${escapeHtml(s.teacher_grade)}</b></div>` : ""}
          ${s.teacher_feedback ? `<div class="drive-table-submeta" title="${escapeHtml(s.teacher_feedback)}">${escapeHtml(s.teacher_feedback.slice(0, 48))}${s.teacher_feedback.length > 48 ? "..." : ""}</div>` : ""}
        </td>
        <td class="table-actions-cell">
          <div class="table-actions-inline" style="flex-wrap:wrap;justify-content:flex-end;">
            <button type="button" class="table-btn" data-submission-id="${Number(s.id)}" data-filename="${escapeHtml(s.original_filename || "")}" onclick="downloadDriveSubmissionFromBtn(this)" title="Tải tệp gốc của sinh viên">Tệp gốc</button>
            ${s.has_previous_version ? `<button type="button" class="table-btn" onclick="openDriveDiffModal(${s.id})" title="So sánh với phiên bản trước">So sánh v${s.version_number - 1}→v${s.version_number}</button>` : ""}
            ${s.scan_id ? `<button type="button" class="table-btn" onclick="viewHistoryItem(${s.scan_id}, { fromDrive: true })">${UI_SVG.eye}<span>XAI</span></button>` : ""}
            ${s.scan_id ? `<button type="button" class="table-btn" onclick="downloadPdf(${s.scan_id})">${UI_SVG.pdf}<span>PDF</span></button>` : ""}
            <button type="button" class="table-btn" style="font-weight:700;" onclick="openDriveReviewModal(${s.id})">Chấm duyệt</button>
          </div>
        </td>
      </tr>
    `;
  }).join("");
}

async function submitDriveStudentAssignment() {
  const a = _driveActiveAssignment;
  if (!a) return;
  const textVal = (document.getElementById("drive-sv-text-input")?.value || "").trim();
  if (!_driveSelectedFile && textVal.length < 30) {
    showToast("Vui lòng chọn tệp bài làm (.DOCX, .PDF, .TXT, ảnh) hoặc dán nội dung >= 30 ký tự.", "warning");
    return;
  }

  const btn = document.getElementById("btn-drive-sv-submit");
  const sp = document.getElementById("drive-sv-submit-spinner");
  if (btn) btn.disabled = true;
  if (sp) sp.classList.remove("hidden");

  try {
    const fd = new FormData();
    if (_driveSelectedFile) {
      fd.append("file", _driveSelectedFile);
    } else {
      fd.append("text", textVal);
      fd.append("title", a.title || "bai_nop");
    }
    const res = await fetch(`${API_BASE}/api/v1/assignments/${a.id}/submit`, {
      method: "POST",
      headers: getAuthHeaders(),
      body: fd,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Không thể nộp bài.");
    showToast(data.message || "Đã nộp bài thành công!", "success");
    setDriveSelectedFile(null);
    if (typeof loadNotificationsSummary === "function") loadNotificationsSummary();
    const txtEl = document.getElementById("drive-sv-text-input");
    if (txtEl) txtEl.value = "";
    await openDriveAssignment(a.id);
  } catch (err) {
    showToast(err.message || "Lỗi nộp bài.", "error");
  } finally {
    if (btn) btn.disabled = false;
    if (sp) sp.classList.add("hidden");
  }
}

async function patchDriveAssignment(assignmentId, patch, successMsg) {
  try {
    const res = await fetch(`${API_BASE}/api/v1/assignments/${assignmentId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json", ...getAuthHeaders() },
      body: JSON.stringify(patch),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Không thể cập nhật đợt bài tập.");
    showToast(successMsg || "Đã cập nhật đợt bài tập.", "success");
    if (data.assignment) {
      _driveActiveAssignment = data.assignment;
      renderDriveAssignmentDetail(data.assignment);
    }
  } catch (err) {
    showToast(err.message || "Lỗi cập nhật đợt bài tập.", "error");
  }
}

window.downloadDriveSubmissionFromBtn = function(btn) {
  if (!btn || !btn.dataset) return;
  const subId = Number(btn.dataset.submissionId || 0);
  const fname = btn.dataset.filename || "";
  if (subId > 0) {
    window.downloadDriveSubmissionFile(subId, fname);
  }
};

window.downloadDriveSubmissionFile = async function(submissionId, fallbackName) {
  try {
    const res = await fetch(`${API_BASE}/api/v1/submissions/${submissionId}/download`, {
      headers: getAuthHeaders(),
    });
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || "Không thể tải tệp gốc.");
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fallbackName || `bai_nop_${submissionId}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
  } catch (err) {
    showToast(err.message || "Lỗi tải tệp bài nộp.", "error");
  }
};

async function downloadDriveAssignmentExport(assignmentId, fmt) {
  try {
    const res = await fetch(`${API_BASE}/api/v1/assignments/${assignmentId}/export?format=${fmt}`, {
      headers: getAuthHeaders(),
    });
    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || "Không thể xuất dữ liệu đợt nộp.");
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const ext = fmt === "zip" ? "zip" : fmt === "csv" ? "csv" : "xlsx";
    a.download = `VeriText_DotNop_${assignmentId}.${ext}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    showToast(`Đã tải xuống tệp .${ext.toUpperCase()} thành công.`, "success");
  } catch (err) {
    showToast(err.message || "Lỗi xuất báo cáo đợt nộp.", "error");
  }
}

window.openDriveReviewModal = function(submissionId) {
  const subs = _driveActiveAssignment?.submissions || [];
  const sub = subs.find((s) => Number(s.id) === Number(submissionId));
  if (!sub) return;
  document.getElementById("drive-review-sub-id").value = String(sub.id);
  document.getElementById("drive-review-modal-title").textContent = `Phê Duyệt Bài Nộp (v${sub.version_number})`;
  document.getElementById("drive-review-student-meta").innerHTML = `
    <b>${escapeHtml(sub.student_name)}</b> (MSSV: <code>${escapeHtml(sub.student_code || "--")}</code>) •
    Tệp: <b>${escapeHtml(sub.original_filename)}</b> •
    Tham khảo AI: <b style="font-family:var(--font-mono);">${(Number(sub.ai_probability || 0) * 100).toFixed(1)}%</b>
  `;
  document.getElementById("drive-review-status").value = sub.submission_status || "approved";
  document.getElementById("drive-review-grade").value = sub.teacher_grade || "";
  document.getElementById("drive-review-feedback").value = sub.teacher_feedback || "";
  openDriveModal("drive-review-modal");
};

window.openDriveDiffModal = async function(submissionId) {
  const body = document.getElementById("drive-diff-modal-body");
  const title = document.getElementById("drive-diff-modal-title");
  if (body) body.innerHTML = `<div class="drive-state-box"><div class="spinner" style="margin:0 auto 8px auto;"></div><div>Đang đối chiếu hai phiên bản bài nộp...</div></div>`;
  openDriveModal("drive-diff-modal");

  try {
    const res = await fetch(`${API_BASE}/api/v1/submissions/${submissionId}/diff-previous`, {
      headers: getAuthHeaders(),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Không thể đối chiếu phiên bản.");
    const ov = data.old_version;
    const nv = data.new_version;
    const cmp = data.comparison || {};
    const oldPct = (Number(ov.ai_probability || 0) * 100).toFixed(1);
    const newPct = (Number(nv.ai_probability || 0) * 100).toFixed(1);
    const deltaPct = (Number(nv.ai_probability || 0) - Number(ov.ai_probability || 0)) * 100;
    const deltaSign = deltaPct > 0 ? "+" : "";

    if (title) title.textContent = `Đối Chiếu v${ov.version_number} → v${nv.version_number} (${data.student_name || "Sinh viên"})`;

    const diffs = Array.isArray(cmp.diff_items) ? cmp.diff_items.slice(0, 40) : [];
    const statusMap = {
      improved: { lbl: "Đã viết lại & giảm AI", cls: "diff-improved" },
      modified_safe: { lbl: "Đã chỉnh sửa (tự nhiên)", cls: "diff-improved" },
      still_risk: { lbl: "Đã sửa nhưng vẫn nghi AI", cls: "diff-risk" },
      unchanged_risk: { lbl: "Giữ nguyên câu nghi AI", cls: "diff-risk" },
      unchanged_safe: { lbl: "Giữ nguyên (tự nhiên)", cls: "diff-added" },
      added_safe: { lbl: "Mới thêm (tự nhiên)", cls: "diff-added" },
      added_risk: { lbl: "Mới thêm (nghi AI)", cls: "diff-risk" },
      removed: { lbl: "Đã lược bỏ khỏi bản cũ", cls: "diff-added" },
    };
    const diffListHtml = diffs.length === 0
      ? `<div class="drive-state-box">Không có chênh lệch câu đáng kể giữa 2 phiên bản.</div>`
      : diffs.map((d) => {
          const meta = statusMap[d.status] || statusMap.unchanged_safe;
          let scoreTag = "";
          if (d.old_ai_pct !== null && d.old_ai_pct !== undefined && d.new_ai_pct !== null && d.new_ai_pct !== undefined) {
            const dSign = Number(d.delta_pct || 0) > 0 ? "+" : "";
            scoreTag = ` • ${d.old_ai_pct}% → ${d.new_ai_pct}% (${dSign}${d.delta_pct}%)`;
          } else if (d.new_ai_pct !== null && d.new_ai_pct !== undefined) {
            scoreTag = ` • Bản mới: ${d.new_ai_pct}% AI`;
          } else if (d.old_ai_pct !== null && d.old_ai_pct !== undefined) {
            scoreTag = ` • Bản cũ: ${d.old_ai_pct}% AI`;
          }
          const bodySent = (d.old_sentence && d.new_sentence && d.old_sentence !== d.new_sentence)
            ? `
              <div class="diff-pair-grid">
                <div class="diff-side-box"><span class="diff-side-label">Bản cũ (v${ov.version_number})</span>${escapeHtml(d.old_sentence)}</div>
                <div class="diff-side-box"><span class="diff-side-label">Bản mới (v${nv.version_number})</span>${escapeHtml(d.new_sentence)}</div>
              </div>
            `
            : `<div>${escapeHtml(d.new_sentence || d.old_sentence || "")}</div>`;
          return `
            <div class="drive-diff-sent-item ${meta.cls}">
              <div style="font-size:11.5px;font-weight:700;color:var(--text-sub);margin-bottom:5px;">${meta.lbl}${scoreTag}</div>
              ${bodySent}
            </div>
          `;
        }).join("");

    if (body) {
      body.innerHTML = `
        <div class="drive-diff-kpi-grid">
          <div class="drive-sv-stat-box">
            <span class="drive-sv-stat-label">Bản cũ (v${ov.version_number})</span>
            <div class="drive-sv-stat-val">${oldPct}% AI</div>
            <div class="drive-table-submeta">${ov.word_count} từ • ${escapeHtml(ov.filename)}</div>
          </div>
          <div class="drive-sv-stat-box">
            <span class="drive-sv-stat-label">Bản mới (v${nv.version_number})</span>
            <div class="drive-sv-stat-val">${newPct}% AI</div>
            <div class="drive-table-submeta">${nv.word_count} từ • ${escapeHtml(nv.filename)}</div>
          </div>
          <div class="drive-sv-stat-box">
            <span class="drive-sv-stat-label">Biến động % AI</span>
            <div class="drive-sv-stat-val" style="color:${deltaPct <= 0 ? "#059669" : "#DC2626"};">${deltaSign}${deltaPct.toFixed(1)}%</div>
            <div class="drive-table-submeta">${deltaPct < 0 ? "Đã giảm dấu hiệu AI" : deltaPct > 0 ? "Tăng dấu hiệu AI" : "Không đổi"}</div>
          </div>
          <div class="drive-sv-stat-box">
            <span class="drive-sv-stat-label">Câu cải thiện</span>
            <div class="drive-sv-stat-val">${Number(cmp.improved_count || 0)}</div>
            <div class="drive-table-submeta">Còn nghi vấn: ${Number(cmp.remaining_risk_count || 0)}</div>
          </div>
        </div>
        <div style="display:flex;flex-direction:column;gap:8px;">${diffListHtml}</div>
      `;
    }
  } catch (err) {
    if (body) body.innerHTML = `<div class="drive-state-box">${escapeHtml(err.message || "Lỗi đối chiếu phiên bản.")}</div>`;
  }
};


// ==============================================================================
// P0.3: NỐI TỰ KIỂM TRA -> NỘP THẲNG VÀO ĐỢT BÀI TẬP & THÔNG BÁO UNREAD BADGE
// ==============================================================================

function resetNotificationsUI() {
  const wrap = document.getElementById("notif-nav-wrap");
  const navBadge = document.getElementById("nav-classroom-badge");
  const bellBadge = document.getElementById("nav-notif-badge");
  const dropdown = document.getElementById("notif-dropdown");
  if (wrap) wrap.classList.add("hidden");
  if (navBadge) navBadge.classList.add("hidden");
  if (bellBadge) bellBadge.classList.add("hidden");
  if (dropdown) dropdown.classList.add("hidden");
}

async function loadNotificationsSummary() {
  if (!currentUser || !currentUser.id) {
    resetNotificationsUI();
    return;
  }
  const wrap = document.getElementById("notif-nav-wrap");
  const navBadge = document.getElementById("nav-classroom-badge");
  const bellBadge = document.getElementById("nav-notif-badge");
  const listEl = document.getElementById("notif-dropdown-list");
  if (wrap) wrap.classList.remove("hidden");

  try {
    const res = await fetch(`${API_BASE}/api/v1/notifications/summary`, { headers: getAuthHeaders() });
    if (!res.ok) return;
    const data = await res.json();
    const cnt = Number(data.badge_count || 0);
    const badgeTxt = cnt > 99 ? "99+" : String(cnt);
    if (navBadge) {
      navBadge.textContent = badgeTxt;
      navBadge.classList.toggle("hidden", cnt <= 0);
    }
    if (bellBadge) {
      bellBadge.textContent = badgeTxt;
      bellBadge.classList.toggle("hidden", cnt <= 0);
    }

    if (listEl) {
      const items = Array.isArray(data.items) ? data.items : [];
      if (items.length === 0) {
        listEl.innerHTML = `<div style="padding:18px 14px;text-align:center;font-size:12.5px;color:var(--text-muted);">Không có thông báo mới cần xử lý.</div>`;
      } else {
        const dotMap = { danger: "ui-dot-red", warning: "ui-dot-amber", success: "ui-dot-green", info: "ui-dot-blue" };
        listEl.innerHTML = "";
        items.forEach((it) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "notif-item-btn";
          const dotCls = dotMap[it.tone] || "ui-dot-blue";
          btn.innerHTML = `
            <div class="notif-item-top"><span class="ui-dot ${dotCls}"></span><span>${escapeHtml(it.title || "")}</span></div>
            <div class="notif-item-sub">${escapeHtml(it.subtitle || "")}</div>
            ${it.timestamp ? `<div class="notif-item-time">${escapeHtml(it.timestamp)}</div>` : ""}
          `;
          btn.addEventListener("click", () => {
            document.getElementById("notif-dropdown")?.classList.add("hidden");
            document.querySelector('[data-tab="tab-classroom"]')?.click();
            applyClassroomSubMode("drive");
            if (it.assignment_id) {
              openDriveAssignment(it.assignment_id);
            } else if (it.course_id) {
              openDriveCourse(it.course_id);
            }
          });
          listEl.appendChild(btn);
        });
      }
    }
  } catch (_) {}
}

(function initP03NotificationsAndQuickSubmit() {
  const bellBtn = document.getElementById("btn-open-notifications");
  const dropdown = document.getElementById("notif-dropdown");
  bellBtn?.addEventListener("click", (e) => {
    e.stopPropagation();
    if (!dropdown) return;
    const willOpen = dropdown.classList.contains("hidden");
    dropdown.classList.toggle("hidden", !willOpen);
    if (willOpen) loadNotificationsSummary();
  });
  document.getElementById("btn-refresh-notifs")?.addEventListener("click", (e) => {
    e.stopPropagation();
    loadNotificationsSummary();
  });
  document.addEventListener("click", (e) => {
    if (dropdown && !dropdown.classList.contains("hidden")) {
      const wrap = document.getElementById("notif-nav-wrap");
      if (wrap && !wrap.contains(e.target)) {
        dropdown.classList.add("hidden");
      }
    }
  });

  // Nút "Nộp bản này vào bài tập..." ngay trên kết quả Tự kiểm tra (Sinh viên)
  document.getElementById("btn-submit-scan-to-drive")?.addEventListener("click", async () => {
    if (!currentUser || currentUser.role !== "student") {
      showToast("Tính năng nộp bài chỉ áp dụng cho tài khoản Sinh viên.", "warning");
      return;
    }
    if (!currentScanId) {
      showToast("Chưa có lượt tự kiểm tra nào được lưu để nộp bài.", "warning");
      return;
    }
    const sel = document.getElementById("drive-qs-assignment-select");
    const infoBox = document.getElementById("drive-qs-source-info");
    const confirmBtn = document.getElementById("btn-drive-qs-confirm");
    if (infoBox) {
      const srcLabel = currentUploadedFile
        ? `Tệp gốc đính kèm: <b>${escapeHtml(currentUploadedFile.name)}</b>`
        : `Lượt tự kiểm tra <b>#${currentScanId}</b> (${(textInput?.value || "").trim().split(/\s+/).filter(Boolean).length} từ)`;
      infoBox.innerHTML = `Nguồn nộp bài: ${srcLabel}`;
    }
    if (sel) sel.innerHTML = `<option value="">Đang tải danh sách đợt bài tập đang mở...</option>`;
    if (confirmBtn) confirmBtn.disabled = true;
    openDriveModal("drive-quick-submit-modal");

    try {
      const res = await fetch(`${API_BASE}/api/v1/assignments/open-for-submit`, { headers: getAuthHeaders() });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Không tải được danh sách đợt bài tập.");
      const assigns = Array.isArray(data.assignments) ? data.assignments : [];
      if (assigns.length === 0) {
        if (sel) sel.innerHTML = `<option value="">Chưa có đợt bài tập nào đang mở — hãy nhập mã lớp trước</option>`;
        if (confirmBtn) confirmBtn.disabled = true;
        return;
      }
      if (sel) {
        sel.innerHTML = assigns.map((a) => {
          const verHint = a.latest_version > 0 ? `Nộp lại v${a.next_version}` : "Nộp mới v1";
          return `<option value="${a.id}">[${escapeHtml(a.course_code)}] ${escapeHtml(a.title)} (${verHint})</option>`;
        }).join("");
      }
      if (confirmBtn) confirmBtn.disabled = false;
    } catch (err) {
      if (sel) sel.innerHTML = `<option value="">${escapeHtml(err.message || "Lỗi tải danh sách")}</option>`;
      showToast(err.message || "Lỗi tải danh sách đợt bài tập.", "error");
    }
  });

  document.getElementById("drive-quick-submit-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const aid = Number(document.getElementById("drive-qs-assignment-select")?.value || 0);
    if (!aid || !currentScanId) return;
    const btn = document.getElementById("btn-drive-qs-confirm");
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Đang nộp & chấm bài...";
    }
    try {
      const fd = new FormData();
      if (currentUploadedFile) {
        fd.append("file", currentUploadedFile);
      } else {
        fd.append("source_scan_id", String(currentScanId));
      }
      const res = await fetch(`${API_BASE}/api/v1/assignments/${aid}/submit`, {
        method: "POST",
        headers: getAuthHeaders(),
        body: fd,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(extractApiError(data, "Không thể nộp bài vào đợt này."));
      closeDriveModal("drive-quick-submit-modal");
      showToast(data.message || "Đã chuyển nộp bài thành công!", "success", 3800);
      loadNotificationsSummary();
      loadDriveCourses(false);
      document.querySelector('[data-tab="tab-classroom"]')?.click();
      applyClassroomSubMode("drive");
      await openDriveAssignment(aid);
    } catch (err) {
      showToast(err.message || "Lỗi nộp bài.", "error", 4000);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = "Xác nhận nộp thẳng";
      }
    }
  });
})();
