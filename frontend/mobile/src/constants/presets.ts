import type { StrictnessPreset } from "../api/types";

export interface DetectionPresetMeta {
  key: StrictnessPreset;
  threshold: number;
  shortLabel: string;
  label: string;
  description: string;
  recommendedFilterQuotes: boolean;
  recommendedFilterReferences: boolean;
}

export const DETECTION_PRESETS: DetectionPresetMeta[] = [
  {
    key: "strict",
    threshold: 0.3,
    shortLabel: "Nghiên cứu KH",
    label: "Nghiên cứu khoa học / Bài báo (30%)",
    description:
      "Siết chặt dấu hiệu AI cho bài báo khoa học, nghiên cứu công bố và báo cáo thực nghiệm.",
    recommendedFilterQuotes: false,
    recommendedFilterReferences: true,
  },
  {
    key: "thesis",
    threshold: 0.35,
    shortLabel: "Khóa luận",
    label: "Khóa luận / Luận văn tốt nghiệp (35%)",
    description:
      "Phù hợp khóa luận, đồ án tốt nghiệp và luận văn cần độ nguyên bản cao.",
    recommendedFilterQuotes: false,
    recommendedFilterReferences: true,
  },
  {
    key: "academic_essay",
    threshold: 0.4,
    shortLabel: "Bài luận",
    label: "Bài luận / Nghị luận / Essay (40%)",
    description:
      "Phù hợp bài luận nghị luận, Essay tiếng Anh (IELTS/TOEFL) và bài phân tích chuyên sâu.",
    recommendedFilterQuotes: false,
    recommendedFilterReferences: true,
  },
  {
    key: "balanced",
    threshold: 0.5,
    shortLabel: "Tiểu luận",
    label: "Tiểu luận / Báo cáo tổng quát (50%)",
    description:
      "Mặc định cân bằng giữa độ nhạy phát hiện văn AI và tỷ lệ chống báo oan.",
    recommendedFilterQuotes: false,
    recommendedFilterReferences: true,
  },
  {
    key: "journalism",
    threshold: 0.55,
    shortLabel: "Báo chí",
    label: "Báo chí / Tin tức / Truyền thông (55%)",
    description:
      "Phù hợp bài báo, bản tin, phóng sự và nội dung PR có nhiều câu trích dẫn phát ngôn.",
    recommendedFilterQuotes: true,
    recommendedFilterReferences: false,
  },
  {
    key: "formal_doc",
    threshold: 0.6,
    shortLabel: "Pháp luật / KT",
    label: "Hành chính / Pháp luật / Kỹ thuật (60%)",
    description:
      "Nới ngưỡng cho văn bản pháp lý, quy định, hợp đồng và đặc tả kỹ thuật dùng mẫu câu chuẩn.",
    recommendedFilterQuotes: true,
    recommendedFilterReferences: true,
  },
  {
    key: "literature",
    threshold: 0.65,
    shortLabel: "Bài văn / VH",
    label: "Bài văn / Văn học / Sáng tác (65%)",
    description:
      "Phù hợp bài làm văn, truyện ngắn, tản văn, cảm thụ văn học — tránh báo nhầm văn phong biểu cảm.",
    recommendedFilterQuotes: true,
    recommendedFilterReferences: false,
  },
  {
    key: "lenient",
    threshold: 0.7,
    shortLabel: "Blog / Nháp",
    label: "Blog / Nội dung số / Tham khảo (70%)",
    description:
      "Phù hợp blog, mạng xã hội, dàn ý hoặc bản nháp — chỉ cảnh báo khi dấu hiệu AI rất rõ.",
    recommendedFilterQuotes: false,
    recommendedFilterReferences: false,
  },
];

const PRESET_MAP: Record<StrictnessPreset, DetectionPresetMeta> =
  DETECTION_PRESETS.reduce(
    (acc, item) => {
      acc[item.key] = item;
      return acc;
    },
    {} as Record<StrictnessPreset, DetectionPresetMeta>
  );

export function normalizePreset(
  preset?: string | null,
  fallback: StrictnessPreset = "balanced"
): StrictnessPreset {
  const clean = String(preset || "")
    .trim()
    .toLowerCase() as StrictnessPreset;
  if (clean && Object.prototype.hasOwnProperty.call(PRESET_MAP, clean)) {
    return clean;
  }
  return fallback;
}

export function getPresetMeta(preset?: string | null): DetectionPresetMeta {
  return PRESET_MAP[normalizePreset(preset)];
}

export function getPresetThreshold(preset?: string | null): number {
  return getPresetMeta(preset).threshold;
}

export function getPresetLabel(preset?: string | null): string {
  return getPresetMeta(preset).label;
}

export function getPresetShortLabel(preset?: string | null): string {
  const meta = getPresetMeta(preset);
  return `${meta.shortLabel} (${Math.round(meta.threshold * 100)}%)`;
}
