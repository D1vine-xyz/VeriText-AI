/**
 * VeriText AI — Chrome Extension Popup Controller (v3.2 Minimal Quick Inspector)
 * Không cần đăng nhập: kiểm tra nhanh tệp (.DOCX, .PDF, .DOC, .TXT, ảnh OCR) hoặc văn bản,
 * hiển thị kết quả kèm phần đánh giá chi tiết vì sao hệ thống kết luận như vậy (XAI).
 */

const API_BASE_URL = "http://localhost:8000";
const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;
const ALLOWED_EXTS = [".docx", ".doc", ".pdf", ".txt", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"];

const SVG_SCAN = `<svg class="ext-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><line x1="7" y1="12" x2="17" y2="12"/></svg>`;
const SVG_HUMAN = `<svg class="ext-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`;

// DOM Elements
const apiStatusEl = document.getElementById("api-status");
const statusTextEl = document.getElementById("status-text");
const btnPopoutTab = document.getElementById("btn-popout-tab");

const fileDropZone = document.getElementById("file-drop-zone");
const fileInput = document.getElementById("file-input");
const fileEmptyPrompt = document.getElementById("file-empty-prompt");
const fileSelectedPill = document.getElementById("file-selected-pill");
const fileNameText = document.getElementById("file-name-text");
const fileSizeText = document.getElementById("file-size-text");
const btnRemoveFile = document.getElementById("btn-remove-file");

const textInput = document.getElementById("text-input");
const wordCountEl = document.getElementById("word-count");
const presetSelect = document.getElementById("preset-select");
const thresholdSlider = document.getElementById("threshold-slider");
const thresholdValEl = document.getElementById("threshold-val");
const chkFilterQuotes = document.getElementById("chk-filter-quotes");
const chkFilterReferences = document.getElementById("chk-filter-references");

let EXT_PRESETS = [
  { key: "strict", threshold: 0.30, label: "Nghiên cứu khoa học / Bài báo (30%)", recommended_filter_quotes: false, recommended_filter_references: true },
  { key: "thesis", threshold: 0.35, label: "Khóa luận / Luận văn tốt nghiệp (35%)", recommended_filter_quotes: false, recommended_filter_references: true },
  { key: "academic_essay", threshold: 0.40, label: "Bài luận / Nghị luận / Essay (40%)", recommended_filter_quotes: false, recommended_filter_references: true },
  { key: "balanced", threshold: 0.50, label: "Tiểu luận / Báo cáo tổng quát (50%)", recommended_filter_quotes: false, recommended_filter_references: true },
  { key: "journalism", threshold: 0.55, label: "Báo chí / Tin tức / Truyền thông (55%)", recommended_filter_quotes: true, recommended_filter_references: false },
  { key: "formal_doc", threshold: 0.60, label: "Hành chính / Pháp luật / Kỹ thuật (60%)", recommended_filter_quotes: true, recommended_filter_references: true },
  { key: "literature", threshold: 0.65, label: "Bài văn / Văn học / Sáng tác (65%)", recommended_filter_quotes: true, recommended_filter_references: false },
  { key: "lenient", threshold: 0.70, label: "Blog / Nội dung số / Tham khảo (70%)", recommended_filter_quotes: false, recommended_filter_references: false },
];

let currentPresetKey = "balanced";

function findExtPresetMeta(key) {
  const clean = String(key || "").trim().toLowerCase();
  return EXT_PRESETS.find((p) => p.key === clean) || null;
}

function findExtPresetByPct(pct) {
  const target = Math.round(Number(pct));
  const hit = EXT_PRESETS.find((p) => Math.round(Number(p.threshold) * 100) === target);
  return hit ? hit.key : null;
}

function syncExtPresetSelectUI(pct, explicitKey = null) {
  if (!presetSelect) return;
  const matched = explicitKey && findExtPresetMeta(explicitKey) ? explicitKey : findExtPresetByPct(pct);
  currentPresetKey = matched;
  const cOpt = presetSelect.querySelector('option[value="custom"]');
  if (matched) {
    presetSelect.value = matched;
    if (cOpt) cOpt.hidden = true;
  } else {
    if (cOpt) {
      cOpt.textContent = `Tùy chỉnh ngưỡng (${pct}%)`;
      cOpt.hidden = false;
    }
    presetSelect.value = "custom";
  }
}

async function syncExtPresetsFromBackend() {
  try {
    const res = await fetch(`${API_BASE_URL}/api/v1/presets`);
    if (!res.ok) return;
    const data = await res.json();
    if (Array.isArray(data.presets) && data.presets.length > 0 && presetSelect) {
      EXT_PRESETS = data.presets;
      const prevPct = parseInt(thresholdSlider.value, 10) || 50;
      presetSelect.innerHTML = "";
      EXT_PRESETS.forEach((p) => {
        const opt = document.createElement("option");
        opt.value = p.key;
        opt.textContent = p.label;
        presetSelect.appendChild(opt);
      });
      const cOpt = document.createElement("option");
      cOpt.value = "custom";
      cOpt.textContent = "Tùy chỉnh ngưỡng";
      cOpt.hidden = true;
      presetSelect.appendChild(cOpt);
      syncExtPresetSelectUI(prevPct, currentPresetKey);
    }
  } catch (_) {}
}

const btnScanPage = document.getElementById("btn-scan-page");
const pageSourceBanner = document.getElementById("page-source-banner");
const pageSourceText = document.getElementById("page-source-text");
const btnClearSource = document.getElementById("btn-clear-source");
const btnPaste = document.getElementById("btn-paste");
const btnClear = document.getElementById("btn-clear");
const btnAnalyze = document.getElementById("btn-analyze");
const spinner = document.getElementById("spinner");
const errorBox = document.getElementById("error-box");

const resultsCard = document.getElementById("results-card");
const bypassBanner = document.getElementById("bypass-banner");
const bypassSummary = document.getElementById("bypass-summary");
const ocrBanner = document.getElementById("ocr-banner");
const shortTextBanner = document.getElementById("short-text-banner");
const codeSwitchBanner = document.getElementById("code-switch-banner");
const verdictBadge = document.getElementById("verdict-badge");
const verdictIcon = document.getElementById("verdict-icon");
const verdictTitle = document.getElementById("verdict-title");
const inferenceTimeEl = document.getElementById("inference-time");
const langModelPill = document.getElementById("lang-model-pill");
const presetPill = document.getElementById("preset-pill");
const tierBadge = document.getElementById("tier-badge");

const aiPercentageText = document.getElementById("ai-percentage-text");
const gaugeBarFill = document.getElementById("gauge-bar-fill");
const humanPercentageText = document.getElementById("human-percentage-text");
const confidenceText = document.getElementById("confidence-text");

const whySummary = document.getElementById("why-summary");
const xaiGrid = document.getElementById("xai-grid");
const xaiBurstiness = document.getElementById("xai-burstiness");
const xaiMattr = document.getElementById("xai-mattr");
const xaiPerplexity = document.getElementById("xai-perplexity");
const whyBullets = document.getElementById("why-bullets");
const xaiCliches = document.getElementById("xai-cliches");

const btnToggleSentences = document.getElementById("btn-toggle-sentences");
const sentencesList = document.getElementById("sentences-list");
const linkOpenWorkspace = document.getElementById("link-open-workspace");

let selectedFile = null;
let activePageTitle = null;

function stripLeadingEmoji(str) {
  return String(str || "").replace(/^[\u{1F300}-\u{1FAFF}\u2600-\u27BF\uFE0F\s]+/gu, "").trim();
}

function formatBytes(bytes) {
  if (!bytes || bytes < 1024) return `${bytes || 0} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function storageGet(keys) {
  return new Promise((resolve) => {
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
      chrome.storage.local.get(keys, (res) => resolve(res || {}));
    } else {
      resolve({});
    }
  });
}

function storageSet(obj) {
  return new Promise((resolve) => {
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
      chrome.storage.local.set(obj, () => resolve());
    } else {
      resolve();
    }
  });
}

// ==============================================================================
// 1. KHỞI TẠO & KIỂM TRA SỨC KHỎE BACKEND
// ==============================================================================

document.addEventListener("DOMContentLoaded", async () => {
  const params = new URLSearchParams(window.location.search);
  if (params.get("standalone") === "1" || window.innerWidth > 520) {
    document.body.classList.add("standalone-mode");
    btnPopoutTab?.classList.add("hidden");
    btnScanPage?.classList.add("hidden");
  }

  const saved = await storageGet(["threshold", "strictness_preset", "filter_quotes", "filter_references"]);
  if (typeof saved.threshold === "number") {
    const pct = Math.round(saved.threshold * 100);
    thresholdSlider.value = pct;
    thresholdValEl.textContent = `${pct}%`;
    syncExtPresetSelectUI(pct, saved.strictness_preset || null);
  } else if (saved.strictness_preset && findExtPresetMeta(saved.strictness_preset)) {
    const meta = findExtPresetMeta(saved.strictness_preset);
    const pct = Math.round(meta.threshold * 100);
    thresholdSlider.value = pct;
    thresholdValEl.textContent = `${pct}%`;
    syncExtPresetSelectUI(pct, meta.key);
  }
  if (typeof saved.filter_quotes === "boolean") {
    chkFilterQuotes.checked = saved.filter_quotes;
  }
  if (typeof saved.filter_references === "boolean") {
    chkFilterReferences.checked = saved.filter_references;
  }

  updateCounts();
  const isHealthy = await checkApiHealth();
  if (isHealthy) {
    syncExtPresetsFromBackend();
  }

  apiStatusEl.addEventListener("click", async () => {
    statusTextEl.textContent = "Đang kiểm tra...";
    await checkApiHealth();
  });
});

async function checkApiHealth() {
  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 2500);
    const res = await fetch(`${API_BASE_URL}/health`, { method: "GET", signal: controller.signal });
    clearTimeout(timeoutId);

    if (res.ok) {
      const data = await res.json();
      if (data.ready) {
        setApiStatus(true, "Sẵn sàng");
        return true;
      }
      setApiStatus(false, "Đang nạp AI...");
      return false;
    }
    setApiStatus(false, "Lỗi API");
    return false;
  } catch (_) {
    setApiStatus(false, "Chưa chạy");
    return false;
  }
}

function setApiStatus(isOnline, text) {
  apiStatusEl.className = "status-badge " + (isOnline ? "status-online" : "status-offline");
  statusTextEl.textContent = text;
  if (!isOnline) {
    showError("Backend FastAPI chưa chạy tại http://localhost:8000. Hãy chạy 'start_server.bat' trước.");
  } else {
    hideError();
  }
}

btnPopoutTab?.addEventListener("click", () => {
  if (typeof chrome !== "undefined" && chrome.tabs && chrome.runtime && chrome.runtime.getURL) {
    chrome.tabs.create({ url: chrome.runtime.getURL("popup.html?standalone=1") });
  }
});

linkOpenWorkspace?.addEventListener("click", (e) => {
  e.preventDefault();
  const url = `${API_BASE_URL}/workspace`;
  if (typeof chrome !== "undefined" && chrome.tabs && chrome.tabs.create) {
    chrome.tabs.create({ url });
  } else {
    window.open(url, "_blank");
  }
});

// ==============================================================================
// 2. CHỌN / KÉO THẢ TỆP (.DOCX, .PDF, .DOC, .TXT, ẢNH OCR)
// ==============================================================================

function setSelectedFile(file) {
  hideError();
  if (!file) {
    clearSelectedFile();
    return;
  }
  const lowerName = (file.name || "").toLowerCase();
  const validExt = ALLOWED_EXTS.some((ext) => lowerName.endsWith(ext));
  if (!validExt) {
    showError("Định dạng chưa hỗ trợ. Vui lòng chọn .DOCX, .PDF, .DOC, .TXT hoặc ảnh (.PNG, .JPG, .WEBP).");
    return;
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    showError("Tệp vượt quá giới hạn 15 MB.");
    return;
  }

  selectedFile = file;
  fileNameText.textContent = file.name;
  fileSizeText.textContent = `${formatBytes(file.size)} • Sẵn sàng phân tích`;
  fileEmptyPrompt.classList.add("hidden");
  fileSelectedPill.classList.remove("hidden");
  fileDropZone.classList.add("has-file");
  updateAnalyzeButtonLabel();
}

function clearSelectedFile() {
  selectedFile = null;
  fileInput.value = "";
  fileSelectedPill.classList.add("hidden");
  fileEmptyPrompt.classList.remove("hidden");
  fileDropZone.classList.remove("has-file");
  updateAnalyzeButtonLabel();
}

fileDropZone.addEventListener("click", (e) => {
  if (e.target.closest("#btn-remove-file")) return;
  fileInput.click();
});

fileDropZone.addEventListener("keydown", (e) => {
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    fileInput.click();
  }
});

fileInput.addEventListener("change", () => {
  const f = fileInput.files && fileInput.files[0];
  fileInput.value = "";
  if (f) setSelectedFile(f);
});

btnRemoveFile.addEventListener("click", (e) => {
  e.stopPropagation();
  clearSelectedFile();
});

fileDropZone.addEventListener("dragover", (e) => {
  e.preventDefault();
  fileDropZone.classList.add("drag-over");
});

fileDropZone.addEventListener("dragleave", () => {
  fileDropZone.classList.remove("drag-over");
});

fileDropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  fileDropZone.classList.remove("drag-over");
  const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
  if (f) setSelectedFile(f);
});

// ==============================================================================
// 3. NHẬP VĂN BẢN, LẤY TỪ TRANG WEB & BỘ LỌC
// ==============================================================================

function updateCounts() {
  const text = textInput.value.trim();
  const chars = text.length;
  const words = text ? text.split(/\s+/).length : 0;
  wordCountEl.textContent = `${words} từ • ${chars} ký tự`;
}

function updateAnalyzeButtonLabel() {
  const btnText = btnAnalyze.querySelector(".btn-text");
  if (!btnText) return;
  btnText.textContent = selectedFile ? `Kiểm tra tệp: ${selectedFile.name.slice(0, 24)}` : "Kiểm tra nội dung AI";
}

textInput.addEventListener("input", () => {
  updateCounts();
  if (selectedFile && textInput.value.trim().length > 0) {
    clearSelectedFile();
  }
});

presetSelect?.addEventListener("change", () => {
  const key = presetSelect.value;
  if (!key || key === "custom") return;
  const meta = findExtPresetMeta(key);
  if (!meta) return;
  const pct = Math.round(meta.threshold * 100);
  currentPresetKey = meta.key;
  thresholdSlider.value = pct;
  thresholdValEl.textContent = `${pct}%`;
  chkFilterQuotes.checked = Boolean(meta.recommended_filter_quotes);
  chkFilterReferences.checked = Boolean(meta.recommended_filter_references);
  const cOpt = presetSelect.querySelector('option[value="custom"]');
  if (cOpt) cOpt.hidden = true;
  storageSet({
    threshold: meta.threshold,
    strictness_preset: meta.key,
    filter_quotes: chkFilterQuotes.checked,
    filter_references: chkFilterReferences.checked,
  });
});

thresholdSlider.addEventListener("input", (e) => {
  const val = parseInt(e.target.value, 10);
  thresholdValEl.textContent = `${val}%`;
  syncExtPresetSelectUI(val, null);
  storageSet({ threshold: val / 100, strictness_preset: currentPresetKey });
});

chkFilterQuotes.addEventListener("change", () => {
  storageSet({ filter_quotes: chkFilterQuotes.checked });
});

chkFilterReferences.addEventListener("change", () => {
  storageSet({ filter_references: chkFilterReferences.checked });
});

btnPaste.addEventListener("click", async () => {
  try {
    const clip = await navigator.clipboard.readText();
    if (clip) {
      clearSelectedFile();
      textInput.value = clip;
      activePageTitle = null;
      pageSourceBanner.classList.add("hidden");
      updateCounts();
    }
  } catch (_) {
    showError("Trình duyệt chặn đọc Clipboard. Vui lòng nhấn Ctrl+V vào ô nhập.");
  }
});

btnClear.addEventListener("click", () => {
  clearSelectedFile();
  textInput.value = "";
  activePageTitle = null;
  pageSourceBanner.classList.add("hidden");
  updateCounts();
  resultsCard.classList.add("hidden");
  hideError();
});

btnClearSource.addEventListener("click", () => {
  activePageTitle = null;
  pageSourceBanner.classList.add("hidden");
});

function extractMainPageTextFromDOM() {
  const selectors = [
    "article",
    "main",
    "[role='main']",
    ".post-content",
    ".entry-content",
    ".article-body",
    ".submission-content",
  ];
  let bestText = "";
  for (const sel of selectors) {
    const el = document.querySelector(sel);
    if (el && el.innerText && el.innerText.trim().length > bestText.length) {
      bestText = el.innerText.trim();
    }
  }
  if (bestText.length < 120) {
    const clone = document.body.cloneNode(true);
    clone.querySelectorAll("script, style, noscript, nav, header, footer, aside, iframe").forEach((n) => n.remove());
    bestText = (clone.innerText || "").trim();
  }
  const normalized = bestText.replace(/[ \t]+/g, " ").replace(/\n{3,}/g, "\n\n").trim();
  const maxChars = 15000;
  return {
    title: document.title || window.location.hostname || "Trang web",
    text: normalized.slice(0, maxChars),
    wordCount: normalized.slice(0, maxChars).split(/\s+/).filter(Boolean).length,
    truncated: normalized.length > maxChars,
  };
}

btnScanPage.addEventListener("click", async () => {
  hideError();
  if (typeof chrome === "undefined" || !chrome.tabs || !chrome.scripting) {
    showError("Không thể trích xuất trang web trong chế độ này.");
    return;
  }
  btnScanPage.disabled = true;
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.id) throw new Error("Không tìm thấy tab đang mở.");
    if (tab.url && /^(chrome|edge|about|chrome-extension):/i.test(tab.url)) {
      throw new Error("Không thể quét trang hệ thống trình duyệt. Hãy mở bài viết hoặc trang tài liệu.");
    }
    const injected = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: extractMainPageTextFromDOM,
    });
    const payload = injected && injected[0] ? injected[0].result : null;
    if (!payload || !payload.text || payload.text.length < 20) {
      throw new Error("Trang hiện tại không có đủ văn bản để phân tích.");
    }
    clearSelectedFile();
    textInput.value = payload.text;
    activePageTitle = `[Web] ${payload.title}`.slice(0, 120);
    pageSourceText.textContent = `Đã lấy ${payload.wordCount} từ từ: ${payload.title.slice(0, 38)}${payload.title.length > 38 ? "..." : ""}`;
    pageSourceBanner.classList.remove("hidden");
    updateCounts();
    await runAnalysis();
  } catch (err) {
    showError(err.message || "Không thể trích xuất nội dung từ trang hiện tại.");
  } finally {
    btnScanPage.disabled = false;
  }
});

// ==============================================================================
// 4. PHÂN TÍCH TỆP / VĂN BẢN (KHÔNG CẦN ĐĂNG NHẬP)
// ==============================================================================

async function runAnalysis() {
  hideError();
  const threshold = parseInt(thresholdSlider.value, 10) / 100;

  if (!selectedFile) {
    const text = textInput.value.trim();
    if (text.length < 15) {
      showError("Vui lòng chọn tệp (.DOCX, .PDF, Ảnh...) hoặc nhập ít nhất 15 ký tự.");
      return;
    }
  }

  setLoading(true, Boolean(selectedFile));

  try {
    let response;
    if (selectedFile) {
      const formData = new FormData();
      formData.append("file", selectedFile);
      formData.append("threshold", String(threshold));
      if (currentPresetKey) {
        formData.append("strictness_preset", currentPresetKey);
      }
      formData.append("filter_quotes", String(chkFilterQuotes.checked));
      formData.append("filter_references", String(chkFilterReferences.checked));

      response = await fetch(`${API_BASE_URL}/api/v1/detect/upload`, {
        method: "POST",
        body: formData,
      });
    } else {
      const text = textInput.value.trim();
      response = await fetch(`${API_BASE_URL}/api/v1/detect/sentences`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          text,
          threshold,
          strictness_preset: currentPresetKey,
          title: activePageTitle || text.slice(0, 45),
          filter_quotes: chkFilterQuotes.checked,
          filter_references: chkFilterReferences.checked,
        }),
      });
    }

    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const d = data.detail;
      const errMsg = typeof d === "string" && d.trim()
        ? d
        : Array.isArray(d) && d.length > 0
          ? d.map((x) => (typeof x === "string" ? x : x?.msg || "Dữ liệu không hợp lệ")).join(" • ")
          : `Lỗi máy chủ (HTTP ${response.status})`;
      throw new Error(errMsg);
    }

    renderResults(data);
  } catch (err) {
    showError(err.message || "Lỗi kết nối Backend FastAPI! Kiểm tra http://localhost:8000.");
  } finally {
    setLoading(false, Boolean(selectedFile));
  }
}

btnAnalyze.addEventListener("click", runAnalysis);

// ==============================================================================
// 5. HIỂN THỊ KẾT QUẢ & ĐÁNH GIÁ "VÌ SAO KẾT LUẬN NHƯ VẬY?"
// ==============================================================================

function renderResults(fullResponse) {
  const overall = fullResponse.overall || {};
  const sentences = fullResponse.sentences || [];
  const isAI = overall.label === "AI-generated";
  const aiPct = ((Number(overall.ai_probability) || 0) * 100).toFixed(1);
  const humanPct = ((Number(overall.human_probability) || 0) * 100).toFixed(1);

  resultsCard.classList.remove("hidden");

  // 1. Anti-Bypass warning
  const bypass = fullResponse.bypass_report;
  if (bypass && bypass.has_bypass_warning) {
    bypassSummary.textContent = bypass.summary || "Phát hiện ký tự ẩn hoặc đồng hình cố tình lách bộ lọc.";
    bypassBanner.classList.remove("hidden");
  } else {
    bypassBanner.classList.add("hidden");
  }

  // 2. OCR notice (scanned PDF / image)
  const ocr = fullResponse.ocr_report;
  if (ocr && ocr.ocr_used) {
    const pagesNote = ocr.ocr_pages ? ` (${ocr.ocr_pages} trang)` : "";
    ocrBanner.textContent = `Đã trích xuất chữ tự động bằng EasyOCR${pagesNote} từ tệp ${fullResponse.filename || "ảnh/PDF scan"}.`;
    ocrBanner.classList.remove("hidden");
  } else {
    ocrBanner.classList.add("hidden");
  }

  // 2b. Short text (< 35 words) & Bilingual code-switching notices
  const shortMsg = fullResponse.short_text_warning
    ? (fullResponse.short_text_message || (fullResponse.xai_metrics && fullResponse.xai_metrics.short_text_message))
    : "";
  if (shortTextBanner) {
    if (shortMsg) {
      shortTextBanner.textContent = shortMsg;
      shortTextBanner.classList.remove("hidden");
    } else {
      shortTextBanner.classList.add("hidden");
    }
  }
  const csNote = fullResponse.code_switching_note || (fullResponse.xai_metrics && fullResponse.xai_metrics.code_switching_note) || "";
  if (codeSwitchBanner) {
    if (csNote) {
      codeSwitchBanner.textContent = csNote;
      codeSwitchBanner.classList.remove("hidden");
    } else {
      codeSwitchBanner.classList.add("hidden");
    }
  }

  // 3. Verdict & Language / Tier / Preset
  verdictBadge.className = "verdict-badge " + (isAI ? "badge-ai" : "badge-human");
  verdictIcon.innerHTML = isAI ? SVG_SCAN : SVG_HUMAN;
  verdictTitle.textContent = isAI ? "DO AI SINH (LLM)" : "DO NGƯỜI VIẾT";
  const rawMs = overall.inference_time_ms || fullResponse.total_processing_time_ms || 0;
  inferenceTimeEl.textContent = fullResponse.cache_hit ? `${rawMs} ms · Cache` : `${rawMs} ms`;

  langModelPill.textContent =
    overall.language === "vi"
      ? "Tiếng Việt • Hybrid v4 (PhoBERT + XLM-R)"
      : "Tiếng Anh • Hybrid v4 (3 PLMs + GPT-2)";

  const presetUsed = overall.preset_used || fullResponse.preset_used || "";
  if (presetPill) {
    if (presetUsed) {
      presetPill.textContent = `Thể loại: ${presetUsed}`;
      presetPill.classList.remove("hidden");
    } else {
      presetPill.classList.add("hidden");
    }
  }

  const tier = fullResponse.authorship_tier;
  if (tier && tier.label_vi) {
    tierBadge.className = `tier-badge ${tier.badge_class || ""}`;
    tierBadge.textContent = stripLeadingEmoji(tier.label_vi);
    tierBadge.classList.remove("hidden");
  } else {
    tierBadge.classList.add("hidden");
  }

  // 4. Gauge
  aiPercentageText.textContent = `${aiPct}%`;
  aiPercentageText.style.color = isAI ? "#DC2626" : "#059669";
  gaugeBarFill.style.width = `${aiPct}%`;
  gaugeBarFill.style.background = isAI ? "#DC2626" : "#059669";
  humanPercentageText.textContent = `Người viết: ${humanPct}%`;
  confidenceText.textContent = `Độ tin cậy: ${overall.confidence || "--"}`;

  // 5. Đánh giá chi tiết: Vì sao lại kết luận như vậy?
  const xai = fullResponse.xai_metrics;
  const baseReason =
    (tier && tier.reason) ||
    (isAI
      ? `Xác suất AI đạt ${aiPct}%, vượt ngưỡng kiểm tra hiện tại.`
      : `Xác suất AI ở mức thấp (${aiPct}%), cấu trúc câu thể hiện nhịp điệu tự nhiên.`);
  whySummary.textContent = baseReason;

  if (xai && typeof xai.burstiness_score === "number") {
    xaiBurstiness.textContent = `${xai.burstiness_score}/100`;
    xaiMattr.textContent = `${xai.lexical_diversity}%`;
    xaiPerplexity.textContent = `${xai.perplexity_score}/100`;
    xaiGrid.classList.remove("hidden");

    const bullets = Array.isArray(xai.explanation_bullets) ? xai.explanation_bullets : [];
    whyBullets.innerHTML = "";
    if (bullets.length > 0) {
      bullets.forEach((b) => {
        const li = document.createElement("li");
        li.textContent = stripLeadingEmoji(b);
        whyBullets.appendChild(li);
      });
      whyBullets.classList.remove("hidden");
    } else {
      whyBullets.classList.add("hidden");
    }

    if (Array.isArray(xai.ai_cliches) && xai.ai_cliches.length > 0) {
      const phrases = xai.ai_cliches.slice(0, 4).map((c) => `"${c.phrase}"`).join(", ");
      xaiCliches.textContent = `Cụm văn mẫu AI (${xai.ai_cliche_count}): ${phrases}`;
      xaiCliches.classList.remove("hidden");
    } else {
      xaiCliches.classList.add("hidden");
    }
  } else {
    xaiGrid.classList.add("hidden");
    whyBullets.classList.add("hidden");
    xaiCliches.classList.add("hidden");
  }

  // 6. Sentence-level breakdown
  renderSentencesList(sentences);
}

function renderSentencesList(sentences) {
  sentencesList.innerHTML = "";
  sentencesList.classList.add("hidden");
  btnToggleSentences.textContent = `Xem phân tích từng câu (${sentences.length} câu)`;

  if (!sentences || sentences.length === 0) {
    sentencesList.innerHTML = `<div class="sentence-item">Không có dữ liệu phân tích cấp câu.</div>`;
    return;
  }

  sentences.forEach((s) => {
    const item = document.createElement("div");
    item.className = `sentence-item ${s.highlight_color || "green"}`;

    const scoreTag = document.createElement("span");
    scoreTag.className = "sentence-score";
    scoreTag.textContent = `[${s.ai_percentage} AI] `;

    const textSpan = document.createElement("span");
    textSpan.textContent = s.sentence || "";

    item.appendChild(scoreTag);
    item.appendChild(textSpan);
    sentencesList.appendChild(item);
  });
}

btnToggleSentences.addEventListener("click", () => {
  sentencesList.classList.toggle("hidden");
  const total = sentencesList.querySelectorAll(".sentence-item").length;
  btnToggleSentences.textContent = sentencesList.classList.contains("hidden")
    ? `Xem phân tích từng câu (${total} câu)`
    : "Ẩn phân tích từng câu";
});

function setLoading(isLoading, isFile) {
  btnAnalyze.disabled = isLoading;
  btnScanPage.disabled = isLoading;
  const btnText = btnAnalyze.querySelector(".btn-text");
  if (isLoading) {
    btnText.textContent = isFile ? "Đang đọc tệp & phân tích AI..." : "Đang phân tích AI...";
    spinner.classList.remove("hidden");
  } else {
    updateAnalyzeButtonLabel();
    spinner.classList.add("hidden");
  }
}

function showError(msg) {
  errorBox.textContent = msg;
  errorBox.classList.remove("hidden");
}

function hideError() {
  errorBox.classList.add("hidden");
}
