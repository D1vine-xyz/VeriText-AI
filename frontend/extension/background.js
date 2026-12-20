/**
 * VeriText AI - Background Service Worker (Manifest v3)
 * Xử lý Context Menu chuột phải (bôi đen văn bản & quét toàn trang LMS) và điều phối thông điệp.
 */

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    // 1. Menu chuột phải khi bôi đen văn bản
    chrome.contextMenus.create({
      id: "ai_detect_selection",
      title: "Quét đoạn văn bản bôi đen (VeriText AI)",
      contexts: ["selection"],
    });

    // 2. Menu chuột phải quét toàn trang LMS / Google Classroom / Blog
    chrome.contextMenus.create({
      id: "ai_detect_full_page",
      title: "Quét toàn trang web hiện tại (VeriText AI)",
      contexts: ["page"],
    });
  });
});

function formatApiDetail(detail, status) {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length > 0) {
    return detail.map((d) => (typeof d === "string" ? d : d?.msg || "Dữ liệu không hợp lệ")).join(" • ");
  }
  return `Lỗi máy chủ (HTTP ${status})`;
}

function sendToTabWithInjectFallback(tabId, payload) {
  chrome.tabs.sendMessage(tabId, payload, () => {
    if (!chrome.runtime.lastError) return;
    if (!chrome.scripting || !chrome.scripting.executeScript) return;
    chrome.scripting.insertCSS({ target: { tabId }, files: ["styles.css"] }, () => {
      void chrome.runtime.lastError;
    });
    chrome.scripting.executeScript({ target: { tabId }, files: ["content_script.js"] }, () => {
      if (chrome.runtime.lastError) return;
      chrome.tabs.sendMessage(tabId, payload, () => {
        void chrome.runtime.lastError;
      });
    });
  });
}

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (!tab || !tab.id) return;

  if (info.menuItemId === "ai_detect_selection" && info.selectionText) {
    sendToTabWithInjectFallback(tab.id, {
      action: "ANALYZE_SELECTION",
      text: info.selectionText,
      pageTitle: tab.title || "",
    });
  } else if (info.menuItemId === "ai_detect_full_page") {
    sendToTabWithInjectFallback(tab.id, {
      action: "ANALYZE_FULL_PAGE",
      pageTitle: tab.title || "",
    });
  }
});

// Relay API requests from HTTPS content scripts through Service Worker (tránh bị Chrome PNA chặn localhost)
chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message || message.action !== "API_DETECT_SENTENCES") return;
  const apiUrl = message.url || "http://localhost:8000/api/v1/detect/sentences";
  fetch(apiUrl, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(message.payload || {}),
  })
    .then(async (res) => {
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        sendResponse({
          ok: false,
          error: formatApiDetail(data.detail, res.status),
        });
        return;
      }
      sendResponse({ ok: true, data });
    })
    .catch(() => {
      sendResponse({
        ok: false,
        error: "Không thể kết nối FastAPI server. Hãy chắc chắn 'start_server.bat' đang chạy!",
      });
    });
  return true;
});
