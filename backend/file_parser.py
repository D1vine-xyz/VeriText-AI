"""
Module Tiền xử lý & Trích xuất Văn bản từ File Upload (.txt, .docx, .doc, .pdf, và Ảnh/PDF Scan qua OCR)
Đồ án Chuyên ngành Kỹ thuật Phần mềm (Chủ đề 6): VeriText AI
"""

import io
import os
import re
import unicodedata
import zipfile
from typing import Any, Dict, List, Tuple

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
MAX_DOCX_UNCOMPRESSED_BYTES = 80 * 1024 * 1024  # 80 MB chống DOCX XML Bomb
MAX_TEXT_PDF_PAGES = 1000


def _decode_txt_smart(content_bytes: bytes) -> str:
    """Giải mã an toàn tệp .TXT nhiều bảng mã (UTF-8, UTF-8 BOM, UTF-16 LE/BE, CP1258 tiếng Việt, CP1252)."""
    if content_bytes.startswith(b"\xff\xfe") or content_bytes.startswith(b"\xfe\xff"):
        decoded = content_bytes.decode("utf-16", errors="replace")
    else:
        # Phát hiện UTF-16 không có BOM (tỷ lệ byte 0x00 xen kẽ cao ở văn bản ASCII/Latin)
        sample = content_bytes[:512]
        null_ratio = sample.count(0) / max(len(sample), 1)
        if len(sample) >= 8 and null_ratio >= 0.22:
            even_nulls = sample[0::2].count(0)
            odd_nulls = sample[1::2].count(0)
            enc = "utf-16-be" if even_nulls > odd_nulls else "utf-16-le"
            decoded = content_bytes.decode(enc, errors="replace")
        else:
            decoded = None
            for enc in ("utf-8-sig", "utf-8", "cp1258", "cp1252"):
                try:
                    decoded = content_bytes.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if decoded is None:
                decoded = content_bytes.decode("latin-1", errors="replace")

    cleaned = decoded.replace("\x00", "")
    return unicodedata.normalize("NFC", cleaned).strip()


def _collect_docx_tables_text(tables: List[Any], seen_cells: set) -> List[str]:
    """Đệ quy trích xuất văn bản trong bảng Word (kể cả bảng lồng nhau)."""
    collected: List[str] = []
    for table in tables:
        for row in table.rows:
            row_parts: List[str] = []
            for cell in row.cells:
                cell_id = id(cell._tc)
                if cell_id in seen_cells:
                    continue
                seen_cells.add(cell_id)
                c_paras = [p.text.strip() for p in cell.paragraphs if p.text and p.text.strip()]
                if c_paras:
                    row_parts.append(" ".join(c_paras))
                if getattr(cell, "tables", None):
                    nested = _collect_docx_tables_text(cell.tables, seen_cells)
                    if nested:
                        row_parts.extend(nested)
            if row_parts:
                collected.append(" ".join(row_parts))
    return collected


def extract_text_with_meta(filename: str, content_bytes: bytes) -> Dict[str, Any]:
    """
    Trích xuất văn bản sạch kèm siêu dữ liệu OCR từ nội dung nhị phân của tệp tin.
    Hỗ trợ: .txt, .docx, .doc, .pdf (cả bản chữ gốc lẫn PDF ảnh scan qua OCR), .png, .jpg, .jpeg, .webp, .bmp, .tif.
    """
    if not content_bytes:
        raise ValueError("Tệp tải lên đang trống (0 byte), không có nội dung để phân tích.")

    fn_lower = unicodedata.normalize("NFC", (filename or "").strip()).lower()

    if fn_lower.endswith(".txt"):
        text = _decode_txt_smart(content_bytes)
        return {
            "text": text,
            "extension": "txt",
            "ocr_used": False,
            "ocr_pages": 0,
            "ocr_total_pages": 0,
            "ocr_note": "",
        }

    elif fn_lower.endswith(".docx"):
        import docx

        # Kiểm tra kích thước bung nén của archive .docx chống XML Bomb
        try:
            with zipfile.ZipFile(io.BytesIO(content_bytes)) as zf:
                uncompressed_total = sum(info.file_size for info in zf.infolist())
                if uncompressed_total > MAX_DOCX_UNCOMPRESSED_BYTES:
                    raise ValueError("Tệp .docx có dung lượng giải nén bất thường (vượt giới hạn an toàn 80 MB).")
        except zipfile.BadZipFile:
            raise ValueError("Tệp .docx không hợp lệ hoặc bị hỏng.")

        try:
            doc = docx.Document(io.BytesIO(content_bytes))
        except Exception:
            raise ValueError("Tệp .docx không hợp lệ hoặc bị hỏng cấu trúc XML.")

        full_text: List[str] = []
        for para in doc.paragraphs:
            t_para = para.text.strip()
            if t_para:
                full_text.append(t_para)

        seen_cells: set = set()
        full_text.extend(_collect_docx_tables_text(doc.tables, seen_cells))

        # Fallback trích xuất Header / Footer nếu phần thân & bảng trống (ví dụ biểu mẫu hành chính)
        if not full_text:
            seen_hf: set = set()
            for section in doc.sections:
                for hf in (section.header, section.footer):
                    if hf is None:
                        continue
                    for p in hf.paragraphs:
                        tp = p.text.strip()
                        if tp and tp not in seen_hf:
                            seen_hf.add(tp)
                            full_text.append(tp)
                    full_text.extend(_collect_docx_tables_text(hf.tables, seen_cells))

        cleaned_docx = unicodedata.normalize("NFC", "\n\n".join(full_text).replace("\x00", "")).strip()
        return {
            "text": cleaned_docx,
            "extension": "docx",
            "ocr_used": False,
            "ocr_pages": 0,
            "ocr_total_pages": 0,
            "ocr_note": "",
        }

    elif fn_lower.endswith(".pdf"):
        import pypdf
        import ocr_engine

        try:
            reader = pypdf.PdfReader(io.BytesIO(content_bytes))
        except Exception:
            raise ValueError("Tệp PDF không hợp lệ hoặc bị hỏng cấu trúc, không thể đọc nội dung.")

        if reader.is_encrypted:
            try:
                if reader.decrypt("") == 0:
                    raise ValueError("Tệp PDF đang được bảo vệ bằng mật khẩu, không thể trích xuất văn bản.")
            except ValueError:
                raise
            except Exception:
                raise ValueError("Tệp PDF được mã hóa bằng mật khẩu, vui lòng gỡ mật khẩu trước khi tải lên.")

        try:
            total_pages = len(reader.pages)
        except Exception:
            raise ValueError("Tệp PDF bị lỗi bảng mục lục trang, không thể trích xuất văn bản.")

        if total_pages <= 0:
            raise ValueError("Tệp PDF không có trang nội dung nào.")

        full_text = []
        for page in reader.pages[:MAX_TEXT_PDF_PAGES]:
            try:
                t = page.extract_text()
            except Exception:
                t = ""
            if t and t.strip():
                full_text.append(t.strip())
        extracted = unicodedata.normalize("NFC", "\n\n".join(full_text).replace("\x00", "")).strip()

        # Tự động kích hoạt OCR nếu PDF không có lớp text hoặc chỉ là chữ/số trang rời trên trang ảnh scan
        needs_ocr = (not extracted) or (
            len(extracted.split()) < 8 and ocr_engine.pdf_has_images(content_bytes)
        )
        if needs_ocr:
            ocr_res = ocr_engine.ocr_pdf_bytes(content_bytes)
            return {
                "text": ocr_res["text"],
                "extension": "pdf",
                "ocr_used": True,
                "ocr_pages": ocr_res["ocr_pages"],
                "ocr_total_pages": ocr_res["ocr_total_pages"],
                "ocr_note": ocr_res["ocr_note"],
            }

        return {
            "text": extracted,
            "extension": "pdf",
            "ocr_used": False,
            "ocr_pages": 0,
            "ocr_total_pages": total_pages,
            "ocr_note": "",
        }

    elif fn_lower.endswith(IMAGE_EXTENSIONS):
        import ocr_engine

        ext = os.path.splitext(fn_lower)[1].lstrip(".") or "image"
        ocr_res = ocr_engine.ocr_image_bytes(content_bytes)
        return {
            "text": ocr_res["text"],
            "extension": ext,
            "ocr_used": True,
            "ocr_pages": ocr_res["ocr_pages"],
            "ocr_total_pages": ocr_res["ocr_total_pages"],
            "ocr_note": ocr_res["ocr_note"],
        }

    elif fn_lower.endswith(".doc"):
        import olefile

        try:
            ole_stream = io.BytesIO(content_bytes)
            with olefile.OleFileIO(ole_stream) as ole:
                if ole.exists("WordDocument"):
                    stream = ole.openstream("WordDocument").read()
                    decoded = stream.decode("utf-16-le", errors="ignore")
                    paragraphs = [p.strip() for p in re.split(r"[\r\n\x00-\x1f\x7f-\x9f]+", decoded) if len(p.strip()) > 10]
                    # Lọc bỏ các đoạn chứa ký tự rác nhị phân (binary junk)
                    cleaned = []
                    for p in paragraphs:
                        valid_chars = sum(
                            1 for c in p if c.isalnum() or c.isspace() or c in ".,;:!?()-_'\"/\\@#%&*+=<>[]{}"
                        )
                        if len(p) > 0 and (valid_chars / len(p)) >= 0.70:
                            cleaned.append(p)
                    if cleaned:
                        return {
                            "text": "\n\n".join(cleaned).strip(),
                            "extension": "doc",
                            "ocr_used": False,
                            "ocr_pages": 0,
                            "ocr_total_pages": 0,
                            "ocr_note": "",
                        }
        except Exception:
            pass

        # Fallback đọc text thô nếu olefile không trích xuất được
        text = content_bytes.decode("latin-1", errors="ignore")
        clean = re.findall(r'[\w\s\.,;:!?\(\)\-\'\"]{10,}', text)
        return {
            "text": "\n\n".join(clean).strip(),
            "extension": "doc",
            "ocr_used": False,
            "ocr_pages": 0,
            "ocr_total_pages": 0,
            "ocr_note": "",
        }

    else:
        raise ValueError(
            f"Định dạng tệp '{filename}' không được hỗ trợ. "
            "Chỉ chấp nhận .txt, .docx, .doc, .pdf (cả bản scan) và ảnh .png, .jpg, .jpeg, .webp, .bmp."
        )


def extract_text_from_file(filename: str, content_bytes: bytes) -> Tuple[str, str]:
    """
    Trích xuất chuỗi văn bản sạch từ nội dung nhị phân của tệp tin.
    Giữ nguyên chữ ký (extracted_text, detected_extension) để tương thích ngược toàn bộ hệ thống.
    """
    meta = extract_text_with_meta(filename, content_bytes)
    return meta["text"], meta["extension"]
