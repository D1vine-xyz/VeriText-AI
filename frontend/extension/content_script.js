/**
 * VeriText AI - Content Script (Manifest v3 - v3.2 Minimal Quick Inspector)
 * - Bắt sự kiện bôi đen (selection) trên mọi trang web -> Floating Button & Tooltip Modal
 * - Hỗ trợ Quét Toàn Trang Web từ Context Menu chuột phải (không cần đăng nhập)
 * - Hiển thị tỷ lệ AI, giải thích lý do chi tiết (XAI) và bóc tách từng câu
 */

const API_BASE_URL = "http://localhost:8000";

let floatingBtn = null;
let tooltipModal = null;
let lastSelectedText = "";
let lastSelectionRange = null;

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function stripLeadingEmoji(str) {
  return String(str || "").replace(/^[\u{1F300}-\u{1FAFF}\u2600-\u27BF\uFE0F\s]+/gu, "").trim();
}

function getExtensionSettings() {
  return new Promise((resolve) => {
    if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
      chrome.storage.local.get(
        ["threshold", "filter_quotes", "filter_references"],
        (res) => resolve(res || {})
      );
    } else {
      resolve({});
    }
  });
}

function extractMainPageText() {
  const MAX_CHARS = 12000;
  const candidateSelectors = [
    ".submissionstatustable",
    ".assignsubmission_onlinetext",
    "#region-main",
    ".kix-appview-editor",
    "article",
    "main",
    "[role='main']",
    ".post-content",
    ".entry-content",
    ".article-content",
  ];

  let rootEl = null;
  for (const sel of candidateSelectors) {
    const el = document.querySelector(sel);
    if (el && (el.innerText || "").trim().length >= 80) {
      rootEl = el;
      break;
    }
  }
  if (!rootEl) rootEl = document.body;

  const SKIP_TAGS = new Set([
    "SCRIPT", "STYLE", "NOSCRIPT", "SVG", "IFRAME",
    "NAV", "HEADER", "FOOTER", "ASIDE", "BUTTON", "SELECT",
  ]);
  const chunks = [];
  let lastBlock = null;

  const walker = document.createTreeWalker(rootEl, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (!node.nodeValue || !node.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
      let cur = node.parentElement;
      while (cur && cur !== rootEl.parentElement) {
        if (SKIP_TAGS.has(cur.tagName)) return NodeFilter.FILTER_REJECT;
        if (cur.id === "ai-detect-floating-btn" || cur.id === "ai-detect-tooltip-modal") {
          return NodeFilter.FILTER_REJECT;
        }
        if (cur.hidden || cur.getAttribute("aria-hidden") === "true") {
          return NodeFilter.FILTER_REJECT;
        }
        try {
          const st = window.getComputedStyle(cur);
          if (st.display === "none" || st.visibility === "hidden") return NodeFilter.FILTER_REJECT;
        } catch (_) {}
        cur = cur.parentElement;
      }
      return NodeFilter.FILTER_ACCEPT;
    },
  });

  let n;
  while ((n = walker.nextNode())) {
    const parentBlock = n.parentElement
      ? n.parentElement.closest("p,div,li,h1,h2,h3,h4,h5,h6,tr,section,article,blockquote,pre")
      : null;
    if (lastBlock && parentBlock !== lastBlock) {
      chunks.push("\n");
    }
    chunks.push(n.nodeValue.replace(/\s+/g, " "));
    lastBlock = parentBlock;
  }

  const rawText = chunks
    .join(" ")
    .replace(/[ \t]*\n[ \t]*/g, "\n")
    .replace(/[ \t]{2,}/g, " ")
    .replace(/\n{3,}/g, "\n\n")
    .trim();

  return rawText.length > MAX_CHARS ? rawText.slice(0, MAX_CHARS) : rawText;
}

// ==============================================================================
// 1. TẠO VÀ QUẢN LÝ CÁC PHẦN TỬ GIAO DIỆN NỔI (FLOATING UI)
// ==============================================================================

function getBrandLogoUrl() {
  try {
    if (typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.getURL) {
      return chrome.runtime.getURL("icons/icon48.png");
    }
  } catch (_) {}
  return "";
}

function getBrandLogoHtml(size = 18) {
  const url = getBrandLogoUrl();
  if (!url) return "";
  return `<img src="${url}" alt="VeriText AI" class="ai-detect-logo-img" style="width:${size}px;height:${size}px;">`;
}

let suppressNextMouseUp = false;
let activeDetectRequestId = 0;

function formatExtApiError(detail, fallback) {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d) => (typeof d === "string" ? d : d?.msg || "Dữ liệu không hợp lệ")).join(" • ");
  }
  return fallback;
}

function getOrCreateFloatingBtn() {
  if (!floatingBtn) {
    floatingBtn = document.createElement("div");
    floatingBtn.id = "ai-detect-floating-btn";
    floatingBtn.className = "ai-detect-floating-btn hidden";
    floatingBtn.innerHTML = `${getBrandLogoHtml(16)}<span>Quét AI</span>`;
    document.body.appendChild(floatingBtn);

    floatingBtn.addEventListener("mousedown", (e) => {
      e.preventDefault(); // Ngăn mất vùng bôi đen
      e.stopPropagation();
      suppressNextMouseUp = true;
      triggerDetection(lastSelectedText, {
        mode: "selection",
        pageTitle: document.title || window.location.hostname,
      });
    });
  }
  return floatingBtn;
}

function getOrCreateTooltipModal() {
  if (!tooltipModal) {
    tooltipModal = document.createElement("div");
    tooltipModal.id = "ai-detect-tooltip-modal";
    tooltipModal.className = "ai-detect-tooltip-modal hidden";
    document.body.appendChild(tooltipModal);
  }
  return tooltipModal;
}

// ==============================================================================
// 2. BẮT SỰ KIỆN CHUỘT KHI BÔI ĐEN VĂN BẢN
// ==============================================================================

document.addEventListener("mouseup", (e) => {
  if (suppressNextMouseUp) {
    suppressNextMouseUp = false;
    return;
  }
  if (tooltipModal && tooltipModal.contains(e.target)) return;
  if (floatingBtn && floatingBtn.contains(e.target)) return;

  const selection = window.getSelection();
  const selectedText = selection ? selection.toString().trim() : "";

  if (selectedText && selectedText.length >= 15) {
    lastSelectedText = selectedText;
    let rect = null;
    if (selection.rangeCount > 0) {
      lastSelectionRange = selection.getRangeAt(0).cloneRange();
      rect = selection.getRangeAt(0).getBoundingClientRect();
    } else if (document.activeElement && typeof document.activeElement.getBoundingClientRect === "function") {
      lastSelectionRange = null;
      rect = document.activeElement.getBoundingClientRect();
    }
    if (!rect) return;
    const btn = getOrCreateFloatingBtn();
    const minLeft = window.scrollX + 8;
    const maxLeft = Math.max(minLeft, window.scrollX + window.innerWidth - 120);
    btn.style.top = `${window.scrollY + rect.bottom + 6}px`;
    btn.style.left = `${Math.max(minLeft, Math.min(maxLeft, window.scrollX + rect.right - 70))}px`;
    btn.classList.remove("hidden");
  } else {
    if (floatingBtn) floatingBtn.classList.add("hidden");
    if (tooltipModal && !tooltipModal.contains(e.target)) {
      tooltipModal.classList.add("hidden");
    }
  }
});

// Đóng nhanh khung kết quả nổi bằng phím Escape
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (floatingBtn) floatingBtn.classList.add("hidden");
    if (tooltipModal) tooltipModal.classList.add("hidden");
  }
});

// Lắng nghe từ Context Menu chuột phải (background.js)
chrome.runtime.onMessage.addListener((request) => {
  if (request.action === "ANALYZE_SELECTION" && request.text) {
    const cleanSel = String(request.text).trim();
    if (cleanSel.length < 5) {
      showErrorModal("Đoạn văn bản bôi đen quá ngắn (cần tối thiểu 5 ký tự để phân tích).");
      return;
    }
    lastSelectedText = cleanSel;
    triggerDetection(cleanSel, {
      mode: "selection",
      pageTitle: request.pageTitle || document.title || window.location.hostname,
    });
  } else if (request.action === "ANALYZE_FULL_PAGE") {
    lastSelectionRange = null;
    const pageText = extractMainPageText();
    if (!pageText || pageText.length < 20) {
      showErrorModal("Trang web hiện tại không có đủ văn bản để phân tích (tối thiểu 20 ký tự).");
      return;
    }
    triggerDetection(pageText, {
      mode: "page",
      pageTitle: request.pageTitle || document.title || window.location.hostname,
    });
  }
});

// ==============================================================================
// 3. GỌI API FASTAPI (CHẾ ĐỘ KIỂM TRA NHANH KHÔNG CẦN ĐĂNG NHẬP) + ANTI-BYPASS + XAI
// ==============================================================================

function showErrorModal(message) {
  const modal = getOrCreateTooltipModal();
  positionModalNearSelection(true);
  modal.innerHTML = `
    <div class="ai-detect-modal-header">
      <strong>Lỗi Phân Tích</strong>
      <button class="ai-detect-close-btn" id="ai-detect-close">&times;</button>
    </div>
    <div class="ai-detect-error-body">
      <p>${escapeHtml(message)}</p>
      <small>Kiểm tra Backend FastAPI tại: <code>http://localhost:8000</code></small>
    </div>
  `;
  modal.classList.remove("hidden");
  const closeBtn = modal.querySelector(".ai-detect-close-btn");
  if (closeBtn) {
    closeBtn.addEventListener("click", () => {
      modal.classList.add("hidden");
    });
  }
}

async function triggerDetection(text, options = {}) {
  const reqId = ++activeDetectRequestId;
  if (floatingBtn) floatingBtn.classList.add("hidden");

  const isFullPage = options.mode === "page";
  const pageTitle = (options.pageTitle || document.title || "Web").trim();
  const modal = getOrCreateTooltipModal();
  positionModalNearSelection(isFullPage);

  modal.innerHTML = `
    <div class="ai-detect-modal-header">
      <div class="ai-detect-brand">
        ${getBrandLogoHtml(18)}
        <strong>VeriText AI ${isFullPage ? "• Quét Toàn Trang" : ""}</strong>
      </div>
      <button class="ai-detect-close-btn" id="ai-detect-close">&times;</button>
    </div>
    <div class="ai-detect-loading">
      <div class="ai-detect-spinner"></div>
      <span>Đang phân tích văn bản qua Hybrid v4 (8 mô hình) + Anti-Bypass + XAI...</span>
    </div>
  `;
  modal.classList.remove("hidden");

  const loadingCloseBtn = modal.querySelector(".ai-detect-close-btn");
  if (loadingCloseBtn) {
    loadingCloseBtn.addEventListener("click", () => {
      modal.classList.add("hidden");
    });
  }

  try {
    const settings = await getExtensionSettings();
    const threshold = typeof settings.threshold === "number" ? settings.threshold : 0.5;
    const scanTitle = isFullPage
      ? `[Web] ${pageTitle}`.slice(0, 120)
      : `[Bôi đen] ${pageTitle}`.slice(0, 120);

    const payload = {
      text: text,
      threshold: threshold,
      title: scanTitle,
      filter_quotes: Boolean(settings.filter_quotes),
      filter_references:
        settings.filter_references !== undefined ? Boolean(settings.filter_references) : true,
    };

    let data = null;
    if (typeof chrome !== "undefined" && chrome.runtime && chrome.runtime.sendMessage) {
      const relayRes = await new Promise((resolve) => {
        chrome.runtime.sendMessage(
          {
            action: "API_DETECT_SENTENCES",
            url: `${API_BASE_URL}/api/v1/detect/sentences`,
            payload,
          },
          (resp) => {
            if (chrome.runtime.lastError || !resp) {
              resolve(null);
            } else {
              resolve(resp);
            }
          }
        );
      });
      if (relayRes) {
        if (!relayRes.ok) {
          throw new Error(
            relayRes.error ||
              "Không thể kết nối FastAPI server. Hãy chắc chắn 'start_server.bat' đang chạy!"
          );
        }
        data = relayRes.data;
      }
    }

    if (!data) {
      const res = await fetch(`${API_BASE_URL}/api/v1/detect/sentences`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(
          formatExtApiError(
            errData.detail,
            "Không thể kết nối FastAPI server. Hãy chắc chắn 'start_server.bat' đang chạy!"
          )
        );
      }

      data = await res.json();
    }
    if (reqId !== activeDetectRequestId) return;
    renderModalResults(data);
  } catch (err) {
    if (reqId !== activeDetectRequestId) return;
    showErrorModal(err.message || "Không thể phân tích văn bản.");
  }
}

function positionModalNearSelection(centerTop = false) {
  const modal = getOrCreateTooltipModal();
  if (!centerTop && lastSelectionRange) {
    const rect = lastSelectionRange.getBoundingClientRect();
    modal.style.top = `${window.scrollY + rect.bottom + 8}px`;
    const minLeft = window.scrollX + 12;
    const maxLeft = Math.max(minLeft, window.scrollX + window.innerWidth - 400);
    modal.style.left = `${Math.max(minLeft, Math.min(maxLeft, window.scrollX + rect.left))}px`;
  } else {
    modal.style.top = `${window.scrollY + 24}px`;
    modal.style.left = `${Math.max(window.scrollX + 12, window.scrollX + window.innerWidth - 415)}px`;
  }
}

function renderModalResults(data) {
  const modal = getOrCreateTooltipModal();
  const isAI = data.overall.label === "AI-generated";
  const prob = (data.overall.ai_probability * 100).toFixed(1);
  const colorClass = isAI ? "verdict-ai" : "verdict-human";
  const badgeText = isAI ? "DO AI SINH (LLM)" : "DO NGƯỜI VIẾT";

  // Anti-Bypass Warning Banner
  const bypass = data.bypass_report;
  const bypassHtml =
    bypass && bypass.has_bypass_warning
      ? `<div class="ai-detect-bypass-alert">
           <strong>CẢNH BÁO ANTI-BYPASS:</strong>
           <span>${escapeHtml(bypass.summary)}</span>
         </div>`
      : "";

  // 4-Tier Authorship Badge (clean label, no emoji)
  const tier = data.authorship_tier;
  const tierHtml =
    tier && tier.label_vi
      ? `<div class="ai-detect-tier ${escapeHtml(tier.badge_class || "")}">
           ${escapeHtml(stripLeadingEmoji(tier.label_vi))}
         </div>`
      : "";

  // Đánh giá: Vì sao hệ thống kết luận như vậy? (XAI Reason + Bullets + Metrics + Clichés)
  const xai = data.xai_metrics;
  const reasonText =
    (tier && tier.reason) ||
    (isAI
      ? `Xác suất AI đạt ${prob}%, vượt ngưỡng phát hiện.`
      : `Xác suất AI ở mức thấp (${prob}%), nhịp câu tự nhiên.`);

  let xaiHtml = "";
  if (xai && typeof xai.burstiness_score === "number") {
    const bullets = Array.isArray(xai.explanation_bullets) ? xai.explanation_bullets.slice(0, 3) : [];
    const bulletsHtml =
      bullets.length > 0
        ? `<ul class="ai-detect-why-bullets">${bullets
            .map((b) => `<li>${escapeHtml(stripLeadingEmoji(b))}</li>`)
            .join("")}</ul>`
        : "";
    const clichesHtml =
      xai.ai_cliches && xai.ai_cliches.length > 0
        ? `<div class="ai-detect-cliches">Văn mẫu AI (${escapeHtml(xai.ai_cliche_count)}): ${xai.ai_cliches
            .slice(0, 3)
            .map((c) => `"${escapeHtml(c.phrase)}"`)
            .join(", ")}</div>`
        : "";

    xaiHtml = `
      <div class="ai-detect-xai-box">
        <div class="ai-detect-why-title">Đánh giá: Vì sao kết luận như vậy?</div>
        <div class="ai-detect-why-reason">${escapeHtml(reasonText)}</div>
        <div class="ai-detect-xai-grid">
          <div class="ai-detect-xai-cell"><span>Nhịp câu</span><b>${escapeHtml(xai.burstiness_score)}/100</b></div>
          <div class="ai-detect-xai-cell"><span>Từ vựng</span><b>${escapeHtml(xai.lexical_diversity)}%</b></div>
          <div class="ai-detect-xai-cell"><span>Độ bất ngờ</span><b>${escapeHtml(xai.perplexity_score)}/100</b></div>
        </div>
        ${bulletsHtml}
        ${clichesHtml}
      </div>
    `;
  }

  let sentencesHtml = "";
  if (data.sentences && data.sentences.length > 0) {
    sentencesHtml = data.sentences
      .map((s) => {
        return `
          <div class="ai-detect-sentence-row ${escapeHtml(s.highlight_color)}">
            <span class="ai-detect-tag">[${escapeHtml(s.ai_percentage)} AI]</span>
            <span>${escapeHtml(s.sentence)}</span>
          </div>
        `;
      })
      .join("");
  }

  const langTag =
    data.overall.language === "vi" ? "Tiếng Việt (Hybrid v4)" : "Tiếng Anh (Hybrid v4)";

  modal.innerHTML = `
    <div class="ai-detect-modal-header">
      <div class="ai-detect-brand">
        ${getBrandLogoHtml(18)}
        <strong>VeriText AI • ${langTag}</strong>
      </div>
      <button class="ai-detect-close-btn" id="ai-detect-close">&times;</button>
    </div>

    <div class="ai-detect-modal-body">
      ${bypassHtml}

      <!-- Verdict Bar -->
      <div class="ai-detect-verdict-bar ${colorClass}">
        <span class="verdict-title">${badgeText}</span>
        <span class="verdict-prob">${prob}% AI</span>
      </div>

      ${tierHtml}

      <div class="ai-detect-meta">
        <span>Độ tin cậy: <b>${escapeHtml(data.overall.confidence)}</b></span>
        <span>Thời gian: <b>${escapeHtml(data.total_processing_time_ms)} ms</b></span>
      </div>

      <div class="ai-detect-ref-note" style="font-size:11px;line-height:1.45;padding:7px 9px;border-radius:7px;background:rgba(245,158,11,0.1);border:1px solid rgba(245,158,11,0.3);color:#92400e;margin:8px 0;">
        <strong>Lưu ý học thuật:</strong> Kết quả kiểm định AI chỉ mang tính tham khảo hỗ trợ rà soát, không dùng làm căn cứ duy nhất để đánh giá bài làm.
      </div>

      ${xaiHtml}

      <!-- Hotspots -->
      <div class="ai-detect-hotspots-box">
        <div class="hotspots-header">
          <strong>Bóc tách chi tiết từng câu:</strong>
          <small>Đỏ: AI • Vàng: Nghi vấn • Xanh: Người</small>
        </div>
        <div class="ai-detect-sentences-scroll">
          ${sentencesHtml}
        </div>
      </div>
    </div>
  `;

  const closeBtn = modal.querySelector(".ai-detect-close-btn");
  if (closeBtn) {
    closeBtn.addEventListener("click", () => {
      modal.classList.add("hidden");
    });
  }
}
