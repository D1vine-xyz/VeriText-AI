"""
Module Xử Lý Chấm Bài Hàng Loạt Lớp Học (.ZIP / Multi-File) & Xuất Bảng Điểm Excel/CSV
Đồ án Chuyên ngành Kỹ thuật Phần mềm (Chủ đề 6): VeriText AI

Tính năng:
1. Giải nén an toàn tệp .ZIP bài nộp từ LMS (Moodle / Google Classroom / Canvas):
   - Chống lỗi bảo mật Zip Slip (path traversal) & Zip Bomb (giới hạn dung lượng + số tệp).
   - Tự động bỏ qua tệp rác hệ thống (__MACOSX, .DS_Store, ~$ temp Office).
   - Hỗ trợ đồng thời kéo thả 1 file .ZIP hoặc chọn nhiều tệp (.docx, .doc, .pdf, .txt).
2. Trích xuất nhãn sinh viên/tệp sạch đẹp và phân tầng rủi ro (High / Moderate / Safe).
3. Xuất Bảng điểm kiểm định chuyên nghiệp dạng Excel (.xlsx) có tô màu Đỏ/Vàng/Xanh
   và dạng CSV chuẩn UTF-8 BOM (mở thẳng bằng Microsoft Excel không lỗi font tiếng Việt).
"""

import csv
import io
import math
import os
import posixpath
import re
import unicodedata
import zipfile
from collections import Counter
from datetime import datetime
from typing import Dict, Any, List, Tuple

from file_parser import extract_text_with_meta, IMAGE_EXTENSIONS
import auth
import text_forensics as tfx

SUPPORTED_DOC_EXTENSIONS = (".txt", ".docx", ".doc", ".pdf") + IMAGE_EXTENSIONS
MAX_BATCH_FILES = 100
MAX_ZIP_ENTRIES = 500
MAX_SINGLE_FILE_BYTES = 15 * 1024 * 1024     # 15 MB / file
MAX_TOTAL_UNCOMPRESSED_BYTES = 100 * 1024 * 1024  # 100 MB / đợt chấm

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_EXCEL_ILLEGAL_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _escape_spreadsheet_cell(value: Any) -> Any:
    """Làm sạch ký tự điều khiển cấm của XML/openpyxl và chống Formula Injection (DDE Injection)."""
    if isinstance(value, str):
        cleaned = _EXCEL_ILLEGAL_CTRL_RE.sub(" ", value)
        if cleaned and cleaned[0] in FORMULA_PREFIXES:
            return "'" + cleaned
        return cleaned
    return value

TIER_LABELS_VI = {
    "AI_PURE": "AI sinh toàn phần",
    "HYBRID_MIXED": "Văn bản lai (Người + AI)",
    "AI_ASSISTED": "Nghi vấn AI biên tập",
    "HUMAN_PURE": "Tự viết hoàn toàn",
}

RISK_LABELS_VI = {
    "high": "Nguy cơ cao",
    "moderate": "Cần xem xét",
    "safe": "An toàn",
}


def classify_risk_level(ai_prob: float, has_bypass_warning: bool = False, threshold: float = 0.5) -> str:
    """Phân loại mức độ rủi ro cho bảng xếp hạng giảng viên (đồng bộ theo ngưỡng chấm)."""
    high_cut = max(0.75, min(0.90, threshold + 0.25))
    mod_cut = threshold if threshold <= 0.45 else max(0.45, threshold - 0.15)
    if has_bypass_warning or ai_prob >= high_cut:
        return "high"
    if ai_prob >= mod_cut:
        return "moderate"
    return "safe"


def parse_student_label(filename: str) -> str:
    """
    Chuẩn hóa đường dẫn/tên tệp thành nhãn hiển thị Sinh viên / Tài liệu gọn gàng.
    Hỗ trợ cả cấu trúc thư mục nộp bài từ Moodle/LMS (vd: '22110001_NguyenVanA_12345_assignsubmission_file_/bai_nop.docx').
    """
    norm_path = (filename or "Khong_ten").replace("\\", "/")
    parts = [p for p in norm_path.split("/") if p]
    base = parts[-1] if parts else "Khong_ten"
    stem, _ = os.path.splitext(base)
    clean_stem = _MULTI_SPACE_RE.sub(" ", _UNDERSCORE_DASH_RE.sub(" ", stem)).strip()

    # Nếu tệp nằm trong thư mục con tên sinh viên (Moodle/Classroom ZIP), ưu tiên giữ danh tính sinh viên
    if len(parts) >= 2:
        parent = parts[-2]
        parent_cleaned = _MOODLE_SUFFIX_RE.sub("", parent)
        parent_label = _MULTI_SPACE_RE.sub(" ", _UNDERSCORE_DASH_RE.sub(" ", parent_cleaned)).strip()
        generic_folders = {"submissions", "bai nop", "bainop", "files", "docs", "data", "upload", "uploads", "root"}
        if (
            parent_label
            and parent_label.lower() not in generic_folders
            and parent_label.lower() not in clean_stem.lower()
        ):
            combined = f"{parent_label} - {clean_stem}" if clean_stem else parent_label
            return combined[:120]

    return clean_stem[:120] if clean_stem else base


def _decode_zip_member_name(info: zipfile.ZipInfo) -> str:
    """Xử lý tên file tiếng Việt trong ZIP chuẩn UTF-8, NFD macOS hoặc CP437/CP1258 fallback."""
    name = info.filename
    if not (info.flag_bits & 0x800):
        raw = None
        try:
            raw = name.encode("cp437")
        except Exception:
            raw = None
        if raw is not None:
            for enc in ("utf-8", "cp1258", "cp1252"):
                try:
                    name = raw.decode(enc)
                    break
                except Exception:
                    continue
    return unicodedata.normalize("NFC", name)


def _safe_truncate_filename(filename: str, max_len: int = 200) -> str:
    """Chuẩn hóa NFC và giới hạn độ dài tên tệp an toàn cho SQL NVARCHAR(255) nhưng giữ nguyên phần mở rộng."""
    clean = unicodedata.normalize("NFC", os.path.basename(filename or "document.txt")).replace("\x00", "").strip()
    clean = _EXCEL_ILLEGAL_CTRL_RE.sub(" ", clean)
    if len(clean) <= max_len:
        return clean or "document.txt"
    stem, ext = os.path.splitext(clean)
    keep = max(16, max_len - len(ext))
    return f"{stem[:keep].rstrip()}{ext}"


def _is_safe_zip_member(member_name: str) -> bool:
    """Chặn Zip Slip path traversal, Windows drive path và lọc rác hệ điều hành/Office."""
    if not member_name or ":" in member_name:
        return False
    norm = posixpath.normpath(member_name.replace("\\", "/"))
    if norm.startswith("/") or norm.startswith("..") or "/../" in f"/{norm}/":
        return False
    parts = [p for p in norm.split("/") if p]
    if not parts:
        return False
    base = parts[-1]
    if any(p == "__MACOSX" or p.startswith(".") for p in parts):
        return False
    if base.startswith("~$"):
        return False
    return base.lower().endswith(SUPPORTED_DOC_EXTENSIONS)


def extract_files_from_uploads(
    uploaded_items: List[Tuple[str, bytes]],
    include_raw_bytes: bool = False,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Nhận danh sách (filename, bytes) gồm tệp tài liệu lẻ hoặc file .ZIP,
    trả về (valid_documents, skipped_files).
    """
    valid_docs: List[Dict[str, Any]] = []
    skipped_files: List[Dict[str, Any]] = []
    total_bytes = 0

    def _process_single_doc(doc_name: str, raw_bytes: bytes):
        nonlocal total_bytes
        if len(valid_docs) >= MAX_BATCH_FILES:
            skipped_files.append({"filename": doc_name, "reason": f"Vượt giới hạn tối đa {MAX_BATCH_FILES} tệp/đợt."})
            return
        if not raw_bytes:
            skipped_files.append({"filename": doc_name, "reason": "Tệp rỗng (0 bytes)."})
            return
        if len(raw_bytes) > MAX_SINGLE_FILE_BYTES:
            skipped_files.append({"filename": doc_name, "reason": "Vượt quá 15 MB."})
            return
        if total_bytes + len(raw_bytes) > MAX_TOTAL_UNCOMPRESSED_BYTES:
            skipped_files.append({"filename": doc_name, "reason": "Vượt tổng dung lượng giải nén 100 MB."})
            return
        total_bytes += len(raw_bytes)

        try:
            meta = extract_text_with_meta(doc_name, raw_bytes)
            text, ext = meta["text"], meta["extension"]
        except Exception as e:
            skipped_files.append({"filename": doc_name, "reason": f"Lỗi đọc tệp: {str(e)}"})
            return

        words = text.split()
        if len(words) < 5:
            skipped_files.append({"filename": doc_name, "reason": "Văn bản quá ngắn (< 5 từ)."})
            return

        safe_base_name = _safe_truncate_filename(doc_name, max_len=200)
        doc_entry = {
            "filename": safe_base_name,
            "student_label": parse_student_label(doc_name),
            "extension": ext,
            "text": text,
            "ocr_used": bool(meta.get("ocr_used")),
            "ocr_pages": int(meta.get("ocr_pages", 0)),
            "ocr_total_pages": int(meta.get("ocr_total_pages", 0)),
            "ocr_note": meta.get("ocr_note", ""),
        }
        if include_raw_bytes:
            doc_entry["raw_bytes"] = raw_bytes
        valid_docs.append(doc_entry)

    for fname, content in uploaded_items:
        lower_name = (fname or "").lower()
        if lower_name.endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(content)) as zf:
                    entries = zf.infolist()
                    if len(entries) > MAX_ZIP_ENTRIES:
                        skipped_files.append({
                            "filename": fname,
                            "reason": f"Tệp ZIP chứa quá nhiều mục ({len(entries)} > {MAX_ZIP_ENTRIES}), chỉ xử lý {MAX_ZIP_ENTRIES} mục đầu.",
                        })
                        entries = entries[:MAX_ZIP_ENTRIES]

                    for info in entries:
                        if len(valid_docs) >= MAX_BATCH_FILES:
                            skipped_files.append({
                                "filename": fname,
                                "reason": f"Đã đạt giới hạn tối đa {MAX_BATCH_FILES} bài hợp lệ/đợt.",
                            })
                            break
                        if total_bytes >= MAX_TOTAL_UNCOMPRESSED_BYTES:
                            skipped_files.append({
                                "filename": fname,
                                "reason": "Đã đạt tổng dung lượng giải nén tối đa 100 MB/đợt.",
                            })
                            break
                        if info.is_dir():
                            continue
                        member_name = _decode_zip_member_name(info)
                        if not _is_safe_zip_member(member_name):
                            continue
                        if info.file_size > MAX_SINGLE_FILE_BYTES:
                            skipped_files.append({"filename": os.path.basename(member_name), "reason": "Tệp trong ZIP > 15 MB."})
                            continue
                        # Đọc giới hạn tối đa MAX_SINGLE_FILE_BYTES + 1 để chống giả mạo header Zip Bomb
                        # Bọc try/except riêng từng tệp để 1 tệp đặt mật khẩu/lỗi nén không làm hủy cả gói ZIP
                        try:
                            with zf.open(info) as member_stream:
                                raw = member_stream.read(MAX_SINGLE_FILE_BYTES + 1)
                        except RuntimeError as enc_err:
                            skipped_files.append({
                                "filename": os.path.basename(member_name),
                                "reason": f"Không giải nén được tệp (có thể đặt mật khẩu): {str(enc_err)}",
                            })
                            continue
                        except Exception as mem_err:
                            skipped_files.append({
                                "filename": os.path.basename(member_name),
                                "reason": f"Tệp trong ZIP bị lỗi giải nén: {str(mem_err)}",
                            })
                            continue
                        if len(raw) > MAX_SINGLE_FILE_BYTES:
                            skipped_files.append({"filename": os.path.basename(member_name), "reason": "Tệp thực tế trong ZIP vượt quá 15 MB."})
                            continue
                        _process_single_doc(member_name, raw)
            except zipfile.BadZipFile:
                skipped_files.append({"filename": fname, "reason": "Tệp ZIP không hợp lệ hoặc bị hỏng."})
            except Exception as e:
                skipped_files.append({"filename": fname, "reason": f"Lỗi giải nén ZIP: {str(e)}"})
        elif lower_name.endswith(SUPPORTED_DOC_EXTENSIONS):
            _process_single_doc(fname, content)
        else:
            skipped_files.append({
                "filename": fname,
                "reason": "Định dạng không hỗ trợ (chỉ chấp nhận .zip, .docx, .doc, .pdf, .txt, .png, .jpg).",
            })

    return valid_docs, skipped_files


def generate_batch_csv_bytes(batch_detail: Dict[str, Any]) -> bytes:
    """Sinh file bảng điểm CSV chuẩn UTF-8 BOM (mở bằng Excel không lỗi tiếng Việt)."""
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "STT",
        "Sinh viên / Tên tệp",
        "Ngôn ngữ",
        "Số từ",
        "Xác suất AI (%)",
        "Mức độ Rủi ro",
        "Phân loại 4 mức",
        "Cảnh báo Bypass",
        "Burstiness (0-100)",
        "Perplexity Proxy (0-100)",
        "Kết luận",
        "Thời gian xử lý (ms)",
        "Mã kiểm định",
    ])

    for idx, s in enumerate(batch_detail.get("submissions", []), start=1):
        lang_txt = "Tiếng Việt" if s.get("language") == "vi" else "Tiếng Anh"
        tier_txt = TIER_LABELS_VI.get(s.get("authorship_tier", ""), s.get("verdict", ""))
        risk_txt = RISK_LABELS_VI.get(s.get("risk_level", "safe"), "An toàn")
        bypass_txt = "CÓ - Phát hiện lách luật" if s.get("has_bypass_warning") else "Không"
        verdict_txt = "AI-generated" if s.get("verdict") == "AI-generated" else "Human-written"

        writer.writerow([
            idx,
            _escape_spreadsheet_cell(s.get("student_label") or s.get("title") or ""),
            lang_txt,
            s.get("word_count", 0),
            f"{float(s.get('ai_probability', 0.0)) * 100:.2f}%",
            risk_txt,
            tier_txt,
            bypass_txt,
            s.get("burstiness_score") if s.get("burstiness_score") is not None else "",
            s.get("perplexity_score") if s.get("perplexity_score") is not None else "",
            verdict_txt,
            s.get("inference_time_ms", 0.0),
            auth.compute_audit_code(
                scan_id=int(s.get("scan_id", 0)),
                ai_probability=float(s.get("ai_probability", 0.0)),
                word_count=int(s.get("word_count", 0)),
            ),
        ])

    return ("\ufeff" + output.getvalue()).encode("utf-8")


def generate_batch_excel_bytes(batch_detail: Dict[str, Any]) -> bytes:
    """
    Sinh bảng điểm kiểm định Excel (.xlsx) chuyên nghiệp bằng openpyxl:
    - Sheet 1: Bảng điểm từng sinh viên có tô màu Đỏ / Vàng / Xanh theo mức rủi ro.
    - Sheet 2: Tổng quan thống kê lớp học dành cho báo cáo giảng viên.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Bang_Diem_Kiem_Dinh"

    # Styles
    title_font = Font(name="Arial", size=14, bold=True, color="0F172A")
    meta_font = Font(name="Arial", size=10, italic=True, color="475569")
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Arial", size=10, color="1E293B")
    bold_font = Font(name="Arial", size=10, bold=True, color="0F172A")

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    fill_high = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
    fill_mod = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    fill_safe = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    fill_bypass = PatternFill(start_color="FFEDD5", end_color="FFEDD5", fill_type="solid")

    thin_side = Side(style="thin", color="CBD5E1")
    border_all = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # Header Metadata
    ws.merge_cells("A1:M1")
    ws["A1"] = _escape_spreadsheet_cell(f"BẢNG ĐIỂM KIỂM ĐỊNH LIÊM CHÍNH HỌC THUẬT — {str(batch_detail.get('batch_name') or 'Lớp học').upper()}")
    ws["A1"].font = title_font
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 28

    ws.merge_cells("A2:M2")
    ws["A2"] = _escape_spreadsheet_cell(
        f"Giảng viên phụ trách: {batch_detail.get('teacher_name', 'Giảng viên')}   |   "
        f"Thời gian chấm: {batch_detail.get('created_at', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))}   |   "
        f"Tổng số bài: {batch_detail.get('total_files', 0)}   |   "
        f"Nguy cơ cao: {batch_detail.get('high_risk_count', 0)}   |   "
        f"Nghi vấn: {batch_detail.get('moderate_risk_count', 0)}   |   "
        f"An toàn: {batch_detail.get('safe_count', 0)}   |   "
        f"Cảnh báo Bypass: {batch_detail.get('bypass_count', 0)}"
    )
    ws["A2"].font = meta_font
    ws.row_dimensions[2].height = 20

    headers = [
        "STT",
        "Sinh viên / Tên tệp",
        "Ngôn ngữ",
        "Số từ",
        "Xác suất AI (%)",
        "Mức độ Rủi ro",
        "Phân loại 4 mức",
        "Cảnh báo Bypass",
        "Burstiness",
        "Perplexity Proxy",
        "Kết luận",
        "Thời gian (ms)",
        "Mã kiểm định",
    ]
    header_row_idx = 4
    ws.row_dimensions[header_row_idx].height = 24
    for col_idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=header_row_idx, column=col_idx, value=text)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border_all

    # Data rows
    for idx, s in enumerate(batch_detail.get("submissions", []), start=1):
        row_idx = header_row_idx + idx
        risk = s.get("risk_level", "safe")
        row_fill = fill_high if risk == "high" else fill_mod if risk == "moderate" else fill_safe

        lang_txt = "Tiếng Việt (VI)" if s.get("language") == "vi" else "Tiếng Anh (EN)"
        tier_txt = TIER_LABELS_VI.get(s.get("authorship_tier", ""), s.get("verdict", ""))
        risk_txt = RISK_LABELS_VI.get(risk, "An toàn")
        bypass_txt = "CÓ (Lách luật)" if s.get("has_bypass_warning") else "Không"

        row_values = [
            idx,
            _escape_spreadsheet_cell(s.get("student_label") or s.get("title") or ""),
            lang_txt,
            int(s.get("word_count", 0)),
            round(float(s.get("ai_probability", 0.0)) * 100, 2),
            risk_txt,
            tier_txt,
            bypass_txt,
            s.get("burstiness_score") if s.get("burstiness_score") is not None else "-",
            s.get("perplexity_score") if s.get("perplexity_score") is not None else "-",
            s.get("verdict", ""),
            round(float(s.get("inference_time_ms", 0.0)), 1),
            auth.compute_audit_code(
                scan_id=int(s.get("scan_id", 0)),
                ai_probability=float(s.get("ai_probability", 0.0)),
                word_count=int(s.get("word_count", 0)),
            ),
        ]

        ws.row_dimensions[row_idx].height = 20
        for col_idx, val in enumerate(row_values, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=_escape_spreadsheet_cell(val))
            cell.font = bold_font if col_idx in (5, 6) else body_font
            cell.fill = fill_bypass if (col_idx == 8 and s.get("has_bypass_warning")) else row_fill
            cell.border = border_all
            if col_idx in (1, 3, 4, 5, 6, 8, 9, 10, 12, 13):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")
            if col_idx == 5:
                cell.number_format = '0.00"%"'

    # Auto-fit column widths (cột M = 22 đủ hiển thị mã VT-000101-XXXXXXXX không bị ###)
    col_widths = [6, 34, 16, 10, 16, 15, 25, 16, 12, 16, 16, 14, 22]
    for col_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.freeze_panes = "A5"

    # Sheet 2: Tổng quan lớp học
    sim_pairs = batch_detail.get("similarity_pairs") or []
    ws2 = wb.create_sheet(title="Tong_Quan_Lop_Hoc")
    summary_rows = [
        ("THỐNG KÊ TỔNG HỢP ĐỢT CHẤM LỚP HỌC", ""),
        ("Tên đợt chấm / Môn học", batch_detail.get("batch_name", "")),
        ("Lớp học phần", batch_detail.get("class_code") or "Không gắn lớp"),
        ("Giảng viên phụ trách", batch_detail.get("teacher_name", "")),
        ("Thời gian thực hiện", batch_detail.get("created_at", "")),
        ("Tổng số bài đã chấm", batch_detail.get("total_files", 0)),
        ("Số bài Nguy cơ cao (Đỏ - Xác suất AI cao hoặc Bypass)", batch_detail.get("high_risk_count", 0)),
        ("Số bài Nghi vấn / Cần xem xét (Vàng)", batch_detail.get("moderate_risk_count", 0)),
        ("Số bài An toàn (Xanh)", batch_detail.get("safe_count", 0)),
        ("Số bài phát hiện tiểu xảo Anti-Bypass", batch_detail.get("bypass_count", 0)),
        ("Số cặp bài nộp trùng lặp chéo (>= 75%)", len(sim_pairs)),
        ("Xác suất AI trung bình toàn lớp (%)", round(float(batch_detail.get("avg_ai_probability", 0.0)) * 100, 2)),
    ]
    for r_idx, (k, v) in enumerate(summary_rows, start=1):
        c1 = ws2.cell(row=r_idx, column=1, value=_escape_spreadsheet_cell(k))
        c2 = ws2.cell(row=r_idx, column=2, value=_escape_spreadsheet_cell(v))
        if r_idx == 1:
            ws2.merge_cells("A1:B1")
            c1.font = title_font
        else:
            c1.font = bold_font
            c2.font = body_font
            c1.border = border_all
            c2.border = border_all
    ws2.column_dimensions["A"].width = 48
    ws2.column_dimensions["B"].width = 32

    # Sheet 3: Cảnh báo Trùng lặp Chéo nội bộ lớp học (Cross-Student Similarity)
    ws3 = wb.create_sheet(title="Canh_Bao_Trung_Lap")
    ws3.merge_cells("A1:G1")
    ws3["A1"] = "CẢNH BÁO TRÙNG LẶP CHÉO NỘI BỘ LỚP HỌC (CROSS-STUDENT SIMILARITY)"
    ws3["A1"].font = title_font
    ws3.row_dimensions[1].height = 26

    ws3.merge_cells("A2:G2")
    ws3["A2"] = (
        f"Thuật toán TF-IDF Cosine (Word N-gram + Char 4-gram ngoại tuyến CPU) | "
        f"Ngưỡng cảnh báo: >= 75% | Phát hiện: {len(sim_pairs)} cặp bài tương đồng bất thường"
    )
    ws3["A2"].font = meta_font
    ws3.row_dimensions[2].height = 20

    sim_headers = [
        "STT",
        "Sinh viên / Bài nộp A",
        "Sinh viên / Bài nộp B",
        "Độ tương đồng (%)",
        "Mức độ cảnh báo",
        "Số từ chung",
        "Nhận định đối chiếu",
    ]
    ws3.row_dimensions[4].height = 24
    for col_idx, text in enumerate(sim_headers, start=1):
        cell = ws3.cell(row=4, column=col_idx, value=text)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border_all

    if not sim_pairs:
        ws3.merge_cells("A5:G5")
        ws3["A5"] = "Không phát hiện cặp bài nộp nào có độ tương đồng >= 75% trong đợt chấm này."
        ws3["A5"].font = body_font
        ws3["A5"].fill = fill_safe
        ws3["A5"].alignment = Alignment(horizontal="center", vertical="center")
        ws3.row_dimensions[5].height = 22
    else:
        for p_idx, pair in enumerate(sim_pairs, start=1):
            r_idx = 4 + p_idx
            is_crit = pair.get("level") == "critical"
            p_fill = fill_high if is_crit else fill_mod
            lvl_txt = "Rất cao (>= 90%)" if is_crit else "Cao (>= 75%)"
            p_vals = [
                p_idx,
                _escape_spreadsheet_cell(pair.get("student_a") or pair.get("title_a") or ""),
                _escape_spreadsheet_cell(pair.get("student_b") or pair.get("title_b") or ""),
                round(float(pair.get("similarity_pct", 0.0)), 1),
                lvl_txt,
                int(pair.get("shared_word_count", 0)),
                pair.get("reason") or "Tương đồng cấu trúc bất thường giữa 2 bài nộp.",
            ]
            ws3.row_dimensions[r_idx].height = 21
            for col_idx, val in enumerate(p_vals, start=1):
                c = ws3.cell(row=r_idx, column=col_idx, value=_escape_spreadsheet_cell(val))
                c.font = bold_font if col_idx in (4, 5) else body_font
                c.fill = p_fill
                c.border = border_all
                c.alignment = Alignment(
                    horizontal="center" if col_idx in (1, 4, 5, 6) else "left",
                    vertical="center",
                )
                if col_idx == 4:
                    c.number_format = '0.0"%"'

    for col_idx, width in enumerate([6, 30, 30, 18, 18, 14, 42], start=1):
        ws3.column_dimensions[get_column_letter(col_idx)].width = width
    ws3.freeze_panes = "A5"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


# ==============================================================================
# KIỂM TRA TƯƠNG ĐỒNG CHÉO NỘI BỘ LỚP HỌC (CROSS-STUDENT SIMILARITY - CPU TF-IDF)
# ==============================================================================

_MOODLE_SUFFIX_RE = re.compile(r"_\d+_assignsubmission_file_?$", flags=re.IGNORECASE)
_UNDERSCORE_DASH_RE = re.compile(r"[_\-]+")
_MULTI_SPACE_RE = re.compile(r"\s{2,}")
_WS_NORM_RE = re.compile(r"\s+")
_UNICODE_WORD_RE = re.compile(r"[^\W_]+", flags=re.UNICODE)


def _extract_similarity_features(text: str) -> Tuple[Counter, set]:
    """Trích xuất tổ hợp Word 1-2 grams & Char 4-grams cho TF-IDF Cosine siêu nhẹ trên CPU."""
    clean = _WS_NORM_RE.sub(" ", str(text or "").lower()).strip()
    words = _UNICODE_WORD_RE.findall(clean)
    feats: Counter = Counter()

    for w in words:
        if len(w) >= 2:
            feats[f"w:{w}"] += 1
    for i in range(len(words) - 1):
        feats[f"b:{words[i]}_{words[i + 1]}"] += 1

    # Bổ sung char 4-gram trên tối đa 4.000 ký tự đầu để bắt trường hợp sửa nhẹ chính tả/dấu câu
    char_src = clean[:4000]
    if len(char_src) >= 4:
        for i in range(0, len(char_src) - 3, 2):
            gram = char_src[i:i + 4]
            if not gram.isspace():
                feats[f"c:{gram}"] += 1

    return feats, set(w for w in words if len(w) >= 2)


def detect_cross_student_similarity(
    docs: List[Dict[str, Any]],
    threshold: float = 0.75,
) -> List[Dict[str, Any]]:
    """
    Đối chiếu độ tương đồng TF-IDF Cosine giữa toàn bộ cặp bài nộp trong cùng 1 đợt chấm lớp học.
    - Chạy hoàn toàn trên CPU trong vài chục mili-giây, không tốn thêm VRAM GPU.
    - Phát hiện các cặp sinh viên chép bài nhau hoặc dùng chung một prompt AI tạo cấu trúc giống hệt nhau.
    """
    n_docs = len(docs or [])
    if n_docs < 2:
        return []

    raw_counters: List[Counter] = []
    word_sets: List[set] = []
    df: Counter = Counter()

    for d in docs:
        c, wset = _extract_similarity_features(d.get("text", ""))
        raw_counters.append(c)
        word_sets.append(wset)
        for term in c.keys():
            df[term] += 1

    # Tính trước bảng tra IDF một lần duy nhất thay vì tính lặp math.log trong vòng lặp lồng nhau
    idf_map: Dict[str, float] = {
        term: math.log((n_docs + 1.0) / (doc_freq + 1.0)) + 1.0
        for term, doc_freq in df.items()
    }

    tfidf_vecs: List[Dict[str, float]] = []
    for c in raw_counters:
        if not c:
            tfidf_vecs.append({})
            continue
        vec: Dict[str, float] = {}
        norm_sq = 0.0
        for term, tf in c.items():
            val = (1.0 + math.log(tf)) * idf_map[term]
            vec[term] = val
            norm_sq += val * val
        norm = math.sqrt(norm_sq) or 1.0
        tfidf_vecs.append({k: v / norm for k, v in vec.items()})

    pairs: List[Dict[str, Any]] = []
    clamped_thresh = max(0.30, min(0.99, float(threshold)))

    for i in range(n_docs):
        vi = tfidf_vecs[i]
        if not vi:
            continue
        for j in range(i + 1, n_docs):
            vj = tfidf_vecs[j]
            if not vj:
                continue
            # Nhân vô hướng trên vector ít phần tử hơn để tối ưu tốc độ
            small, large = (vi, vj) if len(vi) <= len(vj) else (vj, vi)
            dot = sum(val * large[k] for k, val in small.items() if k in large)
            sim = min(1.0, max(0.0, dot))
            if sim >= clamped_thresh:
                shared_words = len(word_sets[i].intersection(word_sets[j]))
                sim_pct = round(sim * 100.0, 1)
                is_crit = sim >= 0.90
                reason = (
                    "Trùng khớp gần như hoàn toàn — nghi vấn sao chép trực tiếp hoặc dùng chung 1 đầu ra AI."
                    if is_crit
                    else "Độ tương đồng cấu trúc & từ vựng cao bất thường giữa 2 bài nộp."
                )
                pairs.append({
                    "scan_id_a": docs[i].get("scan_id"),
                    "student_a": docs[i].get("student_label") or docs[i].get("filename") or f"Bài #{i + 1}",
                    "title_a": docs[i].get("filename") or "",
                    "scan_id_b": docs[j].get("scan_id"),
                    "student_b": docs[j].get("student_label") or docs[j].get("filename") or f"Bài #{j + 1}",
                    "title_b": docs[j].get("filename") or "",
                    "similarity": round(sim, 4),
                    "similarity_pct": sim_pct,
                    "shared_word_count": shared_words,
                    "level": "critical" if is_crit else "high",
                    "reason": reason,
                })

    pairs.sort(key=lambda p: p["similarity"], reverse=True)
    return pairs[:60]


# ==============================================================================
# XUẤT EXCEL (.XLSX) & CSV CHO NHẬT KÝ LỊCH SỬ CÁ NHÂN ĐANG LỌC (ĐỢT 3)
# ==============================================================================

REVIEW_STATUS_EXPORT_VI = {
    "approved": "Đạt yêu cầu",
    "revise": "Cần chỉnh sửa",
    "interview": "Yêu cầu giải trình",
    "": "Chưa duyệt",
}


def generate_history_csv_bytes(items: List[Dict[str, Any]]) -> bytes:
    """Xuất danh sách lịch sử thẩm định đang lọc ra CSV chuẩn UTF-8 BOM (chống Formula Injection)."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "STT",
        "Mã ID",
        "Mã chứng thực",
        "Thời gian",
        "Tên tài liệu / Tệp",
        "Lớp học phần",
        "Người nộp",
        "Ngôn ngữ",
        "Số từ",
        "Kết luận",
        "Xác suất AI (%)",
        "Trạng thái duyệt",
        "Nhận xét Giảng viên",
        "Anti-Bypass",
        "Đã ghim",
    ])

    for idx, it in enumerate(items or [], start=1):
        lang_txt = "Tiếng Việt" if it.get("language") == "vi" else "Tiếng Anh"
        verdict_txt = "AI-Generated" if it.get("verdict") == "AI-generated" else "Người viết"
        review_txt = REVIEW_STATUS_EXPORT_VI.get(str(it.get("review_status") or ""), "Chưa duyệt")
        bypass_txt = "Có cảnh báo" if it.get("has_bypass_warning") else "Không"
        pin_txt = "Có" if it.get("is_pinned") else "Không"
        audit_code = it.get("audit_code") or auth.compute_audit_code(
            scan_id=int(it.get("id", 0)),
            ai_probability=float(it.get("ai_probability", 0.0)),
            word_count=int(it.get("word_count", 0)),
        )
        writer.writerow([
            idx,
            f"#{it.get('id', '')}",
            audit_code,
            it.get("timestamp", ""),
            _escape_spreadsheet_cell(it.get("title") or ""),
            _escape_spreadsheet_cell(it.get("class_code") or ""),
            _escape_spreadsheet_cell(it.get("author_name") or "Khách"),
            lang_txt,
            int(it.get("word_count") or 0),
            verdict_txt,
            f"{float(it.get('ai_probability') or 0.0) * 100:.1f}%",
            review_txt,
            _escape_spreadsheet_cell(it.get("teacher_note") or ""),
            bypass_txt,
            pin_txt,
        ])

    return ("\ufeff" + output.getvalue()).encode("utf-8")


def generate_history_excel_bytes(
    items: List[Dict[str, Any]],
    user_label: str = "Người dùng",
    filter_summary: str = "Toàn bộ danh sách đang hiển thị",
) -> bytes:
    """Sinh tệp Excel (.xlsx) gồm 2 sheet cho Nhật ký thẩm định cá nhân đang lọc."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Nhat_Ky_Tham_Dinh"

    title_font = Font(name="Arial", size=13, bold=True, color="0F172A")
    meta_font = Font(name="Arial", size=10, italic=True, color="475569")
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Arial", size=10, color="1E293B")
    bold_font = Font(name="Arial", size=10, bold=True, color="0F172A")

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    fill_ai = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
    fill_human = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    fill_pin = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")

    thin = Side(style="thin", color="CBD5E1")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)

    total = len(items or [])
    ai_cnt = sum(1 for it in (items or []) if it.get("verdict") == "AI-generated")
    bypass_cnt = sum(1 for it in (items or []) if it.get("has_bypass_warning"))
    pinned_cnt = sum(1 for it in (items or []) if it.get("is_pinned"))
    avg_ai = round(
        (sum(float(it.get("ai_probability") or 0.0) for it in (items or [])) / total) * 100.0, 1
    ) if total > 0 else 0.0

    ws.merge_cells("A1:O1")
    ws["A1"] = "NHẬT KÝ KIỂM ĐỊNH VĂN BẢN — VERITEXT AI"
    ws["A1"].font = title_font
    ws.row_dimensions[1].height = 26

    ws.merge_cells("A2:O2")
    ws["A2"] = _escape_spreadsheet_cell(
        f"Tài khoản xuất: {user_label}  |  Thời điểm: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  |  "
        f"Tổng số bài: {total} (AI: {ai_cnt} · TB {avg_ai}% AI · Anti-Bypass: {bypass_cnt} · Đã ghim: {pinned_cnt})  |  "
        f"Bộ lọc: {filter_summary}"
    )
    ws["A2"].font = meta_font
    ws.row_dimensions[2].height = 20

    headers = [
        "STT", "Mã ID", "Mã chứng thực", "Thời gian", "Tên tài liệu / Tệp",
        "Lớp học phần", "Người nộp", "Ngôn ngữ", "Số từ", "Kết luận",
        "Xác suất AI (%)", "Trạng thái duyệt", "Nhận xét Giảng viên", "Anti-Bypass", "Đã ghim",
    ]
    ws.row_dimensions[4].height = 24
    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=4, column=col_idx, value=h)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border_all

    for idx, it in enumerate(items or [], start=1):
        r_idx = 4 + idx
        is_ai = it.get("verdict") == "AI-generated"
        lang_txt = "Tiếng Việt" if it.get("language") == "vi" else "Tiếng Anh"
        verdict_txt = "AI-Generated" if is_ai else "Người viết"
        review_txt = REVIEW_STATUS_EXPORT_VI.get(str(it.get("review_status") or ""), "Chưa duyệt")
        bypass_txt = "Có cảnh báo" if it.get("has_bypass_warning") else "Không"
        pin_txt = "Đã ghim" if it.get("is_pinned") else ""
        audit_code = it.get("audit_code") or auth.compute_audit_code(
            scan_id=int(it.get("id", 0)),
            ai_probability=float(it.get("ai_probability", 0.0)),
            word_count=int(it.get("word_count", 0)),
        )
        vals = [
            idx,
            f"#{it.get('id', '')}",
            audit_code,
            it.get("timestamp", ""),
            _escape_spreadsheet_cell(it.get("title") or ""),
            _escape_spreadsheet_cell(it.get("class_code") or ""),
            _escape_spreadsheet_cell(it.get("author_name") or "Khách"),
            lang_txt,
            int(it.get("word_count") or 0),
            verdict_txt,
            round(float(it.get("ai_probability") or 0.0) * 100.0, 1),
            review_txt,
            _escape_spreadsheet_cell(it.get("teacher_note") or ""),
            bypass_txt,
            pin_txt,
        ]
        ws.row_dimensions[r_idx].height = 20
        for col_idx, val in enumerate(vals, start=1):
            cell = ws.cell(row=r_idx, column=col_idx, value=_escape_spreadsheet_cell(val))
            cell.font = bold_font if col_idx in (2, 10, 11) else body_font
            cell.border = border_all
            if col_idx in (10, 11):
                cell.fill = fill_ai if is_ai else fill_human
            elif col_idx == 15 and it.get("is_pinned"):
                cell.fill = fill_pin
            cell.alignment = Alignment(
                horizontal="center" if col_idx in (1, 2, 3, 4, 6, 8, 9, 10, 11, 12, 14, 15) else "left",
                vertical="center",
            )
            if col_idx == 11:
                cell.number_format = '0.0"%"'

    col_widths = [6, 9, 22, 19, 34, 15, 22, 13, 9, 14, 15, 18, 36, 14, 11]
    for col_idx, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = w
    ws.freeze_panes = "A5"

    # Sheet 2: Tóm tắt thống kê theo bộ lọc
    ws2 = wb.create_sheet(title="Thong_Ke_Loc")
    stats_rows = [
        ("TỔNG HỢP THỐNG KÊ DANH SÁCH LỊCH SỬ", ""),
        ("Tài khoản xuất báo cáo", user_label),
        ("Bộ lọc đang áp dụng", filter_summary),
        ("Thời điểm xuất", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("Tổng số bài viết", total),
        ("Số bài kết luận AI-Generated", ai_cnt),
        ("Số bài kết luận Người viết", total - ai_cnt),
        ("Xác suất AI trung bình (%)", avg_ai),
        ("Số bài có cảnh báo Anti-Bypass", bypass_cnt),
        ("Số bài đã ghim quan trọng", pinned_cnt),
    ]
    for r_idx, (k, v) in enumerate(stats_rows, start=1):
        c1 = ws2.cell(row=r_idx, column=1, value=_escape_spreadsheet_cell(k))
        c2 = ws2.cell(row=r_idx, column=2, value=_escape_spreadsheet_cell(v))
        if r_idx == 1:
            ws2.merge_cells("A1:B1")
            c1.font = title_font
        else:
            c1.font = bold_font
            c2.font = body_font
            c1.border = border_all
            c2.border = border_all
    ws2.column_dimensions["A"].width = 36
    ws2.column_dimensions["B"].width = 44

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


# ==============================================================================
# XUẤT BẢNG ĐIỂM ĐỢT NỘP BÀI TRỰC TUYẾN (CLASSROOM DRIVE: .XLSX & .CSV)
# ==============================================================================

SUBMISSION_STATUS_EXPORT_VI = {
    "submitted": "Chờ duyệt",
    "approved": "Đạt yêu cầu",
    "revise": "Cần sửa lại",
    "interview": "Mời trao đổi",
}

ACADEMIC_DISCLAIMER_VI = (
    "LƯU Ý HỌC THUẬT: Xác suất AI chỉ mang tính tham khảo hỗ trợ giảng viên đọc duyệt, "
    "không dùng làm căn cứ duy nhất để kết luận hay đánh giá toàn bộ bài làm của sinh viên."
)


def generate_assignment_csv_bytes(assignment_detail: Dict[str, Any]) -> bytes:
    """Xuất danh sách bài nộp mới nhất của một Đợt bài tập ra CSV chuẩn UTF-8 BOM (chống Formula Injection)."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "STT",
        "MSSV",
        "Họ tên sinh viên",
        "Lớp",
        "Phiên bản",
        "Tệp bài nộp gốc",
        "Thời gian nộp",
        "Tiến độ",
        "Ngôn ngữ",
        "Số từ",
        "Xác suất AI (%)",
        "Mức rủi ro",
        "Anti-Bypass",
        "Trạng thái duyệt",
        "Điểm GV",
        "Lời phê Giảng viên",
        "Mã chứng thực",
    ])

    for idx, s in enumerate(assignment_detail.get("submissions") or [], start=1):
        lang_txt = "Tiếng Việt" if s.get("language") == "vi" else "Tiếng Anh"
        risk_txt = RISK_LABELS_VI.get(s.get("risk_level", "safe"), "An toàn")
        bypass_txt = "CÓ (Lách luật)" if s.get("has_bypass_warning") else "Không"
        status_txt = SUBMISSION_STATUS_EXPORT_VI.get(str(s.get("submission_status") or "submitted"), "Chờ duyệt")
        timing_txt = "Nộp muộn" if s.get("is_late") else "Đúng hạn"
        scan_id = int(s.get("scan_id") or 0)
        audit_code = (
            auth.compute_audit_code(
                scan_id=scan_id,
                ai_probability=float(s.get("ai_probability") or 0.0),
                word_count=int(s.get("word_count") or 0),
            )
            if scan_id > 0
            else ""
        )
        writer.writerow([
            idx,
            _escape_spreadsheet_cell(s.get("student_code") or ""),
            _escape_spreadsheet_cell(s.get("student_name") or ""),
            _escape_spreadsheet_cell(s.get("student_class") or ""),
            f"v{int(s.get('version_number') or 1)}",
            _escape_spreadsheet_cell(s.get("original_filename") or ""),
            s.get("submitted_at") or "",
            timing_txt,
            lang_txt,
            int(s.get("word_count") or 0),
            f"{float(s.get('ai_probability') or 0.0) * 100:.2f}%",
            risk_txt,
            bypass_txt,
            status_txt,
            _escape_spreadsheet_cell(s.get("teacher_grade") or ""),
            _escape_spreadsheet_cell(s.get("teacher_feedback") or ""),
            audit_code,
        ])

    return ("\ufeff" + output.getvalue()).encode("utf-8")


def generate_assignment_excel_bytes(assignment_detail: Dict[str, Any]) -> bytes:
    """
    Sinh báo cáo Excel (.xlsx) 4 sheet cho Đợt nộp bài trực tuyến:
    - Sheet 1: Bang_Diem_Dot_Nop (MSSV, Họ tên, Phiên bản, % AI, Trạng thái duyệt, Điểm GV, Lời phê)
    - Sheet 2: Chua_Nop_Bai (Danh sách sinh viên trong lớp chưa nộp bài)
    - Sheet 3: Canh_Bao_Trung_Lap (Các cặp tương đồng chéo >= 75%)
    - Sheet 4: Tong_Quan_Dot_Nop (Thống kê tổng hợp & lưu ý tham khảo học thuật)
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Bang_Diem_Dot_Nop"

    title_font = Font(name="Arial", size=13, bold=True, color="0F172A")
    meta_font = Font(name="Arial", size=10, italic=True, color="475569")
    warn_font = Font(name="Arial", size=9.5, italic=True, color="92400E")
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Arial", size=10, color="1E293B")
    bold_font = Font(name="Arial", size=10, bold=True, color="0F172A")

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    fill_high = PatternFill(start_color="FEE2E2", end_color="FEE2E2", fill_type="solid")
    fill_mod = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    fill_safe = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    fill_bypass = PatternFill(start_color="FECACA", end_color="FECACA", fill_type="solid")
    fill_note = PatternFill(start_color="FFFBEB", end_color="FFFBEB", fill_type="solid")

    thin = Side(style="thin", color="CBD5E1")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)

    course_code = assignment_detail.get("course_code") or ""
    course_name = assignment_detail.get("course_name") or ""
    assign_title = assignment_detail.get("title") or "Đợt nộp bài"
    submitted_cnt = int(assignment_detail.get("submitted_count") or 0)
    enrolled_cnt = int(assignment_detail.get("enrolled_count") or 0)

    ws.merge_cells("A1:Q1")
    ws["A1"] = _escape_spreadsheet_cell(f"BẢNG TỔNG HỢP BÀI NỘP & RÀ SOÁT AI — {course_code} | {assign_title}")
    ws["A1"].font = title_font
    ws.row_dimensions[1].height = 26

    ws.merge_cells("A2:Q2")
    ws["A2"] = _escape_spreadsheet_cell(
        f"Lớp học phần: {course_name} (Mã mời: {assignment_detail.get('join_code', '')})  |  "
        f"Giảng viên: {assignment_detail.get('teacher_name', '')}  |  "
        f"Tiến độ: {submitted_cnt}/{enrolled_cnt} sinh viên đã nộp  |  "
        f"Nguy cơ cao: {assignment_detail.get('high_risk_count', 0)} · "
        f"Cần xem xét: {assignment_detail.get('moderate_risk_count', 0)} · "
        f"An toàn: {assignment_detail.get('safe_count', 0)}"
    )
    ws["A2"].font = meta_font
    ws.row_dimensions[2].height = 20

    ws.merge_cells("A3:Q3")
    ws["A3"] = ACADEMIC_DISCLAIMER_VI
    ws["A3"].font = warn_font
    ws["A3"].fill = fill_note
    ws.row_dimensions[3].height = 20

    headers = [
        "STT", "MSSV", "Họ tên sinh viên", "Lớp", "Phiên bản",
        "Tệp bài nộp gốc", "Thời gian nộp", "Tiến độ", "Ngôn ngữ", "Số từ",
        "Xác suất AI (%)", "Mức rủi ro", "Anti-Bypass", "Trạng thái duyệt",
        "Điểm GV", "Lời phê Giảng viên", "Mã chứng thực",
    ]
    header_row = 5
    ws.row_dimensions[header_row].height = 24
    for col_idx, text in enumerate(headers, start=1):
        cell = ws.cell(row=header_row, column=col_idx, value=text)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border_all

    for idx, s in enumerate(assignment_detail.get("submissions") or [], start=1):
        row_idx = header_row + idx
        risk = s.get("risk_level", "safe")
        row_fill = fill_high if risk == "high" else fill_mod if risk == "moderate" else fill_safe
        lang_txt = "Tiếng Việt" if s.get("language") == "vi" else "Tiếng Anh"
        risk_txt = RISK_LABELS_VI.get(risk, "An toàn")
        bypass_txt = "CÓ (Lách luật)" if s.get("has_bypass_warning") else "Không"
        status_txt = SUBMISSION_STATUS_EXPORT_VI.get(str(s.get("submission_status") or "submitted"), "Chờ duyệt")
        timing_txt = "Nộp muộn" if s.get("is_late") else "Đúng hạn"
        scan_id = int(s.get("scan_id") or 0)
        audit_code = (
            auth.compute_audit_code(
                scan_id=scan_id,
                ai_probability=float(s.get("ai_probability") or 0.0),
                word_count=int(s.get("word_count") or 0),
            )
            if scan_id > 0
            else ""
        )
        vals = [
            idx,
            _escape_spreadsheet_cell(s.get("student_code") or ""),
            _escape_spreadsheet_cell(s.get("student_name") or ""),
            _escape_spreadsheet_cell(s.get("student_class") or ""),
            f"v{int(s.get('version_number') or 1)}",
            _escape_spreadsheet_cell(s.get("original_filename") or ""),
            s.get("submitted_at") or "",
            timing_txt,
            lang_txt,
            int(s.get("word_count") or 0),
            round(float(s.get("ai_probability") or 0.0) * 100.0, 2),
            risk_txt,
            bypass_txt,
            status_txt,
            _escape_spreadsheet_cell(s.get("teacher_grade") or ""),
            _escape_spreadsheet_cell(s.get("teacher_feedback") or ""),
            audit_code,
        ]
        ws.row_dimensions[row_idx].height = 21
        for col_idx, val in enumerate(vals, start=1):
            c = ws.cell(row=row_idx, column=col_idx, value=_escape_spreadsheet_cell(val))
            c.font = bold_font if col_idx in (2, 11, 12, 15) else body_font
            c.fill = fill_bypass if (col_idx == 13 and s.get("has_bypass_warning")) else row_fill
            c.border = border_all
            c.alignment = Alignment(
                horizontal="center" if col_idx in (1, 2, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 17) else "left",
                vertical="center",
            )
            if col_idx == 11:
                c.number_format = '0.00"%"'

    col_widths = [6, 15, 26, 14, 11, 28, 19, 12, 13, 9, 15, 14, 15, 16, 11, 34, 22]
    for col_idx, w in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = w
    ws.freeze_panes = "A6"

    # Sheet 2: Sinh viên chưa nộp bài
    ws2 = wb.create_sheet(title="Chua_Nop_Bai")
    not_sub = assignment_detail.get("not_submitted_students") or []
    ws2.merge_cells("A1:E1")
    ws2["A1"] = f"DANH SÁCH SINH VIÊN CHƯA NỘP BÀI ({len(not_sub)} sinh viên)"
    ws2["A1"].font = title_font
    ws2.row_dimensions[1].height = 24
    ns_headers = ["STT", "MSSV", "Họ tên sinh viên", "Email", "Lớp"]
    ws2.row_dimensions[3].height = 22
    for col_idx, h in enumerate(ns_headers, start=1):
        c = ws2.cell(row=3, column=col_idx, value=h)
        c.font = header_font
        c.fill = header_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border_all
    if not not_sub:
        ws2.merge_cells("A4:E4")
        ws2["A4"] = "100% sinh viên trong lớp đã nộp bài cho đợt này."
        ws2["A4"].font = body_font
        ws2["A4"].fill = fill_safe
        ws2["A4"].alignment = Alignment(horizontal="center", vertical="center")
    else:
        for idx, st in enumerate(not_sub, start=1):
            r_idx = 3 + idx
            row_vals = [
                idx,
                _escape_spreadsheet_cell(st.get("student_code") or ""),
                _escape_spreadsheet_cell(st.get("student_name") or ""),
                _escape_spreadsheet_cell(st.get("student_email") or ""),
                _escape_spreadsheet_cell(st.get("student_class") or ""),
            ]
            for col_idx, val in enumerate(row_vals, start=1):
                c = ws2.cell(row=r_idx, column=col_idx, value=_escape_spreadsheet_cell(val))
                c.font = body_font
                c.border = border_all
                c.alignment = Alignment(horizontal="center" if col_idx in (1, 2, 5) else "left", vertical="center")
    for col_idx, w in enumerate([6, 16, 28, 30, 16], start=1):
        ws2.column_dimensions[get_column_letter(col_idx)].width = w

    # Sheet 3: Trùng lặp chéo nội bộ
    sim_pairs = assignment_detail.get("similarity_pairs") or []
    ws3 = wb.create_sheet(title="Canh_Bao_Trung_Lap")
    ws3.merge_cells("A1:G1")
    ws3["A1"] = "CẢNH BÁO TRÙNG LẶP CHÉO TRONG ĐỢT BÀI TẬP (TF-IDF COSINE >= 75%)"
    ws3["A1"].font = title_font
    ws3.row_dimensions[1].height = 24
    sim_headers = ["STT", "Sinh viên A", "Sinh viên B", "Độ tương đồng (%)", "Mức cảnh báo", "Từ chung", "Nhận định"]
    ws3.row_dimensions[3].height = 22
    for col_idx, h in enumerate(sim_headers, start=1):
        c = ws3.cell(row=3, column=col_idx, value=h)
        c.font = header_font
        c.fill = header_fill
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = border_all
    if not sim_pairs:
        ws3.merge_cells("A4:G4")
        ws3["A4"] = "Không phát hiện cặp bài nộp nào có độ tương đồng >= 75%."
        ws3["A4"].font = body_font
        ws3["A4"].fill = fill_safe
        ws3["A4"].alignment = Alignment(horizontal="center", vertical="center")
    else:
        for p_idx, pair in enumerate(sim_pairs, start=1):
            r_idx = 3 + p_idx
            is_crit = pair.get("level") == "critical"
            p_fill = fill_high if is_crit else fill_mod
            p_vals = [
                p_idx,
                _escape_spreadsheet_cell(pair.get("student_a") or ""),
                _escape_spreadsheet_cell(pair.get("student_b") or ""),
                round(float(pair.get("similarity_pct") or 0.0), 1),
                "Rất cao (>= 90%)" if is_crit else "Cao (>= 75%)",
                int(pair.get("shared_word_count") or 0),
                pair.get("reason") or "",
            ]
            for col_idx, val in enumerate(p_vals, start=1):
                c = ws3.cell(row=r_idx, column=col_idx, value=_escape_spreadsheet_cell(val))
                c.font = bold_font if col_idx in (4, 5) else body_font
                c.fill = p_fill
                c.border = border_all
                c.alignment = Alignment(horizontal="center" if col_idx in (1, 4, 5, 6) else "left", vertical="center")
                if col_idx == 4:
                    c.number_format = '0.0"%"'
    for col_idx, w in enumerate([6, 30, 30, 18, 18, 12, 42], start=1):
        ws3.column_dimensions[get_column_letter(col_idx)].width = w

    # Sheet 4: Tổng quan đợt nộp
    ws4 = wb.create_sheet(title="Tong_Quan_Dot_Nop")
    summary_rows = [
        ("TỔNG QUAN ĐỢT NỘP BÀI TRỰC TUYẾN — VERITEXT AI v4", ""),
        ("Mã lớp / Tên lớp học phần", f"{course_code} — {course_name}"),
        ("Mã mời tham gia lớp", assignment_detail.get("join_code") or ""),
        ("Tên đợt bài tập", assign_title),
        ("Hạn nộp bài", assignment_detail.get("due_at") or "Không giới hạn"),
        ("Giảng viên phụ trách", assignment_detail.get("teacher_name") or ""),
        ("Thể loại / Ngưỡng kiểm tra AI", f"{int(round(float(assignment_detail.get('threshold', 0.5)) * 100))}% — {tfx.get_preset_label(assignment_detail.get('strictness_preset'))}"),
        ("Sĩ số đã ghi danh", enrolled_cnt),
        ("Số sinh viên đã nộp bài", submitted_cnt),
        ("Số sinh viên chưa nộp bài", int(assignment_detail.get("not_submitted_count") or 0)),
        ("Số bài đã được Giảng viên phê duyệt", int(assignment_detail.get("reviewed_count") or 0)),
        ("Nguy cơ cao (Đỏ)", int(assignment_detail.get("high_risk_count") or 0)),
        ("Cần xem xét (Vàng)", int(assignment_detail.get("moderate_risk_count") or 0)),
        ("An toàn (Xanh)", int(assignment_detail.get("safe_count") or 0)),
        ("Cảnh báo Anti-Bypass", int(assignment_detail.get("bypass_count") or 0)),
        ("Số cặp trùng lặp chéo (>= 75%)", len(sim_pairs)),
        ("Xác suất AI trung bình (%)", round(float(assignment_detail.get("avg_ai_probability") or 0.0) * 100.0, 2)),
        ("Lưu ý học thuật", ACADEMIC_DISCLAIMER_VI),
    ]
    for r_idx, (k, v) in enumerate(summary_rows, start=1):
        c1 = ws4.cell(row=r_idx, column=1, value=_escape_spreadsheet_cell(k))
        c2 = ws4.cell(row=r_idx, column=2, value=_escape_spreadsheet_cell(v))
        if r_idx == 1:
            ws4.merge_cells("A1:B1")
            c1.font = title_font
        else:
            c1.font = bold_font
            c2.font = body_font
            c1.border = border_all
            c2.border = border_all
    ws4.column_dimensions["A"].width = 40
    ws4.column_dimensions["B"].width = 56

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()
