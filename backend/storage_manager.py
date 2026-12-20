"""
Module Quản lý Kho Lưu trữ Tệp Bài Nộp (Hybrid Storage kiểu Google Drive)
VeriText AI v4 — Tách biệt tệp vật lý (.DOCX, .PDF, .TXT, ảnh) khỏi SQL Server Metadata DB.
An toàn bảo mật:
- Chống Path Traversal (luôn ép đường dẫn nằm gọn trong SUBMISSIONS_ROOT).
- Kiểm soát định dạng hợp lệ và giới hạn dung lượng (<= 15 MB/tệp).
- Tính mã băm SHA-256 cho từng tệp bài nộp để đảm bảo toàn vẹn.
- Hỗ trợ gom nén toàn bộ tệp gốc của một đợt bài tập ra tệp .ZIP chuẩn UTF-8 cho Giảng viên.
"""

import hashlib
import io
import mimetypes
import os
import re
import shutil
import unicodedata
import uuid
import zipfile
from pathlib import Path
from typing import Dict, Any, Iterable, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent
SUBMISSIONS_ROOT = (BASE_DIR / "storage" / "submissions").resolve()
SUBMISSIONS_ROOT.mkdir(parents=True, exist_ok=True)

ALLOWED_SUBMISSION_EXTS = {
    ".pdf",
    ".docx",
    ".doc",
    ".txt",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
}
MAX_SUBMISSION_FILE_BYTES = 15 * 1024 * 1024  # 15 MB


def _sanitize_filename_stem(raw_name: str, fallback: str = "bai_nop") -> str:
    """Chuẩn hóa tên tệp sạch dấu cách/ký tự đặc biệt để hiển thị hoặc nén ZIP an toàn."""
    base = os.path.basename(str(raw_name or "").replace("\\", "/")).strip()
    stem = os.path.splitext(base)[0]
    norm = unicodedata.normalize("NFKD", stem)
    ascii_stem = "".join(ch for ch in norm if not unicodedata.combining(ch))
    ascii_stem = ascii_stem.replace("đ", "d").replace("Đ", "D")
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", ascii_stem).strip("._-")
    return (clean[:70] or fallback)


def _resolve_safe_path(rel_path: str) -> Path:
    """Giải mã đường dẫn tương đối và đảm bảo tuyệt đối không thoát khỏi SUBMISSIONS_ROOT."""
    clean_rel = str(rel_path or "").replace("\\", "/").lstrip("/")
    if not clean_rel or ".." in clean_rel.split("/"):
        raise ValueError("Đường dẫn lưu trữ không hợp lệ.")
    full_path = (SUBMISSIONS_ROOT / clean_rel).resolve()
    try:
        full_path.relative_to(SUBMISSIONS_ROOT)
    except ValueError as exc:
        raise ValueError("Phát hiện đường dẫn vượt ngoài kho lưu trữ bài nộp.") from exc
    return full_path


def save_submission_file(
    course_id: int,
    assignment_id: int,
    student_id: int,
    original_filename: str,
    raw_bytes: bytes,
) -> Dict[str, Any]:
    """
    Lưu nguyên bản tệp bài nộp của sinh viên vào kho lưu trữ phân cấp theo lớp & đợt bài.
    Trả về metadata chuẩn để lưu vào bảng `assignment_submissions` trên SQL Server.
    """
    if not raw_bytes:
        raise ValueError("Tệp bài nộp rỗng (0 bytes).")
    if len(raw_bytes) > MAX_SUBMISSION_FILE_BYTES:
        raise ValueError("Dung lượng tệp vượt quá giới hạn tối đa 15 MB.")

    safe_orig = os.path.basename(str(original_filename or "bai_nop.txt").replace("\\", "/")).strip()
    if not safe_orig:
        safe_orig = "bai_nop.txt"
    ext = os.path.splitext(safe_orig)[1].lower()
    if ext not in ALLOWED_SUBMISSION_EXTS:
        raise ValueError(
            f"Định dạng '{ext or 'không xác định'}' không được hỗ trợ. "
            "Vui lòng nộp tệp .DOCX, .DOC, .PDF, .TXT hoặc ảnh .PNG/.JPG/.WEBP/.BMP/.TIFF."
        )

    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    mime_type, _ = mimetypes.guess_type(safe_orig)
    if not mime_type:
        mime_type = "application/octet-stream"

    rel_dir = Path(f"course_{int(course_id)}") / f"assign_{int(assignment_id)}"
    target_dir = _resolve_safe_path(rel_dir.as_posix())
    target_dir.mkdir(parents=True, exist_ok=True)

    unique_name = f"sv{int(student_id)}_{uuid.uuid4().hex[:12]}{ext}"
    rel_path = (rel_dir / unique_name).as_posix()
    abs_path = _resolve_safe_path(rel_path)
    abs_path.write_bytes(raw_bytes)

    return {
        "original_filename": safe_orig[:255],
        "stored_rel_path": rel_path,
        "file_size_bytes": len(raw_bytes),
        "file_sha256": sha256_hex,
        "mime_type": mime_type[:120],
    }


def read_submission_file(stored_rel_path: str) -> Tuple[bytes, Path]:
    """Đọc nội dung nhị phân của tệp bài nộp gốc từ kho lưu trữ."""
    abs_path = _resolve_safe_path(stored_rel_path)
    if not abs_path.is_file():
        raise FileNotFoundError("Không tìm thấy tệp bài nộp gốc trên kho lưu trữ máy chủ.")
    return abs_path.read_bytes(), abs_path


def delete_submission_file(stored_rel_path: Optional[str]) -> bool:
    """Xóa an toàn một tệp bài nộp đơn lẻ (bỏ qua êm ái nếu tệp không còn)."""
    if not stored_rel_path:
        return False
    try:
        abs_path = _resolve_safe_path(stored_rel_path)
        if abs_path.is_file():
            abs_path.unlink(missing_ok=True)
            return True
    except Exception:
        return False
    return False


def delete_assignment_folder(course_id: int, assignment_id: int) -> None:
    """Dọn sạch toàn bộ thư mục lưu trữ bài nộp khi Giảng viên xóa đợt bài tập."""
    try:
        target = _resolve_safe_path(f"course_{int(course_id)}/assign_{int(assignment_id)}")
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
    except Exception:
        pass


def delete_course_folder(course_id: int) -> None:
    """Dọn sạch toàn bộ thư mục bài nộp khi Giảng viên xóa lớp học."""
    try:
        target = _resolve_safe_path(f"course_{int(course_id)}")
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
    except Exception:
        pass


def build_assignment_submissions_zip(submissions: Iterable[Dict[str, Any]]) -> bytes:
    """
    Nén toàn bộ tệp gốc mới nhất của một đợt bài tập thành 1 tệp .ZIP chuẩn
    (đặt tên từng tệp theo MSSV_HoTen_vN_TenFileGoc để giảng viên lưu trữ thuận tiện).
    """
    buf = io.BytesIO()
    used_names = set()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in submissions:
            rel_path = item.get("stored_rel_path")
            if not rel_path:
                continue
            try:
                raw_bytes, _ = read_submission_file(rel_path)
            except Exception:
                continue

            orig_name = item.get("original_filename") or "bai_nop.txt"
            ext = os.path.splitext(orig_name)[1].lower() or ".txt"
            code = _sanitize_filename_stem(item.get("student_code") or f"SV{item.get('student_id', 0)}", "SV")
            name = _sanitize_filename_stem(item.get("student_name") or "SinhVien", "SinhVien")
            ver = int(item.get("version_number") or 1)
            stem = _sanitize_filename_stem(orig_name, "bai_nop")
            arc_base = f"{code}_{name}_v{ver}_{stem}"[:110]
            arc_name = f"{arc_base}{ext}"
            counter = 2
            while arc_name.lower() in used_names:
                arc_name = f"{arc_base}_{counter}{ext}"
                counter += 1
            used_names.add(arc_name.lower())
            zf.writestr(arc_name, raw_bytes)

    buf.seek(0)
    return buf.getvalue()
