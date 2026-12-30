export type Lang = "vi" | "en";

export interface ContentDict {
  hud: {
    topLeft: string;
    topLeftShort: string;
    topCenter: string;
    bottomLeft: string;
    bottomRight: string;
    openWorkspace: string;
    openWorkspaceShort: string;
  };
  hero: {
    eyebrow: string;
    h1Lines: string[];
    sub: string;
    ctaPrimary: string;
    ctaSecondary: string;
  };
  preview: {
    docTitle: string;
    routeBadge: string;
    testLive: string;
    verdictLabel: string;
    verdictValue: string;
    humanProb: string;
    aiProb: string;
    sentences: {
      text: string;
      type: "human" | "ai" | "mixed";
      score: string;
      note: string;
    }[];
  };
  compare: {
    index: string;
    title: string;
    desc: string;
    leftLabel: string;
    rightLabel: string;
    dragHint: string;
    rawLines: string[];
    cleanLines: { text: string; tag: string }[];
  };
  cases: {
    index: string;
    title: string;
    desc: string;
    items: {
      num: string;
      tag: string;
      title: string;
      summary: string;
      meta: string[];
    }[];
  };
  metrics: {
    index: string;
    title: string;
    desc: string;
    stats: {
      value: number;
      decimals: number;
      suffix: string;
      label: string;
      sub: string;
    }[];
    ctaTitle: string;
    ctaButton: string;
  };
  footer: {
    left: string;
    right: string;
  };
}

export const CONTENT: Record<Lang, ContentDict> = {
  vi: {
    hud: {
      topLeft: "VERITEXT // PHÁP Y VĂN BẢN V4.0",
      topLeftShort: "VERITEXT V4.0",
      topCenter: "VI 98.04% · EN 95.67% · 11/11 UNSEEN",
      bottomLeft: "CUỘN ĐỂ KHÁM PHÁ",
      bottomRight: "SQL SERVER 2022 · FP16 1.80 GB",
      openWorkspace: "Mở Phòng Thẩm Định",
      openWorkspaceShort: "Mở App",
    },
    hero: {
      eyebrow: "HỆ THỐNG THẨM ĐỊNH SONG NGỮ ANH — VIỆT (HYBRID V4)",
      h1Lines: ["Chuẩn mực liêm chính", "học thuật."],
      sub: "Định tuyến tự động 8 mô hình Hybrid v4 (PhoBERT + XLM-R + GPT-2 VI & 3 PLMs + GPT-2 EN), đạt 11/11 cổng Unseen LLM, đồng bộ Web, Extension và Mobile App.",
      ctaPrimary: "Mở Phòng Thẩm Định",
      ctaSecondary: "Xem xác thực PDF QR",
    },
    preview: {
      docTitle: "Biên bản XAI — TieuLuan_K16_Nhom04.docx",
      routeBadge: "ROUTER: TIẾNG VIỆT (HYBRID V4: PHOBERT + XLM-R + GPT-2)",
      testLive: "Thử ngay",
      verdictLabel: "KẾT LUẬN TỔNG HỢP",
      verdictValue: "NGHI NGỜ CAO AI (84.6%)",
      humanProb: "Người viết 15.4%",
      aiProb: "AI sinh 84.6%",
      sentences: [
        {
          text: "Trong bài thực nghiệm nhóm K16 tự đo đạc trên máy chủ phòng lab, độ trễ giảm từ 412ms xuống 186ms sau khi tinh chỉnh batch.",
          type: "human",
          score: "11% AI",
          note: "Chi tiết thực nghiệm cụ thể, nhịp câu tự nhiên",
        },
        {
          text: "Bên cạnh đó, việc tích hợp trí tuệ nhân tạo đóng vai trò then chốt trong việc tối ưu hóa quy trình vận hành một cách toàn diện và bền vững.",
          type: "ai",
          score: "94% AI",
          note: "Cụm từ nối khuôn mẫu LLM, độ bùng nổ thấp",
        },
        {
          text: "Nhìn chung, giải pháp này không chỉ nâng cao hiệu suất mà còn mở ra nhiều triển vọng mới cho kỷ nguyên chuyển đổi số giáo dục.",
          type: "ai",
          score: "91% AI",
          note: "Cấu trúc kết đoạn đối xứng điển hình của ChatGPT/Gemini",
        },
      ],
    },
    compare: {
      index: "01 / CHỐNG QUA MẶT (ANTI-BYPASS)",
      title: "Gỡ mặt nạ ký tự ẩn trước khi AI nhìn thấy.",
      desc: "Kéo thanh quét hoặc cuộn để xem bộ tiền xử lý bóc tách Zero-Width Space và Homoglyph Cyrillic đánh lừa detector thông thường.",
      leftLabel: "TRƯỚC: VĂN BẢN NGỤY TRANG",
      rightLabel: "SAU: GIẢI MÃ PHÁP Y + XAI",
      dragHint: "Kéo để đối chiếu",
      rawLines: [
        "Тrí t\u200buệ n\u200bhân t\u200bạo đаng t\u200bhаy đ\u200bổi c\u200bách c\u200bhúng t\u200bа l\u200bàm v\u200biệc.",
        "[Phát hiện: 10 ký tự U+200B Zero-Width + 4 chữ Cyrillic 'Т/а']",
        "Detector thông thường: Bị vỡ token → Báo nhầm 18% AI (Người viết)",
      ],
      cleanLines: [
        {
          text: "Trí tuệ nhân tạo đang thay đổi cách chúng ta làm việc.",
          tag: "ĐÃ CHUẨN HÓA UNICODE",
        },
        {
          text: "Cảnh báo Anti-Bypass: Phát hiện 14 ký tự cố tình chèn qua mặt.",
          tag: "BYPASS FLAG",
        },
        {
          text: "VeriText XAI: Khôi phục nguyên bản → Xác định 93.4% do AI sinh.",
          tag: "CHÍNH XÁC",
        },
      ],
    },
    cases: {
      index: "02 / TÌNH HUỐNG THỰC TẾ",
      title: "Thẩm định AI theo 8 thể loại văn bản & Classroom Drive.",
      desc: "Bốn phân hệ kiểm định nguồn gốc văn bản thực chiến (Nghiên cứu khoa học 30% đến Bài văn/Văn học 65%), vận hành CUDA FP16 nội bộ và đồng bộ SQL Server 2022.",
      items: [
        {
          num: "01",
          tag: "LỚP HỌC & KHO NỘP BÀI TRỰC TUYẾN",
          title: "Nộp bài đa phiên bản v1→v2, chọn 8 thể loại AI, nhập .ZIP & xuất Excel 4 sheet.",
          summary:
            "Tạo lớp sinh mã mời (VT-23D5), cấu hình 8 thể loại văn bản kiểm tra AI (30%–70%), sinh viên tự kiểm tra rồi nộp thẳng bản v1→v2, giảng viên nhập .ZIP (tối đa 100 bài), quét trùng lặp chéo ≥ 75% và xuất Excel 4 sheet + ZIP tệp gốc.",
          meta: ["8 THỂ LOẠI AI · 30%–70%", "CLASSROOM DRIVE · .ZIP", "EXCEL 4 SHEET · 8 BẢNG SQL"],
        },
        {
          num: "02",
          tag: "ĐỊNH TUYẾN HYBRID V4 & BẢN ĐỒ CHƯƠNG MỤC",
          title: "8 mô hình Việt — Anh, vượt 11/11 cổng Unseen Qwen2.5 & Phi-3.5.",
          summary:
            "Định tuyến Hybrid v4 (PhoBERT v4.4 + XLM-R 512 + Anchor + GPT-2 VI & BERT + RoBERTa + Longformer-1024 + GPT-2 EN), chạy FP16 đỉnh 1.80 GB VRAM kèm LRU Inference Cache (< 15 ms), Bản đồ Chương/Mục & Domain Whitelist.",
          meta: ["HYBRID V4 (8 MODELS)", "LRU CACHE < 15 MS", "FP16 1.80 GB VRAM"],
        },
        {
          num: "03",
          tag: "CHỨNG THỰC & LỜI PHÊ GIẢNG VIÊN",
          title: "Xuất PDF A4 in lời phê chính thức, ký số HMAC-SHA256 & QR.",
          summary:
            "Giảng viên duyệt trạng thái và ghi nhận xét trực tiếp lên biên bản PDF A4; mã kiểm chứng HMAC-SHA256 lưu trên SQL Server cho phép quét QR đối chiếu tức thì.",
          meta: ["LECTURER REVIEW", "HMAC-SHA256", "QR VERIFICATION"],
        },
        {
          num: "04",
          tag: "ĐA NỀN TẢNG & SO SÁNH PHIÊN BẢN",
          title: "Đồng bộ Web, Chrome Extension v3.2 & Mobile App React Native.",
          summary:
            "Theo dõi mức giảm % AI giữa bản nháp cũ và mới (Version Diff), đăng nhập Google OAuth 2.0 đồng bộ hồ sơ, chụp ảnh OCR & quét QR PDF trên Mobile Expo, kiểm tra nhanh trên Extension và điều khiển qua Ctrl + K.",
          meta: ["GOOGLE OAUTH 2.0", "MOBILE EXPO · EXTENSION", "VERSION DIFF · CTRL+K"],
        },
      ],
    },
    metrics: {
      index: "03 / THÔNG SỐ THỰC NGHIỆM V4",
      title: "Kiểm chứng định lượng trên 10.602 đầu vào chuẩn hóa.",
      desc: "Đo thực tế trên RTX 3050 CUDA FP16 (đỉnh 1.80 GB VRAM), lưu gốc tại backend/output/v4_final_full_dual_unseen_gate.json.",
      stats: [
        {
          value: 98.04,
          decimals: 2,
          suffix: "%",
          label: "Accuracy Tiếng Việt (v4)",
          sub: "Hybrid Blend v4 (PhoBERT + XLM-R + Anchor + GPT-2 VI) · FPR 3.02% · AUC 99.83%",
        },
        {
          value: 95.67,
          decimals: 2,
          suffix: "%",
          label: "Accuracy Tiếng Anh (v4)",
          sub: "Hybrid Stacking v4 (3 PLMs + GPT-2) · FPR 1.67% · AUC 98.74%",
        },
        {
          value: 96.83,
          decimals: 2,
          suffix: "%",
          label: "TOEFL Zero-Shot OOD",
          sub: "252 bài luận ngoại miền · Recall 100.00% · AUC 99.76% (+13.50% vs v3)",
        },
        {
          value: 11,
          decimals: 0,
          suffix: "/11",
          label: "Cổng Unseen LLM Đạt Chuẩn",
          sub: "Qwen2.5 & Phi-3.5 (S1/S2 ≥ 84.64%) · 51/51 Hệ thống, 68/68 Mô hình & 16/16 Mobile PASS",
        },
      ],
      ctaTitle: "Sẵn sàng kiểm tra văn bản thật?",
      ctaButton: "Vào Phòng Thẩm Định (/workspace)",
    },
    footer: {
      left: "VERITEXT AI · ĐỒ ÁN CHUYÊN NGÀNH KỸ THUẬT PHẦN MỀM",
      right: "FASTAPI · SQL SERVER 2022 · PYTORCH CUDA",
    },
  },
  en: {
    hud: {
      topLeft: "VERITEXT // TEXT FORENSICS V4.0",
      topLeftShort: "VERITEXT V4.0",
      topCenter: "VI 98.04% · EN 95.67% · 11/11 UNSEEN",
      bottomLeft: "SCROLL TO EXPLORE",
      bottomRight: "SQL SERVER 2022 · FP16 1.80 GB",
      openWorkspace: "Open Workspace",
      openWorkspaceShort: "Workspace",
    },
    hero: {
      eyebrow: "BILINGUAL AI TEXT FORENSICS SYSTEM (HYBRID V4)",
      h1Lines: ["Academic integrity,", "forensically verified."],
      sub: "Dynamic routing across 8 Hybrid v4 models (PhoBERT + XLM-R + GPT-2 VI & 3 PLMs + GPT-2 EN), passing 11/11 Unseen LLM gates across Web, Extension, and Mobile.",
      ctaPrimary: "Open Workspace",
      ctaSecondary: "Verify PDF QR",
    },
    preview: {
      docTitle: "XAI Report — Thesis_Draft_EN_04.docx",
      routeBadge: "ROUTER: ENGLISH (HYBRID V4: 3 PLMS + GPT-2)",
      testLive: "Test Live",
      verdictLabel: "OVERALL VERDICT",
      verdictValue: "HIGH AI PROBABILITY (84.6%)",
      humanProb: "Human 15.4%",
      aiProb: "AI-Generated 84.6%",
      sentences: [
        {
          text: "During our lab benchmark on node-04, p95 latency dropped from 412ms to 186ms after tuning the sliding-window batch size.",
          type: "human",
          score: "11% AI",
          note: "Concrete empirical details & natural variance",
        },
        {
          text: "Furthermore, the integration of artificial intelligence plays a pivotal role in comprehensively optimizing operational workflows.",
          type: "ai",
          score: "94% AI",
          note: "Formulaic LLM transition & low perplexity burstiness",
        },
        {
          text: "Overall, this paradigm shift not only enhances efficiency but also unlocks transformative horizons for modern digital education.",
          type: "ai",
          score: "91% AI",
          note: "Symmetric concluding cadence typical of frontier LLMs",
        },
      ],
    },
    compare: {
      index: "01 / ANTI-BYPASS NORMALIZATION",
      title: "Strip invisible adversarial tokens before inference.",
      desc: "Drag or scroll to inspect how forensic preprocessing neutralizes Zero-Width spaces and Cyrillic homoglyphs.",
      leftLabel: "BEFORE: ADVERSARIAL INPUT",
      rightLabel: "AFTER: FORENSIC DECODE + XAI",
      dragHint: "Drag to compare",
      rawLines: [
        "Аrtifici\u200bal int\u200belligence is r\u200beshaping h\u200bow w\u200be w\u200bork.",
        "[Detected: 6 U+200B Zero-Width chars + 1 Cyrillic homoglyph 'А']",
        "Naive Detector: Token fragmentation → False Human (18% AI)",
      ],
      cleanLines: [
        {
          text: "Artificial intelligence is reshaping how we work.",
          tag: "UNICODE NORMALIZED",
        },
        {
          text: "Anti-Bypass Alert: 7 adversarial obfuscation characters stripped.",
          tag: "BYPASS FLAG",
        },
        {
          text: "VeriText XAI: Restored clean tokens → 93.4% AI-generated.",
          tag: "VERIFIED",
        },
      ],
    },
    cases: {
      index: "02 / REAL-WORLD WORKFLOWS",
      title: "8 text-genre AI checks & closed-loop Classroom Drive.",
      desc: "Four real-world AI authorship workflows (from 30% Scientific Research to 65% Literature) running on local CUDA FP16 with SQL Server 2022 persistence.",
      items: [
        {
          num: "01",
          tag: "CLASSROOM DRIVE & BATCH .ZIP",
          title: "Versioned v1→v2 submissions, 8 AI text genres, .ZIP import & 4-sheet Excel.",
          summary:
            "Create courses with join codes, configure 8 genre-specific AI thresholds (30%–70%), submit directly from self-check, import Moodle/email .ZIP archives (up to 100 files), detect ≥ 75% overlap, and export 4-sheet Excel + original-files ZIP.",
          meta: ["8 AI GENRES · 30%–70%", "CLASSROOM DRIVE · .ZIP", "4-SHEET EXCEL · 8 SQL TABLES"],
        },
        {
          num: "02",
          tag: "HYBRID V4 ROUTER & SECTION MAP",
          title: "8 bilingual models passing 11/11 Unseen Qwen2.5 & Phi-3.5 gates.",
          summary:
            "Dispatches Hybrid v4 (PhoBERT v4.4 + XLM-R 512 + Anchor + GPT-2 VI & BERT + RoBERTa + Longformer-1024 + GPT-2 EN) within 1.80 GB FP16 VRAM with < 15 ms LRU Inference Cache and per-section heatbars.",
          meta: ["HYBRID V4 (8 MODELS)", "LRU CACHE < 15 MS", "FP16 1.80 GB VRAM"],
        },
        {
          num: "03",
          tag: "LECTURER REVIEW & PDF SEAL",
          title: "Signed A4 PDF reports with official lecturer evaluation & QR.",
          summary:
            "Lecturers record approval status and feedback directly onto HMAC-SHA256 signed PDF reports backed by SQL Server instant QR verification.",
          meta: ["LECTURER REVIEW", "HMAC-SHA256", "QR VERIFICATION"],
        },
        {
          num: "04",
          tag: "MULTI-PLATFORM & VERSION DIFF",
          title: "Synced across Web, Chrome Extension v3.2 & React Native Mobile.",
          summary:
            "Track sentence-level AI reduction across drafts, sign in or link accounts with Google OAuth 2.0, run camera OCR & PDF QR verification on Expo Mobile, inspect pages via Extension, and navigate via Ctrl + K.",
          meta: ["GOOGLE OAUTH 2.0", "MOBILE EXPO · EXTENSION", "VERSION DIFF · CTRL+K"],
        },
      ],
    },
    metrics: {
      index: "03 / EMPIRICAL BENCHMARKS V4",
      title: "Verified across 10,602 base and unseen LLM inputs.",
      desc: "Measured on RTX 3050 CUDA FP16 (1.80 GB peak GPU), recorded in backend/output/v4_final_full_dual_unseen_gate.json.",
      stats: [
        {
          value: 98.04,
          decimals: 2,
          suffix: "%",
          label: "Vietnamese Test Acc (v4)",
          sub: "Hybrid Blend v4 (PhoBERT + XLM-R + Anchor + GPT-2 VI) · FPR 3.02% · AUC 99.83%",
        },
        {
          value: 95.67,
          decimals: 2,
          suffix: "%",
          label: "English Test Acc (v4)",
          sub: "Hybrid Stacking v4 (3 PLMs + GPT-2) · FPR 1.67% · AUC 98.74%",
        },
        {
          value: 96.83,
          decimals: 2,
          suffix: "%",
          label: "TOEFL Zero-Shot OOD",
          sub: "252 unseen essays · 100.00% Recall · AUC 99.76% (+13.50% vs v3)",
        },
        {
          value: 11,
          decimals: 0,
          suffix: "/11",
          label: "Unseen LLM Gates Passed",
          sub: "Qwen2.5 & Phi-3.5 (S1/S2 ≥ 84.64%) · 51/51 System, 68/68 Model & 16/16 Mobile PASS",
        },
      ],
      ctaTitle: "Ready to inspect real documents?",
      ctaButton: "Launch Workspace (/workspace)",
    },
    footer: {
      left: "VERITEXT AI · SOFTWARE ENGINEERING CAPSTONE",
      right: "FASTAPI · SQL SERVER 2022 · PYTORCH CUDA",
    },
  },
};
