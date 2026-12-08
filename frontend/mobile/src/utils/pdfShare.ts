import { Platform } from "react-native";
import { File, Paths } from "expo-file-system";
import * as Sharing from "expo-sharing";
import { getAuthorizedUrl } from "../api/client";

export async function downloadAndSharePdfReport(scanId: number): Promise<void> {
  if (!Number.isFinite(scanId) || scanId <= 0) {
    throw new Error("Mã lượt quét không hợp lệ để xuất Biên bản PDF.");
  }

  const { url, headers } = getAuthorizedUrl(`/api/v1/report/pdf/${scanId}`);
  if (!headers.Authorization) {
    throw new Error("Vui lòng đăng nhập để tải Biên bản Kiểm định PDF.");
  }

  const filename = `AI_Audit_Report_${String(scanId).padStart(6, "0")}.pdf`;

  if (Platform.OS === "web") {
    const response = await fetch(url, {
      method: "GET",
      headers,
    });
    if (!response.ok) {
      let detail = `Không thể tải Biên bản PDF (HTTP ${response.status}).`;
      try {
        const errBody = (await response.json()) as { detail?: string };
        if (errBody?.detail) detail = errBody.detail;
      } catch {
        // Giữ thông báo mặc định
      }
      throw new Error(detail);
    }

    const blob = await response.blob();
    if (typeof window !== "undefined" && typeof document !== "undefined") {
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = filename;
      anchor.target = "_blank";
      document.body.appendChild(anchor);
      anchor.click();
      document.body.removeChild(anchor);
      setTimeout(() => URL.revokeObjectURL(objectUrl), 15000);
    }
    return;
  }

  const targetFile = new File(Paths.cache, filename);
  const downloaded = await File.downloadFileAsync(url, targetFile, {
    headers,
    idempotent: true,
  });

  const canShare = await Sharing.isAvailableAsync();
  if (!canShare) {
    throw new Error(
      "Thiết bị hiện tại chưa hỗ trợ hộp thoại chia sẻ tệp PDF."
    );
  }

  await Sharing.shareAsync(downloaded.uri, {
    mimeType: "application/pdf",
    dialogTitle: "Chia sẻ Biên bản Kiểm định PDF",
  });
}
