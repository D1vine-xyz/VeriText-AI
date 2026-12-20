"""
Module OCR Ngoại Tuyến Song Ngữ (Tiếng Việt & Tiếng Anh) cho Ảnh Chụp & PDF Scan
Đồ án Chuyên ngành Kỹ thuật Phần mềm (Chủ đề 6): VeriText AI

Sử dụng PyMuPDF (render trang PDF thành ảnh chất lượng cao) kết hợp EasyOCR (CRAFT + CRNN Latin/Việt)
chạy hoàn toàn cục bộ trên CPU/GPU mà không cần API trả phí bên ngoài.
"""

import io
import os
import re
import sys
import threading
import unicodedata
from contextlib import nullcontext
from typing import Any, Dict, List

import numpy as np
from PIL import Image, ImageOps

MAX_OCR_PDF_PAGES = int(os.environ.get("MAX_OCR_PDF_PAGES", "15"))
MAX_IMAGE_SIDE_PX = 1800
MIN_IMAGE_SIDE_PX = 800
MAX_IMAGE_PIXELS = 25_000_000  # Chống Decompression Bomb (~25MP)

_reader_lock = threading.Lock()
_ocr_run_lock = threading.Lock()
_easyocr_reader = None
_easyocr_reader_cpu = None
_ocr_using_gpu = False


MIN_AUTO_OCR_GPU_BYTES = 6 * (1024 ** 3)  # Chỉ tự bật OCR GPU khi VRAM >= 6 GB để tránh tranh chấp Hybrid v4 trên RTX 3050 4 GB


def _should_use_gpu() -> bool:
    """Quyết định bật GPU cho EasyOCR (tôn trọng OCR_USE_GPU và kiểm tra ngưỡng VRAM an toàn với Hybrid v4)."""
    env_flag = os.environ.get("OCR_USE_GPU", "auto").strip().lower()
    if env_flag in ("0", "false", "no", "off", "cpu"):
        return False
    import torch

    if not torch.cuda.is_available():
        return False
    if env_flag in ("1", "true", "yes", "on", "gpu", "cuda"):
        return True
    try:
        total_vram = int(torch.cuda.get_device_properties(0).total_memory)
    except Exception:
        total_vram = 0
    # Chế độ auto: trên GPU <= 4 GB (như RTX 3050 Laptop), ưu tiên chạy EasyOCR trên CPU
    # để giữ toàn bộ VRAM cho 8 mô hình Hybrid v4 FP16 (đỉnh 1.80 GB <= 2.50 GB), tránh CUDA OOM.
    return total_vram >= MIN_AUTO_OCR_GPU_BYTES


def _get_shared_cuda_lock():
    """Dùng chung _DEVICE_LOCK của HybridRuntime nếu OCR chạy trên CUDA để tránh xung đột VRAM đa luồng."""
    if not _ocr_using_gpu:
        return nullcontext()
    hr = sys.modules.get("hybrid_runtime")
    lock = getattr(hr, "_DEVICE_LOCK", None) if hr is not None else None
    return lock if lock is not None else nullcontext()


def _get_easyocr_reader(force_cpu: bool = False):
    """Khởi tạo Lazy Singleton EasyOCR(['vi', 'en']) an toàn đa luồng."""
    global _easyocr_reader, _easyocr_reader_cpu, _ocr_using_gpu

    if force_cpu:
        if _easyocr_reader_cpu is not None:
            return _easyocr_reader_cpu
        with _reader_lock:
            if _easyocr_reader_cpu is None:
                import easyocr

                _easyocr_reader_cpu = easyocr.Reader(["vi", "en"], gpu=False, verbose=False)
        return _easyocr_reader_cpu

    if _easyocr_reader is not None:
        return _easyocr_reader

    with _reader_lock:
        if _easyocr_reader is None:
            import easyocr

            use_gpu = _should_use_gpu()
            hr = sys.modules.get("hybrid_runtime") if use_gpu else None
            gpu_lock = getattr(hr, "_DEVICE_LOCK", None) if hr is not None else None
            with (gpu_lock if gpu_lock is not None else nullcontext()):
                _ocr_using_gpu = use_gpu
                _easyocr_reader = easyocr.Reader(["vi", "en"], gpu=use_gpu, verbose=False)
    return _easyocr_reader


def _run_readtext_safe(img_arr: np.ndarray) -> List[str]:
    """Chạy EasyOCR an toàn đa luồng trong torch.inference_mode(), giải phóng VRAM và tự fallback CPU khi OOM."""
    import torch

    reader = _get_easyocr_reader(force_cpu=False)
    with _ocr_run_lock, _get_shared_cuda_lock():
        try:
            with torch.inference_mode():
                return reader.readtext(img_arr, detail=0, paragraph=True, canvas_size=1280)
        except torch.cuda.OutOfMemoryError:
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            cpu_reader = _get_easyocr_reader(force_cpu=True)
            with torch.inference_mode():
                return cpu_reader.readtext(img_arr, detail=0, paragraph=True, canvas_size=1280)
        finally:
            if _ocr_using_gpu and torch.cuda.is_available():
                torch.cuda.empty_cache()


def _prepare_pil_for_ocr(img: Image.Image) -> np.ndarray:
    """
    Chuẩn hóa ảnh đầu vào trước khi OCR:
    - Kiểm tra giới hạn số pixel chống Decompression Bomb.
    - Tự xoay đúng chiều theo EXIF (ảnh chụp điện thoại).
    - Ghép nền trắng nếu ảnh PNG có kênh Alpha trong suốt.
    - Phóng nhẹ ảnh chữ nhỏ hoặc thu gọn ảnh quá lớn để cân bằng độ nét & VRAM.
    """
    w0, h0 = img.size
    if w0 <= 0 or h0 <= 0:
        raise ValueError("Kích thước hình ảnh không hợp lệ.")
    if w0 * h0 > MAX_IMAGE_PIXELS:
        raise ValueError(
            f"Hình ảnh có độ phân giải quá lớn ({w0}x{h0}px, vượt ngưỡng an toàn 25MP). "
            "Vui lòng thu gọn ảnh trước khi tải lên."
        )

    img = ImageOps.exif_transpose(img)

    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        white_bg = Image.new("RGB", rgba.size, (255, 255, 255))
        white_bg.paste(rgba, mask=rgba.split()[3])
        img = white_bg
    elif img.mode != "RGB":
        img = img.convert("RGB")

    w, h = img.size
    max_side = max(w, h)
    if max_side > MAX_IMAGE_SIDE_PX:
        scale = MAX_IMAGE_SIDE_PX / float(max_side)
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    elif max_side < MIN_IMAGE_SIDE_PX and max_side > 0:
        scale = min(2.0, MIN_IMAGE_SIDE_PX / float(max_side))
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)

    return np.asarray(img)


def _clean_ocr_text(chunks: List[str]) -> str:
    """Chuẩn hóa Unicode NFC và làm sạch khoảng trắng dư từ đầu ra OCR."""
    joined = "\n".join(str(c).strip() for c in chunks if str(c).strip())
    normalized = unicodedata.normalize("NFC", joined)
    normalized = re.sub(r"[ \t]{2,}", " ", normalized)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def ocr_image_bytes(image_bytes: bytes) -> Dict[str, Any]:
    """Trích xuất văn bản tiếng Việt / tiếng Anh từ dữ liệu nhị phân của tệp ảnh."""
    if not image_bytes:
        raise ValueError("Tệp hình ảnh rỗng (0 bytes).")

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img_arr = _prepare_pil_for_ocr(img)
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"Không thể đọc tệp hình ảnh hợp lệ: {e}") from e

    raw_lines = _run_readtext_safe(img_arr)
    text = _clean_ocr_text(raw_lines)
    if not text:
        raise ValueError("Không nhận diện được nội dung chữ rõ ràng trong hình ảnh.")

    return {
        "text": text,
        "ocr_used": True,
        "ocr_pages": 1,
        "ocr_total_pages": 1,
        "ocr_note": "Đã nhận diện văn bản từ hình ảnh bằng OCR ngoại tuyến (EasyOCR Song ngữ Anh-Việt).",
    }


def pdf_has_images(pdf_bytes: bytes) -> bool:
    """Kiểm tra nhanh tệp PDF có chứa hình ảnh nhúng hay không (phân biệt PDF scan)."""
    import pymupdf

    try:
        with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
            if doc.needs_pass and not doc.authenticate(""):
                return False
            for idx in range(min(len(doc), 3)):
                if doc[idx].get_images(full=False):
                    return True
    except Exception:
        return False
    return False


def ocr_pdf_bytes(pdf_bytes: bytes, max_pages: int = MAX_OCR_PDF_PAGES) -> Dict[str, Any]:
    """
    Render từng trang PDF ảnh scan thành ảnh tối ưu qua PyMuPDF rồi trích xuất chữ bằng EasyOCR.
    Giới hạn tỷ lệ phóng động theo MAX_IMAGE_SIDE_PX để chống tràn RAM với trang PDF khổ lớn.
    """
    import pymupdf

    page_texts: List[str] = []

    with pymupdf.open(stream=pdf_bytes, filetype="pdf") as doc:
        if doc.needs_pass and not doc.authenticate(""):
            raise ValueError("Tệp PDF được bảo vệ bằng mật khẩu nên không thể OCR.")

        total_pages = len(doc)
        if total_pages == 0:
            raise ValueError("Tệp PDF không có trang nào.")

        pages_to_scan = min(total_pages, max_pages)

        for page_idx in range(pages_to_scan):
            page = doc[page_idx]
            max_dim = max(float(page.rect.width), float(page.rect.height), 1.0)
            scale = min(2.0, MAX_IMAGE_SIDE_PX / max_dim)
            matrix = pymupdf.Matrix(scale, scale)
            pix = page.get_pixmap(matrix=matrix, alpha=False)
            pil_img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            img_arr = _prepare_pil_for_ocr(pil_img)
            lines = _run_readtext_safe(img_arr)
            cleaned = _clean_ocr_text(lines)
            if cleaned:
                page_texts.append(cleaned)

    full_text = "\n\n".join(page_texts).strip()
    if not full_text:
        raise ValueError(
            "Không nhận diện được chữ từ tệp PDF ảnh scan. Vui lòng kiểm tra độ nét của bản scan."
        )

    note = f"Đã trích xuất bằng OCR ngoại tuyến từ {pages_to_scan}/{total_pages} trang PDF ảnh scan."
    if total_pages > pages_to_scan:
        note += f" (Giới hạn tối đa {pages_to_scan} trang đầu để tối ưu tốc độ)."

    return {
        "text": full_text,
        "ocr_used": True,
        "ocr_pages": pages_to_scan,
        "ocr_total_pages": total_pages,
        "ocr_note": note,
    }
