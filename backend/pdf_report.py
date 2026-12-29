"""
Module Sinh Báo Cáo Thẩm Định Văn Bản PDF (AI Inspection Audit Report)
Đồ án Chuyên ngành Kỹ thuật Phần mềm: Hệ thống Phát hiện Văn bản do LLM sinh (Ensemble PLMs)
"""

import os
import io
import re
from datetime import datetime
from typing import Dict, Any
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.graphics.shapes import Drawing
from reportlab.graphics.barcode import qr
import auth

# Đăng ký bộ phông chữ Arial đầy đủ (Regular / Bold / Italic / BoldItalic) hỗ trợ tiếng Việt
FONT_REGULAR = "Helvetica"
FONT_BOLD = "Helvetica-Bold"
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _safe_pdf_text(text: Any, max_len: int = 0) -> str:
    """Làm sạch ký tự điều khiển và escape XML an toàn cho ReportLab Paragraph."""
    cleaned = _CONTROL_CHAR_RE.sub("", str(text or ""))
    if max_len > 0 and len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rstrip() + "..."
    return xml_escape(cleaned)


try:
    if os.path.exists(r"C:\Windows\Fonts\arial.ttf"):
        pdfmetrics.registerFont(TTFont("ArialVN", r"C:\Windows\Fonts\arial.ttf"))
        FONT_REGULAR = "ArialVN"
    if os.path.exists(r"C:\Windows\Fonts\arialbd.ttf"):
        pdfmetrics.registerFont(TTFont("ArialVN-Bold", r"C:\Windows\Fonts\arialbd.ttf"))
        FONT_BOLD = "ArialVN-Bold"
    italic_font = FONT_REGULAR
    bold_italic_font = FONT_BOLD
    if os.path.exists(r"C:\Windows\Fonts\ariali.ttf"):
        pdfmetrics.registerFont(TTFont("ArialVN-Italic", r"C:\Windows\Fonts\ariali.ttf"))
        italic_font = "ArialVN-Italic"
    if os.path.exists(r"C:\Windows\Fonts\arialbi.ttf"):
        pdfmetrics.registerFont(TTFont("ArialVN-BoldItalic", r"C:\Windows\Fonts\arialbi.ttf"))
        bold_italic_font = "ArialVN-BoldItalic"
    if FONT_REGULAR == "ArialVN":
        pdfmetrics.registerFontFamily(
            "ArialVN",
            normal=FONT_REGULAR,
            bold=FONT_BOLD,
            italic=italic_font,
            boldItalic=bold_italic_font,
        )
except Exception as e:
    print(f"[!] Cảnh báo nạp font Arial: {e}, dùng font mặc định.")


class NumberedCanvas(canvas.Canvas):
    """Canvas đánh số trang tự động dạng Trang X / Y."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_number(num_pages)
            canvas.Canvas.showPage(self)
        canvas.Canvas.save(self)

    def draw_page_number(self, page_count):
        self.saveState()
        self.setFont(FONT_REGULAR, 8.5)
        self.setFillColor(colors.HexColor("#64748B"))
        # Header line
        self.setStrokeColor(colors.HexColor("#E2E8F0"))
        self.setLineWidth(0.5)
        self.line(40, 800, 555, 800)
        self.drawString(40, 805, "VeriText AI v4 • Hệ thống Giám định Văn bản Hybrid Ensemble (EN/VI)")

        # Footer
        self.line(40, 45, 555, 45)
        page_text = f"Trang {self._pageNumber} / {page_count}"
        self.drawRightString(555, 32, page_text)
        self.drawString(40, 32, "Đồ án Chuyên ngành Kỹ thuật Phần mềm • Bản quyền thuộc Nhóm tác giả")
        self.restoreState()


def generate_pdf_report(scan_data: Dict[str, Any]) -> bytes:
    """
    Sinh tài liệu PDF Báo cáo Giám định Văn bản từ dữ liệu lượt quét.
    :param scan_data: Dictionary chứa thông tin quét, verdict, confidence, sentences, breakdown.
    :return: bytes của tệp PDF sẵn sàng gửi về client.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=40,
        rightMargin=40,
        topMargin=50,
        bottomMargin=50,
    )

    # Định nghĩa các styles chuẩn thẩm mỹ
    title_style = ParagraphStyle(
        "DocTitle",
        fontName=FONT_BOLD,
        fontSize=18,
        leading=22,
        textColor=colors.HexColor("#0F172A"),
        alignment=1,  # Center
    )

    subtitle_style = ParagraphStyle(
        "DocSubTitle",
        fontName=FONT_REGULAR,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#475569"),
        alignment=1,
    )

    section_heading = ParagraphStyle(
        "SectionHeading",
        fontName=FONT_BOLD,
        fontSize=12,
        leading=16,
        textColor=colors.HexColor("#1E293B"),
        spaceBefore=10,
        spaceAfter=6,
    )

    body_style = ParagraphStyle(
        "Body",
        fontName=FONT_REGULAR,
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#334155"),
    )

    body_bold = ParagraphStyle(
        "BodyBold",
        fontName=FONT_BOLD,
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#0F172A"),
    )

    story = []

    # 1. Header & Title
    story.append(Spacer(1, 10))
    story.append(Paragraph("BÁO CÁO GIÁM ĐỊNH NGUỒN GỐC VĂN BẢN", title_style))
    story.append(Spacer(1, 3))
    story.append(Paragraph("AI-GENERATED TEXT INSPECTION &amp; AUDIT CERTIFICATE", subtitle_style))
    story.append(Paragraph("Hệ thống Song ngữ v4: Dual-PLM + GPT-2 VI (Tiếng Việt) &amp; 3-PLM + GPT-2 Hybrid Stacking (Tiếng Anh)", subtitle_style))
    story.append(Spacer(1, 12))

    # 2. Thông tin thẩm định & Mã QR Chống Giả Mạo (Metadata + Cryptographic QR Verification)
    scan_id = scan_data.get("id", "N/A")
    timestamp_str = scan_data.get("timestamp") or scan_data.get("created_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    doc_title = scan_data.get("title") or scan_data.get("filename") or "Văn bản phân tích trực tiếp"
    author_name = scan_data.get("author_name") or "Khách vãng lai"
    lang_code = scan_data.get("language", "en")
    is_vi = lang_code == "vi"
    word_count = int(scan_data.get("word_count") or 0)
    char_count = int(scan_data.get("char_count") or 0)
    proc_time = float(scan_data.get("inference_time_ms") or 0.0)
    ai_prob_meta = float(scan_data.get("ai_probability") or 0.0)
    details_meta = scan_data.get("details") or {}
    chunk_meta = (details_meta.get("model_breakdown") or {}).get("chunk_analysis") or {}
    chunk_count_meta = int(chunk_meta.get("chunk_count") or 1)
    if is_vi:
        method_label = (
            f"Hybrid v4 VI: PhoBERT + XLM-R + GPT-2 ({chunk_count_meta} đoạn)"
            if chunk_count_meta > 1
            else "Hybrid v4 VI: PhoBERT + XLM-R + GPT-2"
        )
    else:
        method_label = "Hybrid v4 EN: 3 PLMs + GPT-2 Stacking"

    audit_code = scan_data.get("audit_code")
    if not audit_code and isinstance(scan_id, int):
        audit_code = auth.compute_audit_code(scan_id=scan_id, ai_probability=ai_prob_meta, word_count=word_count)
    elif not audit_code:
        audit_code = f"AUDIT-{scan_id}"

    base_verify_url = scan_data.get("verify_base_url") or "http://localhost:8000"
    verify_url = f"{base_verify_url.rstrip('/')}/workspace?verify={audit_code}"

    # Tạo mã QR vector sắc nét nhúng trực tiếp vào biên bản PDF
    qr_widget = qr.QrCodeWidget(verify_url)
    qr_bounds = qr_widget.getBounds()
    qr_w = max(qr_bounds[2] - qr_bounds[0], 1.0)
    qr_h = max(qr_bounds[3] - qr_bounds[1], 1.0)
    qr_size = 64.0
    qr_drawing = Drawing(qr_size, qr_size, transform=[qr_size / qr_w, 0, 0, qr_size / qr_h, 0, 0])
    qr_drawing.add(qr_widget)

    meta_inner_data = [
        [
            Paragraph("<b>Mã xác thực:</b>", body_style),
            Paragraph(xml_escape(str(audit_code)), body_bold),
            Paragraph("<b>Thời gian:</b>", body_style),
            Paragraph(xml_escape(str(timestamp_str)), body_style),
        ],
        [
            Paragraph("<b>Tên tài liệu:</b>", body_style),
            Paragraph(xml_escape(str(doc_title)[:40]), body_bold),
            Paragraph("<b>Độ dài:</b>", body_style),
            Paragraph(f"{word_count:,} từ ({char_count:,} ký tự)", body_style),
        ],
        [
            Paragraph("<b>Phương pháp:</b>", body_style),
            Paragraph(method_label, body_style),
            Paragraph("<b>Người quét:</b>", body_style),
            Paragraph(f"{xml_escape(str(author_name)[:26])} ({proc_time} ms)", body_style),
        ],
    ]
    class_code_meta = str(scan_data.get("class_code") or "").strip()
    preset_used_meta = str(details_meta.get("preset_used") or scan_data.get("preset_used") or "").strip()
    if class_code_meta or preset_used_meta:
        meta_inner_data.append([
            Paragraph("<b>Thể loại / Ngưỡng AI:</b>", body_style),
            Paragraph(xml_escape((preset_used_meta or "Tiểu luận / Báo cáo tổng quát (50%)")[:44]), body_style),
            Paragraph("<b>Lớp / Ngôn ngữ:</b>", body_style),
            Paragraph(
                xml_escape(f"{class_code_meta} • " if class_code_meta else "") + ("Tiếng Việt" if is_vi else "Tiếng Anh"),
                body_bold if class_code_meta else body_style,
            ),
        ])
    meta_inner_table = Table(meta_inner_data, colWidths=[78, 145, 72, 136])
    meta_inner_table.setStyle(TableStyle([
        ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))

    qr_caption = ParagraphStyle(
        "QrCaption",
        fontName=FONT_REGULAR,
        fontSize=6.8,
        leading=8.5,
        textColor=colors.HexColor("#475569"),
        alignment=1,
    )
    qr_cell_table = Table(
        [[qr_drawing], [Paragraph("Quét QR xác thực<br/>chống giả mạo PDF", qr_caption)]],
        colWidths=[80],
    )
    qr_cell_table.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))

    meta_table = Table([[meta_inner_table, qr_cell_table]], colWidths=[431, 84])
    meta_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#CBD5E1")),
        ("LINEBEFORE", (1, 0), (1, 0), 0.5, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(meta_table)
    story.append(Spacer(1, 14))

    # 3. Khung kết luận chính thức (Official Verdict Box)
    raw_verdict = scan_data.get("verdict") or scan_data.get("label") or ""
    ai_prob = float(scan_data.get("ai_probability") or 0.0)
    is_ai = raw_verdict == "AI-generated" or (not raw_verdict and ai_prob >= 0.5)
    human_prob = 1.0 - ai_prob
    confidence = xml_escape(str(scan_data.get("confidence", "Cao")))

    box_bg = colors.HexColor("#FEF2F2") if is_ai else colors.HexColor("#F0FDF4")
    box_border = colors.HexColor("#EF4444") if is_ai else colors.HexColor("#10B981")
    verdict_text_color = colors.HexColor("#B91C1C") if is_ai else colors.HexColor("#047857")
    verdict_title = "KẾT LUẬN: VĂN BẢN DO TRÍ TUỆ NHÂN TẠO SINH (AI-GENERATED)" if is_ai else "KẾT LUẬN: VĂN BẢN DO CON NGƯỜI TỰ NHIÊN VIẾT (HUMAN-WRITTEN)"

    verdict_p_style = ParagraphStyle(
        "VerdictTitle",
        fontName=FONT_BOLD,
        fontSize=13,
        leading=16,
        textColor=verdict_text_color,
        alignment=1,
    )

    verdict_sub_style = ParagraphStyle(
        "VerdictSub",
        fontName=FONT_REGULAR,
        fontSize=10,
        leading=14,
        textColor=colors.HexColor("#1E293B"),
        alignment=1,
    )

    tier_map_pdf = {
        "AI_PURE": "AI sinh toàn phần (Pure AI)",
        "HYBRID_MIXED": "Văn bản lai: Trộn Người + AI (Hybrid)",
        "AI_ASSISTED": "Nghi vấn AI biên tập / Paraphrase",
        "HUMAN_PURE": "Tự viết hoàn toàn (Human-Written)",
    }
    raw_tier = scan_data.get("authorship_tier") or details_meta.get("authorship_tier")
    tier_code = raw_tier.get("code") if isinstance(raw_tier, dict) else str(raw_tier or "")
    tier_display = tier_map_pdf.get(tier_code, "")

    verdict_content = [
        [Paragraph(f"<b>{verdict_title}</b>", verdict_p_style)],
        [Spacer(1, 4)],
        [Paragraph(
            f"Xác suất AI sinh: <b>{ai_prob*100:.2f}%</b> &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"Xác suất Người viết: <b>{human_prob*100:.2f}%</b> &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"Độ tin cậy: <b>{confidence}</b>",
            verdict_sub_style
        )],
    ]
    if tier_display:
        verdict_content.append([Paragraph(f"Phân loại mức độ can thiệp: <b>{xml_escape(tier_display)}</b>", verdict_sub_style)])

    verdict_table = Table(verdict_content, colWidths=[515])
    verdict_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), box_bg),
        ("BOX", (0, 0), (-1, -1), 1.5, box_border),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
    ]))
    story.append(verdict_table)
    story.append(Spacer(1, 10))

    # 3b. Khung Cảnh báo Gian lận Kỹ thuật (Anti-Bypass Alert) nếu phát hiện
    has_bypass = bool(scan_data.get("has_bypass_warning"))
    bypass_report = scan_data.get("bypass_report") or details_meta.get("bypass_report") or {}
    if not isinstance(bypass_report, dict):
        bypass_report = {}
    if has_bypass or bypass_report.get("has_bypass_warning"):
        bypass_summary = xml_escape(str(bypass_report.get("summary") or "Phát hiện dấu hiệu chèn ký tự ẩn hoặc ký tự đồng hình nhằm qua mặt bộ lọc AI."))
        flagged = bypass_report.get("flagged_samples") or []
        flagged_str = f"<br/><b>Từ nghi vấn bị can thiệp:</b> {xml_escape(', '.join(flagged[:6]))}" if flagged else ""
        bypass_alert_table = Table(
            [[Paragraph(f"<b>[!] CẢNH BÁO TIỂU XẢO QUA MẶT AI (ANTI-BYPASS ALERT)</b><br/>{bypass_summary}{flagged_str}", body_style)]],
            colWidths=[515],
        )
        bypass_alert_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF7ED")),
            ("BOX", (0, 0), (-1, -1), 1.2, colors.HexColor("#EA580C")),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ]))
        story.append(bypass_alert_table)
        story.append(Spacer(1, 10))

    # 3c. Bảng Bằng Chứng Giải Thích Ngôn Ngữ Học (Explainable AI - XAI)
    xai = scan_data.get("xai_metrics") or details_meta.get("xai_metrics")
    if isinstance(xai, dict) and xai.get("burstiness_score") is not None:
        sent_stats = xai.get("sentence_stats") or {}
        if not isinstance(sent_stats, dict):
            sent_stats = {}
        story.append(Paragraph("<b>1. Bằng Chứng Giải Thích Ngôn Ngữ Học (Explainable AI - XAI)</b>", section_heading))
        b_score = xai.get("burstiness_score", 0.0)
        p_score = xai.get("perplexity_score", 0.0)
        lex_score = xai.get("lexical_diversity", 0.0)
        cliches = xai.get("ai_cliches") or []
        cliche_text = ", ".join(f'"{c["phrase"]}" (x{c["count"]})' for c in cliches[:6]) if cliches else "Không phát hiện cụm từ văn mẫu AI"

        xai_rows = [
            [
                Paragraph("<b>Chỉ số ngôn ngữ học</b>", body_bold),
                Paragraph("<b>Điểm số</b>", body_bold),
                Paragraph("<b>Diễn giải chuyên môn (Đối chứng)</b>", body_bold),
            ],
            [
                Paragraph("<b>Burstiness</b> (Độ biến thiên nhịp câu)", body_style),
                Paragraph(f"<b>{b_score}/100</b>", body_style),
                Paragraph(xml_escape(str(xai.get("burstiness_label", ""))), body_style),
            ],
            [
                Paragraph("<b>Perplexity Proxy</b> (Độ bất ngờ)", body_style),
                Paragraph(f"<b>{p_score}/100</b>", body_style),
                Paragraph(xml_escape(str(xai.get("perplexity_label", ""))), body_style),
            ],
            [
                Paragraph("<b>MATTR</b> (Độ đa dạng từ vựng)", body_style),
                Paragraph(f"<b>{lex_score}%</b>", body_style),
                Paragraph(f"TB {sent_stats.get('avg_length', 0)} từ/câu (Độ lệch chuẩn ±{sent_stats.get('std_length', 0)})", body_style),
            ],
            [
                Paragraph("<b>Cụm từ mẫu AI</b> (LLM Clichés)", body_style),
                Paragraph(f"<b>{xai.get('ai_cliche_count', 0)} lượt</b>", body_style),
                Paragraph(xml_escape(cliche_text), body_style),
            ],
        ]
        xai_table = Table(xai_rows, colWidths=[175, 70, 270])
        xai_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#94A3B8")),
            ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
            ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#F8FAFC")),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(xai_table)
        story.append(Spacer(1, 12))
    else:
        story.append(Spacer(1, 4))

    # 4. Bảng phân rã điểm số các mô hình thành phần (Ensemble Decomposition)
    story.append(Paragraph("<b>2. Đóng Góp Của Mô Hình Đánh Giá (Model Breakdown)</b>", section_heading))

    details = details_meta if isinstance(details_meta, dict) else {}
    mb_root = details.get("model_breakdown") or {}
    mb = (mb_root.get("individual_models") if isinstance(mb_root, dict) else None) or {}
    if not isinstance(mb, dict):
        mb = {}

    if is_vi:
        p_phobert = float(mb.get("phobert", {}).get("probability", ai_prob))
        w_phobert_pct = mb.get("phobert", {}).get("weight_pct", "85.5%")
        breakdown_data = [
            [
                Paragraph("<b>Mô hình nền tảng (PLM / LM)</b>", body_bold),
                Paragraph("<b>Đặc tả kỹ thuật</b>", body_bold),
                Paragraph("<b>Trọng số / Vai trò</b>", body_bold),
                Paragraph("<b>Xác suất dự đoán AI</b>", body_bold),
            ],
            [
                Paragraph("<b>PhoBERT v2 (v4.4)</b> (vinai/phobert-base-v2)", body_style),
                Paragraph("Ngữ cảnh 256 tokens (PyVi + Sliding-Window), hiệu chuẩn T=1.14", body_style),
                Paragraph(f"<b>{w_phobert_pct}</b> (Trụ cột VI)", body_style),
                Paragraph(f"<b>{p_phobert*100:.2f}%</b>", body_style),
            ],
        ]
        if isinstance(mb.get("xlmr"), dict) and mb["xlmr"].get("probability") is not None:
            p_xlmr = float(mb["xlmr"]["probability"])
            w_xlmr_pct = mb["xlmr"].get("weight_pct", "14.5%")
            breakdown_data.append([
                Paragraph("<b>XLM-RoBERTa-base</b> (xlm-roberta-base)", body_style),
                Paragraph("Ngữ cảnh 512 tokens, bắt mạch văn xuôi &amp; học thuật dài, T=0.97", body_style),
                Paragraph(f"<b>{w_xlmr_pct}</b> (Đa ngữ)", body_style),
                Paragraph(f"<b>{p_xlmr*100:.2f}%</b>", body_style),
            ])
        if isinstance(mb.get("phobert_v3"), dict) and mb["phobert_v3"].get("probability") is not None:
            p_anchor = float(mb["phobert_v3"]["probability"])
            breakdown_data.append([
                Paragraph("<b>PhoBERT v3 Anchor</b> (Đối chiếu gốc)", body_style),
                Paragraph("Mô hình neo bảo toàn bài người viết (kiểm soát FPR ≤ 3.02%), T=1.29", body_style),
                Paragraph("<b>Neo đối chiếu</b>", body_style),
                Paragraph(f"<b>{p_anchor*100:.2f}%</b>", body_style),
            ])
        breakdown_data.append([
            Paragraph("<b>GPT-2 VI + Đặc trưng XAI</b>", body_style),
            Paragraph("NlpHUST/gpt2-vietnamese (21 đặc trưng Zero-Shot, Curvature, Burstiness)", body_style),
            Paragraph("Meta-Features", body_style),
            Paragraph("Hoàn tất", body_style),
        ])
        if chunk_count_meta > 1:
            p_mean_c = float(chunk_meta.get("mean_probability", p_phobert))
            p_peak_c = float(chunk_meta.get("peak_probability", p_phobert))
            breakdown_data.append([
                Paragraph(f"<b>Sliding-Window</b> ({chunk_count_meta} đoạn)", body_style),
                Paragraph("Trung bình trọng số theo độ dài &amp; đỉnh cục bộ đoạn nghi AI", body_style),
                Paragraph("Phủ 100% bài", body_style),
                Paragraph(f"TB {p_mean_c*100:.1f}% / Đỉnh {p_peak_c*100:.1f}%", body_style),
            ])
        breakdown_data.append([
            Paragraph("<b>Hybrid Blend v4 (Specialists + v4.6)</b>", body_bold),
            Paragraph("114 đặc trưng • VI 98.04% (FPR 3.02%) • Unseen Qwen/Phi ≥ 84.64%", body_bold),
            Paragraph("<b>100.0%</b>", body_bold),
            Paragraph(f"<b>{ai_prob*100:.2f}% AI</b>", body_bold),
        ])
    else:
        score_longformer = float(mb.get("longformer", {}).get("probability") if mb.get("longformer", {}).get("probability") is not None else (scan_data.get("score_longformer") if scan_data.get("score_longformer") is not None else ai_prob))
        score_bert = float(mb.get("bert", {}).get("probability") if mb.get("bert", {}).get("probability") is not None else (scan_data.get("score_bert") if scan_data.get("score_bert") is not None else ai_prob))
        score_roberta = float(mb.get("roberta", {}).get("probability") if mb.get("roberta", {}).get("probability") is not None else (scan_data.get("score_roberta") if scan_data.get("score_roberta") is not None else ai_prob))
        w_bert_pct = mb.get("bert", {}).get("weight_pct", "53.7%")
        w_roberta_pct = mb.get("roberta", {}).get("weight_pct", "10.0%")
        w_long_pct = mb.get("longformer", {}).get("weight_pct", "36.3%")
        breakdown_data = [
            [
                Paragraph("<b>Mô hình nền tảng (PLM / LM)</b>", body_bold),
                Paragraph("<b>Đặc tả kỹ thuật</b>", body_bold),
                Paragraph("<b>Trọng số / Vai trò</b>", body_bold),
                Paragraph("<b>Xác suất dự đoán AI</b>", body_bold),
            ],
            [
                Paragraph("<b>BERT</b> (bert-base-uncased)", body_style),
                Paragraph("Ngữ cảnh 512 tokens, tối ưu cấu trúc câu và luận điểm (T=0.99)", body_style),
                Paragraph(f"<b>{w_bert_pct}</b> (Trụ cột)", body_style),
                Paragraph(f"<b>{score_bert*100:.2f}%</b>", body_style),
            ],
            [
                Paragraph("<b>Longformer</b> (longformer-base-4096)", body_style),
                Paragraph("Ngữ cảnh 1024 tokens, Sliding Window Attention bài dài (T=1.18)", body_style),
                Paragraph(f"<b>{w_long_pct}</b>", body_style),
                Paragraph(f"<b>{score_longformer*100:.2f}%</b>", body_style),
            ],
            [
                Paragraph("<b>RoBERTa</b> (roberta-base)", body_style),
                Paragraph("Ngữ cảnh 512 tokens, nhạy biến thể AI &amp; Paraphrase (T=1.16)", body_style),
                Paragraph(f"<b>{w_roberta_pct}</b>", body_style),
                Paragraph(f"<b>{score_roberta*100:.2f}%</b>", body_style),
            ],
            [
                Paragraph("<b>GPT-2 Zero-Shot + XAI</b>", body_style),
                Paragraph("21 đặc trưng Log-Likelihood, Fast-DetectGPT Curvature, Log-Rank, Burstiness", body_style),
                Paragraph("Meta-Features", body_style),
                Paragraph("Hoàn tất", body_style),
            ],
            [
                Paragraph("<b>Hybrid Stacking v4 (HGB Calibrated)</b>", body_bold),
                Paragraph("31 đặc trưng • EN 95.67% (FPR 1.67%) • TOEFL 96.83% • Unseen ≥ 93.00%", body_bold),
                Paragraph("<b>100.0%</b>", body_bold),
                Paragraph(f"<b>{ai_prob*100:.2f}% AI</b>", body_bold),
            ],
        ]

    breakdown_table = Table(breakdown_data, colWidths=[165, 180, 85, 85])
    breakdown_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#94A3B8")),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F1F5F9")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(breakdown_table)
    story.append(Spacer(1, 14))

    # 5. Phân tích chi tiết cấp câu (Sentence-Level AI Hotspots)
    sentences = details.get("sentences", [])
    if sentences:
        story.append(Paragraph("<b>3. Phân Tích Chi Tiết Cấp Câu (AI Hotspots)</b>", section_heading))
        story.append(Paragraph("Hệ thống bóc tách văn bản thành từng câu độc lập để xác định cụ thể các đoạn văn có sự can thiệp của AI:", body_style))
        story.append(Spacer(1, 6))

        sent_rows = [
            [
                Paragraph("<b>STT</b>", body_bold),
                Paragraph("<b>% AI</b>", body_bold),
                Paragraph("<b>Mức độ</b>", body_bold),
                Paragraph("<b>Nội dung câu phân tích</b>", body_bold),
            ]
        ]

        for s_idx, s in enumerate(sentences[:30], start=1):  # Tối đa 30 câu đầu tiên trong báo cáo PDF để tránh tràn trang
            if not isinstance(s, dict):
                continue
            h_color = str(s.get("highlight_color") or "green")
            color_hex = "#EF4444" if h_color == "red" else "#EAB308" if h_color == "yellow" else "#10B981"
            assessment = str(s.get("assessment") or "")
            if h_color == "red":
                level_text = "Chắc chắn AI"
            elif h_color == "yellow":
                level_text = "Nghi vấn"
            elif "Tiêu đề" in assessment:
                level_text = "Tiêu đề / Trung tính"
            else:
                level_text = "Tự nhiên"

            row = [
                Paragraph(str(s.get("sentence_index", s_idx)), body_style),
                Paragraph(f"<b>{_safe_pdf_text(s.get('ai_percentage', '0%'))}</b>", body_style),
                Paragraph(f"<font color='{color_hex}'><b>{level_text}</b></font>", body_style),
                Paragraph(_safe_pdf_text(s.get("sentence", ""), max_len=650), body_style),
            ]
            sent_rows.append(row)

        sent_table = Table(sent_rows, colWidths=[30, 50, 75, 360])
        sent_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#94A3B8")),
            ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#E2E8F0")),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(sent_table)

    # 6. Nhận xét & Phê duyệt chính thức của Giảng viên (nếu giảng viên đã đánh giá bài nộp)
    review_status = str(scan_data.get("review_status") or "").strip().lower()
    teacher_note = str(scan_data.get("teacher_note") or "").strip()
    reviewed_by = str(scan_data.get("reviewed_by") or "").strip()
    reviewed_by_org = str(scan_data.get("reviewed_by_org") or "").strip()
    reviewed_at = str(scan_data.get("reviewed_at") or "").strip()
    section_idx = 4
    if review_status or teacher_note:
        status_map = {
            "approved": ("ĐẠT YÊU CẦU HỌC THUẬT", "#047857", "#ECFDF5", "#6EE7B7"),
            "revise": ("CẦN CHỈNH SỬA LẠI BÀI VIẾT", "#B45309", "#FFFBEB", "#FCD34D"),
            "interview": ("YÊU CẦU GIẢI TRÌNH TRỰC TIẾP", "#B91C1C", "#FEF2F2", "#FCA5A5"),
        }
        st_label, st_color, st_bg, st_border = status_map.get(
            review_status,
            ("ĐÃ GHI NHẬN ĐÁNH GIÁ", "#1E293B", "#F8FAFC", "#CBD5E1"),
        )
        story.append(Spacer(1, 10))
        story.append(Paragraph(f"<b>{section_idx}. Nhận Xét &amp; Phê Duyệt Của Giảng Viên</b>", section_heading))
        section_idx += 1

        meta_line_parts = []
        if reviewed_by:
            meta_line_parts.append(f"<b>Giảng viên:</b> {xml_escape(reviewed_by)}")
        if reviewed_by_org:
            meta_line_parts.append(f"<b>Đơn vị:</b> {xml_escape(reviewed_by_org)}")
        if class_code_meta:
            meta_line_parts.append(f"<b>Lớp học phần:</b> {xml_escape(class_code_meta)}")
        if reviewed_at:
            meta_line_parts.append(f"<b>Thời điểm:</b> {xml_escape(reviewed_at)}")

        review_rows = [
            [Paragraph(f"<b>Trạng thái duyệt:</b> <font color='{st_color}'><b>{st_label}</b></font>", body_style)]
        ]
        if meta_line_parts:
            review_rows.append([Paragraph(" &nbsp;|&nbsp; ".join(meta_line_parts), body_style)])
        if teacher_note:
            review_rows.append([
                Paragraph(f"<b>Lời phê / Nhận xét:</b> {_safe_pdf_text(teacher_note, max_len=1500)}", body_style)
            ])

        review_table = Table(review_rows, colWidths=[515])
        review_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(st_bg)),
            ("BOX", (0, 0), (-1, -1), 0.9, colors.HexColor(st_border)),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(review_table)

    # 7. Đoạn văn bản mẫu thẩm định (Text Excerpt)
    full_text = scan_data.get("full_text") or scan_data.get("text_snippet") or ""
    if full_text:
        story.append(Spacer(1, 10))
        story.append(Paragraph(f"<b>{section_idx}. Trích Đoạn Văn Bản Được Thẩm Định</b>", section_heading))
        excerpt = _safe_pdf_text(full_text, max_len=700)
        quote_p = Paragraph(f"<i>\"{excerpt}\"</i>", body_style)
        quote_table = Table([[quote_p]], colWidths=[515])
        quote_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ]))
        story.append(quote_table)

    # 8. Lưu ý học thuật: kết quả chỉ mang tính tham khảo
    story.append(Spacer(1, 10))
    disclaimer_p = Paragraph(
        "<b>Lưu ý học thuật (Chỉ mang tính tham khảo):</b> Kết quả phân tích trong biên bản này chỉ đóng vai trò "
        "công cụ hỗ trợ sàng lọc ban đầu, không thay thế quyết định đánh giá của giảng viên và không nên dùng làm "
        "căn cứ duy nhất để đánh giá hay kết luận toàn bộ bài làm của sinh viên. Vui lòng kết hợp xem xét ngữ cảnh "
        "từng câu, tài liệu tham khảo và trao đổi trực tiếp khi cần thiết.",
        body_style,
    )
    disclaimer_table = Table([[disclaimer_p]], colWidths=[515])
    disclaimer_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFFBEB")),
        ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#D97706")),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(disclaimer_table)

    # Build PDF
    doc.build(story, canvasmaker=NumberedCanvas)
    buffer.seek(0)
    return buffer.getvalue()
