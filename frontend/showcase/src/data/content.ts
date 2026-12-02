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
      topLeft: "VERITEXT // PHÁP Y VĂN BẢN V3.1",
      topLeftShort: "VERITEXT V3.1",
      topCenter: "VI 98.58% · EN 95.08% · CUDA GPU",
      bottomLeft: "CUỘN ĐỂ KHÁM PHÁ",
      bottomRight: "SQL SERVER 2022 · RBAC",
      openWorkspace: "Mở Phòng Thẩm Định",
      openWorkspaceShort: "Mở App",
    },
    hero: {
      eyebrow: "HỆ THỐNG THẨM ĐỊNH SONG NGỮ ANH — VIỆT",
      h1Lines: ["Chuẩn mực liêm chính", "học thuật."],
      sub: "Định tuyến tự động PhoBERT v2 & Ensemble 3 PLMs, bóc tách XAI từng câu và chống qua mặt ký tự ẩn.",
      ctaPrimary: "Mở Phòng Thẩm Định",
      ctaSecondary: "Xem xác thực PDF QR",
    },
    preview: {
      docTitle: "Biên bản XAI — TieuLuan_K16_Nhom04.docx",
      routeBadge: "ROUTER: TIẾNG VIỆT (PHOBERT V2 + PYVI)",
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
      title: "Thiết kế cho quy trình chấm bài & bảo vệ đồ án.",
      desc: "Ba tác vụ cốt lõi chạy hoàn toàn trên hạ tầng nội bộ và lưu vết SQL Server 2022.",
      items: [
        {
          num: "01",
          tag: "CHẤM LỚP HÀNG LOẠT",
          title: "Thả tệp .ZIP cả lớp, xuất bảng Excel trong một nhịp.",
          summary:
            "Giải nén an toàn (chống Zip Slip / Zip Bomb), đọc cả bảng biểu .DOCX, .PDF scan qua EasyOCR và xuất báo cáo tổng hợp .XLSX.",
          meta: ["BATCH .ZIP → .XLSX", "ANTI-ZIP-BOMB", "DOCX TABLE PARSER"],
        },
        {
          num: "02",
          tag: "ĐỊNH TUYẾN SONG NGỮ",
          title: "Tự nhận diện Việt — Anh, chọn đúng mô hình tối ưu.",
          summary:
            "Văn bản Việt đi qua PhoBERT base v2 + PyVi; văn bản Anh đi qua Ensemble 3 PLMs (BERT + RoBERTa + Longformer 1024) với Temperature Scaling.",
          meta: ["PHOBERT V2 (VI)", "ENSEMBLE 3 PLMS (EN)", "SLIDING WINDOW"],
        },
        {
          num: "03",
          tag: "CHỨNG THỰC BIÊN BẢN",
          title: "Xuất PDF A4 có chữ ký số HMAC-SHA256 & mã QR.",
          summary:
            "Mỗi biên bản thẩm định được băm khóa HMAC-SHA256 lưu trên SQL Server, cho phép hội đồng quét QR kiểm tra tính nguyên vẹn tức thì.",
          meta: ["PDF REPORTLAB A4", "HMAC-SHA256", "QR VERIFICATION"],
        },
      ],
    },
    metrics: {
      index: "03 / THÔNG SỐ THỰC NGHIỆM",
      title: "Kiểm chứng định lượng trên tập dữ liệu chuẩn hóa.",
      desc: "Mọi chỉ số được đo trực tiếp trên tập kiểm thử độc lập trong backend/output/.",
      stats: [
        {
          value: 98.58,
          decimals: 2,
          suffix: "%",
          label: "Accuracy Tiếng Việt",
          sub: "PhoBERT v2 · 15.000 mẫu Tiền ChatGPT (≤ 2022) · AUC 99.89%",
        },
        {
          value: 95.08,
          decimals: 2,
          suffix: "%",
          label: "Accuracy Tiếng Anh Đa Miền",
          sub: "Ensemble 3 PLMs + Stacking Meta-Classifier · 12.000 mẫu · AUC 98.60%",
        },
        {
          value: 83.33,
          decimals: 2,
          suffix: "%",
          label: "TOEFL Zero-Shot OOD",
          sub: "252 bài luận ngoại miền · Recall đạt 100.00% · AUC 96.82%",
        },
        {
          value: 30,
          decimals: 0,
          suffix: "/30",
          label: "Kiểm thử Tự động Xanh",
          sub: "Unit & Integration E2E (Forensics, Batch .ZIP, RBAC, PDF QR)",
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
      topLeft: "VERITEXT // TEXT FORENSICS V3.1",
      topLeftShort: "VERITEXT V3.1",
      topCenter: "VI 98.58% · EN 95.08% · CUDA GPU",
      bottomLeft: "SCROLL TO EXPLORE",
      bottomRight: "SQL SERVER 2022 · RBAC",
      openWorkspace: "Open Workspace",
      openWorkspaceShort: "Workspace",
    },
    hero: {
      eyebrow: "BILINGUAL AI TEXT FORENSICS SYSTEM",
      h1Lines: ["Academic integrity,", "forensically verified."],
      sub: "Dynamic routing across PhoBERT v2 & 3-PLM Ensemble, sentence-level XAI, and anti-bypass normalization.",
      ctaPrimary: "Open Workspace",
      ctaSecondary: "Verify PDF QR",
    },
    preview: {
      docTitle: "XAI Report — Thesis_Draft_EN_04.docx",
      routeBadge: "ROUTER: ENGLISH (BERT + ROBERTA + LONGFORMER)",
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
      title: "Engineered for classroom grading and thesis defense.",
      desc: "Three core academic workflows running on-premise with SQL Server 2022 audit trails.",
      items: [
        {
          num: "01",
          tag: "BATCH CLASSROOM GRADING",
          title: "Drop a .ZIP archive, export an Excel gradebook in one pass.",
          summary:
            "Hardened extraction against Zip Slip/Zip Bomb, parses .DOCX tables and scanned .PDF via EasyOCR, and exports .XLSX reports.",
          meta: ["BATCH .ZIP → .XLSX", "ANTI-ZIP-BOMB", "DOCX TABLE PARSER"],
        },
        {
          num: "02",
          tag: "DYNAMIC BILINGUAL ROUTER",
          title: "Detects Vietnamese & English automatically per document.",
          summary:
            "Routes Vietnamese to PhoBERT v2 + PyVi and English to a calibrated Ensemble of BERT, RoBERTa, and Longformer (1024 tokens).",
          meta: ["PHOBERT V2 (VI)", "ENSEMBLE 3 PLMS (EN)", "SLIDING WINDOW"],
        },
        {
          num: "03",
          tag: "CRYPTOGRAPHIC PDF SEAL",
          title: "A4 audit reports signed with HMAC-SHA256 & QR code.",
          summary:
            "Every inspection record is hashed and persisted in SQL Server so committees can verify PDF authenticity via QR scan.",
          meta: ["PDF REPORTLAB A4", "HMAC-SHA256", "QR VERIFICATION"],
        },
      ],
    },
    metrics: {
      index: "03 / EMPIRICAL BENCHMARKS",
      title: "Evaluated on curated pre-2022 & multi-domain corpora.",
      desc: "All metrics are measured on held-out test splits recorded in backend/output/.",
      stats: [
        {
          value: 98.58,
          decimals: 2,
          suffix: "%",
          label: "Vietnamese Test Accuracy",
          sub: "PhoBERT v2 · 15,000 Pre-ChatGPT samples (≤ 2022) · AUC 99.89%",
        },
        {
          value: 95.08,
          decimals: 2,
          suffix: "%",
          label: "English Multi-Domain Acc",
          sub: "3-PLM Ensemble + Stacking Meta-Classifier · 12,000 samples · AUC 98.60%",
        },
        {
          value: 83.33,
          decimals: 2,
          suffix: "%",
          label: "TOEFL Zero-Shot OOD",
          sub: "252 unseen essays · 100.00% Recall · AUC 96.82%",
        },
        {
          value: 30,
          decimals: 0,
          suffix: "/30",
          label: "Automated Test Suite",
          sub: "Unit & Integration E2E (Forensics, Batch .ZIP, RBAC, PDF QR)",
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
