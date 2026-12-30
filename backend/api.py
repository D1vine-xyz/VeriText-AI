"""
Backend RESTful API Server bằng FastAPI & Web Application Dashboard
Đồ án Chuyên ngành Kỹ thuật Phần mềm (Chủ đề 6)
Đề tài: Phát hiện văn bản do LLM sinh sử dụng Mô hình kết hợp (Ensemble PLMs)

Các tính năng hệ thống (VeriText AI v4.0):
1. Nạp Singleton 8 mô hình Song ngữ Hybrid v4 (EN: BERT + RoBERTa + Longformer + GPT-2; VI: PhoBERT v4.4 + PhoBERT Anchor + XLM-R + GPT-2 VI; FP16 luân chuyển trên CUDA GPU, đỉnh 1.80 GB VRAM) trong vòng đời Lifespan.
2. Cung cấp trang Showcase Editorial Minimal tại `/` và Web Dashboard SPA tại `/workspace`, hỗ trợ Anti-Bypass, Bộ lọc học thuật, XAI và Phân loại 4 cấp độ.
3. Chấm bài hàng loạt cả lớp (.ZIP / Multi-file) và xuất Bảng điểm Excel (.XLSX) / CSV chuẩn UTF-8 BOM (Teacher RBAC).
4. Cơ sở dữ liệu Microsoft SQL Server 2022 (`VeriTextAI`) với phân quyền JWT + Bcrypt + Google OAuth 2.0.
5. Xuất báo cáo chứng thực PDF chuẩn khoa học (ReportLab Engine, font ArialVN đầy đủ Bold/Italic + QR Code HMAC-SHA256).
6. Tương thích 100% với Chrome Extension Manifest v3 (đồng bộ JWT & quét toàn trang LMS).
"""

import os
import json
import time
from datetime import datetime
from urllib.parse import quote
from typing import Dict, Any, List, Optional
from contextlib import asynccontextmanager

import torch
from fastapi import FastAPI, HTTPException, status, UploadFile, File, Form, Query, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, FileResponse, Response, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from inference import AITextDetector
from inference_cache import get_combined_cache_stats
import database as db
import classroom_db as cdb
import storage_manager as sm
import auth
import text_forensics as tfx
import batch_processor as bp
from auth import require_role
from file_parser import extract_text_with_meta
from pdf_report import generate_pdf_report

# Biến toàn cục lưu trữ Singleton detector
detector_instance: Optional[AITextDetector] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Quản lý vòng đời ứng dụng FastAPI:
    Nạp sẵn các mô hình ngôn ngữ lớn vào RAM/VRAM khi khởi động server,
    tránh nạp lại cho mỗi request gây chậm trễ.
    """
    global detector_instance
    print("\n" + "=" * 70)
    print("  KHỞI ĐỘNG FASTAPI BACKEND SERVER - VERITEXT AI")
    print("=" * 70)

    # Đảm bảo CSDL Microsoft SQL Server 2022 (VeriTextAI) đã sẵn sàng
    db.init_db()

    # Tự động tìm thư mục chứa models_dir ('output')
    base_dir = os.path.dirname(os.path.abspath(__file__))
    if os.environ.get("MODELS_DIR"):
        models_dir = os.environ.get("MODELS_DIR")
    elif os.path.exists(os.path.join(base_dir, "output")):
        models_dir = os.path.join(base_dir, "output")
    elif os.path.exists(os.path.join(base_dir, "..", "output")):
        models_dir = os.path.join(base_dir, "..", "output")
    else:
        models_dir = os.path.join(base_dir, "output")
    try:
        t0 = time.time()
        detector_instance = AITextDetector(models_dir=models_dir)
        load_time = time.time() - t0
        print(f"[v] Đã nạp thành công bộ suy luận Ensemble trong {load_time:.2f}s.")
    except Exception as e:
        print(f"[!] CẢNH BÁO: Lỗi khởi tạo mô hình: {e}")
        detector_instance = None

    yield

    print("\n[*] Đang tắt FastAPI Backend Server. Giải phóng tài nguyên...")
    detector_instance = None


app = FastAPI(
    title="VeriText AI - Bilingual AI Text Detection API (v4)",
    description=(
        "Hệ thống Phát hiện Văn bản AI Song ngữ Anh-Việt thế hệ v4 (8 mô hình Hybrid: "
        "EN BERT + RoBERTa + Longformer + GPT-2 & VI PhoBERT v4.4 + PhoBERT Anchor + XLM-R + GPT-2 VI; đạt 11/11 cổng Unseen LLM), "
        "tích hợp Anti-Bypass, XAI, Cá nhân hóa theo vai trò, So sánh 2 phiên bản, Chấm lớp (.ZIP + Trùng lặp chéo -> Excel), "
        "Biên bản PDF QR HMAC-SHA256 & SQL Server RBAC."
    ),
    version="4.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# Cấu hình CORS (hỗ trợ tùy biến qua ALLOWED_ORIGINS, mặc định "*" cho Chrome Extension & Localhost)
_allowed_origins_env = os.environ.get("ALLOWED_ORIGINS", "*").strip()
_cors_origins = ["*"] if _allowed_origins_env == "*" else [o.strip() for o in _allowed_origins_env.split(",") if o.strip()]

class SelectiveGZipMiddleware:
    """Nén GZip cho JSON/HTML/JS/CSS (>= 800 bytes), bỏ qua đường dẫn tải nhị phân PDF/XLSX/ZIP đã nén sẵn."""
    _SKIP_PREFIXES = ("/api/v1/report/pdf/",)
    _SKIP_SUFFIXES = ("/export", "/download", "/export-zip")

    def __init__(self, app_asgi):
        self.app = app_asgi
        self._gzip = GZipMiddleware(app_asgi, minimum_size=800, compresslevel=5)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "")
            if path.startswith(self._SKIP_PREFIXES) or path.endswith(self._SKIP_SUFFIXES):
                await self.app(scope, receive, send)
                return
        await self._gzip(scope, receive, send)


app.add_middleware(SelectiveGZipMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Gắn các HTTP Security Headers tiêu chuẩn cho mọi phản hồi."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    return response

# Phục vụ thư mục tĩnh cho Web Dashboard
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
POSSIBLE_WEB_DIRS = [
    os.path.abspath(os.path.join(BASE_DIR, "..", "frontend", "web")),
    os.path.abspath(os.path.join(BASE_DIR, "..", "frontend")),
    os.path.abspath(os.path.join(BASE_DIR, "web")),
    os.path.abspath(os.path.join(BASE_DIR, "..", "web")),
]
WEB_DIR = None
for d in POSSIBLE_WEB_DIRS:
    if os.path.exists(os.path.join(d, "index.html")):
        WEB_DIR = d
        break
if WEB_DIR is None:
    WEB_DIR = POSSIBLE_WEB_DIRS[0]

if os.path.exists(WEB_DIR):
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

SHOWCASE_DIR = os.path.abspath(os.path.join(BASE_DIR, "..", "frontend", "showcase", "dist"))
if os.path.exists(SHOWCASE_DIR):
    app.mount("/showcase-assets", StaticFiles(directory=SHOWCASE_DIR), name="showcase-assets")


# ==============================================================================
# SCHEMAS (PYDANTIC MODELS)
# ==============================================================================

MAX_INPUT_TEXT_CHARS = 150_000


class DetectRequest(BaseModel):
    text: str = Field(
        ...,
        min_length=3,
        max_length=MAX_INPUT_TEXT_CHARS,
        description="Đoạn văn bản cần kiểm tra (tiếng Anh hoặc tiếng Việt).",
        examples=["Artificial intelligence has transformed modern software development and academic research."]
    )
    threshold: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Ngưỡng phân loại nhị phân (mặc định 0.5).",
    )
    detailed: bool = Field(
        default=True,
        description="Có trả về phân rã điểm số chi tiết của từng mô hình thành phần hay không.",
    )
    language: Optional[str] = Field(
        default=None,
        description="Tùy chọn chỉ định ngôn ngữ ('en' hoặc 'vi'). Mặc định None sẽ tự động nhận diện."
    )
    strictness_preset: Optional[str] = Field(
        default=None,
        description="Thể loại văn bản kiểm tra AI: strict (30%), thesis (35%), academic_essay (40%), balanced (50%), journalism (55%), formal_doc (60%), literature (65%), lenient (70%)."
    )
    filter_quotes: bool = Field(default=False, description="Bỏ qua trích dẫn nguyên văn trong ngoặc kép dài")
    filter_references: bool = Field(default=False, description="Bỏ qua phần Tài liệu tham khảo / References cuối bài")


class WebDetectRequest(BaseModel):
    text: str = Field(..., min_length=5, max_length=MAX_INPUT_TEXT_CHARS, description="Văn bản gửi từ Web Dashboard")
    threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    title: Optional[str] = Field(default=None, max_length=255, description="Tiêu đề hoặc tên tài liệu")
    language: Optional[str] = Field(default=None, description="Tùy chọn chỉ định ngôn ngữ ('en' hoặc 'vi')")
    strictness_preset: Optional[str] = Field(default=None, description="Thể loại kiểm tra AI: strict / thesis / academic_essay / balanced / journalism / formal_doc / literature / lenient")
    filter_quotes: bool = Field(default=False, description="Bỏ qua trích dẫn trong ngoặc kép dài")
    filter_references: bool = Field(default=False, description="Bỏ qua phần Tài liệu tham khảo cuối bài")
    class_code: Optional[str] = Field(default=None, max_length=60, description="Mã lớp học phần gắn với lượt quét")


class SentenceAnalysisRequest(BaseModel):
    text: str = Field(
        ...,
        min_length=5,
        max_length=MAX_INPUT_TEXT_CHARS,
        description="Đoạn văn bản cần phân tích và bóc tách từng câu để tô màu.",
    )
    threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    title: Optional[str] = Field(default=None, max_length=255, description="Tiêu đề tùy chọn cho lượt quét")
    language: Optional[str] = Field(default=None, description="Tùy chọn chỉ định ngôn ngữ ('en' hoặc 'vi')")
    strictness_preset: Optional[str] = Field(default=None, description="Thể loại kiểm tra AI: strict / thesis / academic_essay / balanced / journalism / formal_doc / literature / lenient")
    filter_quotes: bool = Field(default=False, description="Bỏ qua trích dẫn trong ngoặc kép dài")
    filter_references: bool = Field(default=False, description="Bỏ qua phần Tài liệu tham khảo cuối bài")
    class_code: Optional[str] = Field(default=None, max_length=60, description="Mã lớp học phần gắn với lượt quét")


class BatchDetectRequest(BaseModel):
    texts: List[str] = Field(
        ...,
        min_length=1,
        max_length=50,
        description="Danh sách các đoạn văn bản cần phân tích (tối đa 50 mẫu).",
    )
    threshold: float = Field(default=0.5, ge=0.0, le=1.0)


class RegisterRequest(BaseModel):
    email: str = Field(..., max_length=255, description="Email đăng ký", examples=["sinhvien@veritext.ai"])
    password: str = Field(..., min_length=6, max_length=72, description="Mật khẩu 6-72 ký tự", examples=["123456"])
    confirm_password: Optional[str] = Field(default=None, max_length=72, description="Xác nhận lại mật khẩu")
    full_name: str = Field(..., min_length=2, max_length=255, description="Họ và tên đầy đủ", examples=["Nguyễn Văn A"])
    role: str = Field(default="student", description="Vai trò: 'student' (Sinh viên) hoặc 'teacher' (Giảng viên)", examples=["student"])


class LoginRequest(BaseModel):
    email: str = Field(..., max_length=255, description="Email đăng nhập", examples=["sinhvien@veritext.ai"])
    password: str = Field(..., max_length=72, description="Mật khẩu", examples=["123456"])


class GoogleAuthRequest(BaseModel):
    credential: str = Field(..., min_length=10, description="Google Identity Services JWT ID Token")
    role: str = Field(default="student", description="Vai trò mặc định nếu đăng ký lần đầu bằng Google")


class UpdateProfileRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120, description="Họ và tên mới")
    role: Optional[str] = Field(default=None, description="Cập nhật vai trò ('student' hoặc 'teacher')")
    avatar_url: Optional[str] = Field(default=None, description="Ảnh đại diện (Data URL ảnh nén hoặc URL hợp lệ)")
    school_name: Optional[str] = Field(default=None, max_length=255, description="Tên trường học / Đơn vị")
    department_name: Optional[str] = Field(default=None, max_length=255, description="Khoa / Bộ môn")
    academic_code: Optional[str] = Field(default=None, max_length=60, description="Mã số Sinh viên / Giảng viên")
    class_name: Optional[str] = Field(default=None, max_length=120, description="Lớp hành chính / Lớp sinh hoạt")
    managed_classes: Optional[List[Dict[str, Any]]] = Field(default=None, description="Danh sách lớp đang quản lý / theo học")
    default_preset: Optional[str] = Field(default=None, description="Thể loại văn bản & ngưỡng kiểm tra AI mặc định")


class ChangePasswordRequest(BaseModel):
    old_password: Optional[str] = Field(default=None, max_length=72, description="Mật khẩu hiện tại (bắt buộc với tài khoản thường)")
    new_password: str = Field(..., min_length=6, max_length=72, description="Mật khẩu mới 6-72 ký tự")


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., max_length=255, description="Email tài khoản cần khôi phục mật khẩu", examples=["giangvien@veritext.ai"])


class ResetPasswordRequest(BaseModel):
    email: str = Field(..., max_length=255, description="Email tài khoản", examples=["giangvien@veritext.ai"])
    otp_code: str = Field(..., min_length=6, max_length=12, description="Mã xác nhận OTP 6 chữ số")
    new_password: str = Field(..., min_length=6, max_length=72, description="Mật khẩu mới (6-72 ký tự)")
    confirm_password: Optional[str] = Field(default=None, max_length=72, description="Xác nhận mật khẩu mới")


class UpdatePreferencesRequest(BaseModel):
    default_preset: Optional[str] = Field(default=None, description="Thể loại kiểm tra AI mặc định (VD: strict, thesis, academic_essay, balanced, journalism, formal_doc, literature, lenient)")
    default_threshold: Optional[float] = Field(default=None, ge=0.05, le=0.95, description="Ngưỡng nhận diện AI mặc định cá nhân (0.05 - 0.95)")
    default_filter_quotes: Optional[bool] = Field(default=None, description="Mặc định bỏ qua trích dẫn trong ngoặc kép")
    default_filter_references: Optional[bool] = Field(default=None, description="Mặc định bỏ qua mục Tài liệu tham khảo")
    default_language: Optional[str] = Field(default=None, description="Ngôn ngữ ưu tiên: auto / vi / en")
    domain_whitelist: Optional[List[str]] = Field(default=None, description="Danh sách thuật ngữ chuyên ngành miễn trừ khỏi văn mẫu AI")
    theme: Optional[str] = Field(default=None, description="Giao diện mặc định: system / dark / light")
    reading_font_size: Optional[str] = Field(default=None, description="Cỡ chữ đọc bài: standard / large")
    default_result_view: Optional[str] = Field(default=None, description="Kiểu xem kết quả mặc định: sentences / summary")
    quick_comment_templates: Optional[List[str]] = Field(default=None, description="Danh sách mẫu lời phê nhanh cá nhân của giảng viên")


class UpdateScanReviewRequest(BaseModel):
    review_status: Optional[str] = Field(default=None, description="Trạng thái duyệt: approved / revise / interview / '' (None = giữ nguyên)")
    teacher_note: Optional[str] = Field(default=None, max_length=2000, description="Lời phê / nhận xét của giảng viên (None = giữ nguyên)")
    class_code: Optional[str] = Field(default=None, max_length=60, description="Gán hoặc cập nhật mã lớp học phần")


class TogglePinRequest(BaseModel):
    is_pinned: bool = Field(..., description="Trạng thái ghim/đánh dấu sao bài quét")


class CompareVersionsRequest(BaseModel):
    old_scan_id: Optional[int] = Field(default=None, description="ID lượt quét Bản cũ trong Lịch sử (nếu so sánh từ lịch sử)")
    new_scan_id: Optional[int] = Field(default=None, description="ID lượt quét Bản mới trong Lịch sử (nếu so sánh từ lịch sử)")
    old_text: Optional[str] = Field(default=None, max_length=MAX_INPUT_TEXT_CHARS, description="Nội dung Bản cũ dán trực tiếp")
    new_text: Optional[str] = Field(default=None, max_length=MAX_INPUT_TEXT_CHARS, description="Nội dung Bản mới dán trực tiếp")
    threshold: float = Field(default=0.5, ge=0.05, le=0.95, description="Ngưỡng đánh giá câu AI")
    language: Optional[str] = Field(default=None, description="Ngôn ngữ ép buộc ('vi'/'en') nếu có")


class CreateCourseRequest(BaseModel):
    course_code: str = Field(..., min_length=2, max_length=60, description="Mã lớp học phần (VD: 23DTHD5)")
    course_name: str = Field(..., min_length=2, max_length=255, description="Tên môn học / lớp học phần")
    semester: str = Field(default="HK1 2026-2027", max_length=60, description="Học kỳ")
    description: str = Field(default="", max_length=2000, description="Mô tả lớp học")


class JoinCourseRequest(BaseModel):
    join_code: str = Field(..., min_length=3, max_length=24, description="Mã mời tham gia lớp (VD: VT-23D5)")


class CreateAssignmentRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=255, description="Tên đợt thu bài / kiểm tra văn bản")
    instructions: str = Field(default="", max_length=4000, description="Yêu cầu chi tiết cho người nộp")
    due_at: Optional[str] = Field(default=None, description="Hạn nộp (YYYY-MM-DD hoặc YYYY-MM-DDTHH:MM)")
    threshold: Optional[float] = Field(default=None, ge=0.05, le=0.95, description="Ngưỡng phát hiện AI (nếu bỏ trống sẽ lấy tự động theo thể loại strictness_preset)")
    strictness_preset: str = Field(default="balanced", description="Thể loại văn bản kiểm tra AI: strict / thesis / academic_essay / balanced / journalism / formal_doc / literature / lenient")
    filter_quotes: bool = Field(default=False, description="Bỏ qua trích dẫn trong ngoặc kép")
    filter_references: bool = Field(default=True, description="Bỏ qua mục Tài liệu tham khảo")
    allow_student_see_ai: bool = Field(default=True, description="Cho phép sinh viên xem điểm % AI sau khi nộp")
    allow_resubmit: bool = Field(default=True, description="Cho phép sinh viên nộp lại phiên bản v2+ trước khi đóng đợt")


class UpdateAssignmentRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=255)
    instructions: Optional[str] = Field(default=None, max_length=4000)
    due_at: Optional[str] = Field(default=None)
    status: Optional[str] = Field(default=None, description="open / closed")
    strictness_preset: Optional[str] = Field(default=None, description="Cập nhật thể loại kiểm tra AI")
    threshold: Optional[float] = Field(default=None, ge=0.05, le=0.95)
    filter_quotes: Optional[bool] = Field(default=None)
    filter_references: Optional[bool] = Field(default=None)
    allow_student_see_ai: Optional[bool] = Field(default=None)
    allow_resubmit: Optional[bool] = Field(default=None)


class ReviewSubmissionRequest(BaseModel):
    submission_status: str = Field(default="approved", description="Trạng thái duyệt: submitted / approved / revise / interview")
    teacher_grade: Optional[str] = Field(default="", max_length=30, description="Điểm tham khảo của Giảng viên (tùy chọn)")
    teacher_feedback: Optional[str] = Field(default="", max_length=2000, description="Lời phê / nhận xét gửi tới sinh viên")


# ==============================================================================
# 0. AUTHENTICATION & USER MANAGEMENT (SQL SERVER + JWT + GOOGLE OAUTH 2.0)
# ==============================================================================

def _build_auth_response(user: Dict[str, Any], message: str) -> Dict[str, Any]:
    token = auth.create_access_token({
        "id": user["id"],
        "email": user["email"],
        "full_name": user["full_name"],
        "role": user["role"],
    })
    return {
        "success": True,
        "message": message,
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


@app.get("/api/v1/presets", tags=["Detection"])
def list_ai_detection_presets():
    """Danh mục chuẩn thể loại văn bản & ngưỡng kiểm tra AI dùng chung cho Web, Mobile và Chrome Extension."""
    return {
        "default_preset": "balanced",
        "presets": tfx.list_detection_presets(),
    }


@app.get("/api/v1/auth/config", tags=["Authentication"])
def get_auth_config():
    """Trả về cấu hình xác thực công khai (bao gồm Google OAuth Client ID và trạng thái SMTP nếu đã cấu hình)."""
    google_cid = auth.get_google_client_id()
    return {
        "google_enabled": bool(google_cid),
        "google_client_id": google_cid,
        "smtp_enabled": bool(auth.get_smtp_config()),
    }


@app.post("/api/v1/auth/register", tags=["Authentication"])
def register_account(req: RegisterRequest):
    """Đăng ký tài khoản người dùng mới (Sinh viên hoặc Giảng viên) vào Microsoft SQL Server."""
    if req.confirm_password is not None and req.password != req.confirm_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mật khẩu xác nhận không khớp!")
    try:
        user = db.create_user(
            email=req.email,
            password=req.password,
            full_name=req.full_name,
            role=req.role,
        )
        return _build_auth_response(user, "Đăng ký tài khoản thành công!")
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Lỗi đăng ký: {str(e)}")


@app.post("/api/v1/auth/login", tags=["Authentication"])
def login_account(req: LoginRequest):
    """Đăng nhập tài khoản, xác thực mật khẩu qua bcrypt và trả về JWT Access Token."""
    user = db.authenticate_user(req.email, req.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email hoặc mật khẩu không chính xác!",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _build_auth_response(user, "Đăng nhập thành công!")


@app.post("/api/v1/auth/google", tags=["Authentication"])
def login_with_google(req: GoogleAuthRequest):
    """
    Đăng nhập / Đăng ký 1-Click bằng tài khoản Google (Google Identity Services / OAuth 2.0):
    Xác thực chữ ký ID Token trực tiếp từ Google -> Đồng bộ tài khoản vào SQL Server VeriTextAI -> Cấp JWT.
    """
    try:
        google_info = auth.verify_google_id_token(req.credential)
        user = db.upsert_google_user(
            google_id=google_info["google_id"],
            email=google_info["email"],
            full_name=google_info["full_name"],
            avatar_url=google_info["avatar_url"],
            role=req.role,
        )
        return _build_auth_response(user, "Đăng nhập bằng Google thành công!")
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Lỗi xác thực Google: {str(e)}")


@app.post("/api/v1/auth/google/link", tags=["Authentication"])
def link_my_google_account(
    req: GoogleAuthRequest,
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Liên kết tài khoản Google vào tài khoản VeriText đang đăng nhập (hỗ trợ đăng nhập song song Email + Google)."""
    try:
        google_info = auth.verify_google_id_token(req.credential)
        updated = db.link_google_account(
            user_id=current_user["id"],
            google_id=google_info["google_id"],
            avatar_url=google_info["avatar_url"],
        )
        return _build_auth_response(updated, "Liên kết tài khoản Google thành công!")
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Lỗi liên kết Google: {str(e)}")


@app.delete("/api/v1/auth/google/link", tags=["Authentication"])
def unlink_my_google_account(
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Hủy liên kết tài khoản Google khỏi tài khoản hiện tại (bắt buộc đã đặt mật khẩu)."""
    try:
        updated = db.unlink_google_account(user_id=current_user["id"])
        return _build_auth_response(updated, "Đã hủy liên kết tài khoản Google.")
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Lỗi hủy liên kết Google: {str(e)}")


@app.get("/api/v1/auth/me", tags=["Authentication"])
def get_my_profile(current_user: Dict[str, Any] = Depends(auth.get_current_user)):
    """Lấy thông tin tài khoản đang đăng nhập từ JWT Token."""
    return {"user": current_user}


@app.put("/api/v1/auth/profile", tags=["Authentication"])
def update_my_profile(
    req: UpdateProfileRequest,
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Cập nhật Họ tên, Avatar, Trường/Khoa/Lớp & Danh sách lớp, đồng thời cấp lại JWT mới (chặn tự nâng quyền RBAC)."""
    current_role = str(current_user.get("role") or "student").strip().lower()
    allowed_role_update: Optional[str] = None
    if req.role is not None:
        raw_role = req.role.strip().lower()
        if raw_role in ("admin", "quantri", "quản trị"):
            requested_role = "admin"
        elif raw_role in ("teacher", "giangvien", "giảng viên"):
            requested_role = "teacher"
        else:
            requested_role = "student"
        if requested_role != current_role and current_role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Không được phép tự thay đổi vai trò phân quyền (RBAC). Vui lòng liên hệ quản trị viên.",
            )
        if current_role == "admin":
            allowed_role_update = requested_role
    try:
        updated = db.update_user_profile(
            user_id=current_user["id"],
            full_name=req.full_name,
            role=allowed_role_update,
            avatar_url=req.avatar_url,
            school_name=req.school_name,
            department_name=req.department_name,
            academic_code=req.academic_code,
            class_name=req.class_name,
            managed_classes=req.managed_classes,
            default_preset=req.default_preset,
        )
        if not updated:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Người dùng không tồn tại.")
        return _build_auth_response(updated, "Cập nhật hồ sơ thành công!")
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))


@app.get("/api/v1/auth/preferences", tags=["Authentication"])
def get_my_preferences(current_user: Dict[str, Any] = Depends(auth.get_current_user)):
    """Lấy toàn bộ cấu hình cá nhân hoá (ngưỡng mặc định, từ điển miễn trừ, cỡ chữ, mẫu lời phê)."""
    return {"preferences": current_user.get("preferences") or {}}


@app.put("/api/v1/auth/preferences", tags=["Authentication"])
def update_my_preferences(
    req: UpdatePreferencesRequest,
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Lưu đồng bộ cấu hình cá nhân hoá của người dùng vào SQL Server VeriTextAI."""
    patch = req.model_dump(exclude_none=True)
    updated = db.update_user_preferences(current_user["id"], patch)
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Người dùng không tồn tại.")
    return {
        "success": True,
        "message": "Đã lưu cấu hình cá nhân hoá vào SQL Server!",
        "preferences": updated.get("preferences") or {},
        "user": updated,
    }


@app.post("/api/v1/auth/change-password", tags=["Authentication"])
def change_my_password(
    req: ChangePasswordRequest,
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Đổi mật khẩu an toàn (xác thực mật khẩu cũ qua bcrypt)."""
    try:
        db.change_user_password(
            user_id=current_user["id"],
            old_password=req.old_password,
            new_password=req.new_password,
        )
        return {"success": True, "message": "Đổi mật khẩu thành công!"}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))


@app.post("/api/v1/auth/forgot-password", tags=["Authentication"])
def request_password_reset(req: ForgotPasswordRequest):
    """
    Bước 1 Quên mật khẩu: Sinh mã OTP 6 số có hạn 10 phút (băm HMAC-SHA256 trong SQL Server)
    và gửi qua Email (SMTP Gmail). Nếu chưa cấu hình SMTP, tự động trả về chế độ dự phòng cục bộ.
    """
    try:
        otp_info = db.create_password_reset_otp(req.email, ttl_minutes=10)
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Lỗi tạo mã xác nhận: {str(e)}")

    if not otp_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy tài khoản nào đăng ký với địa chỉ email này.",
        )

    sent_smtp, delivery_mode = auth.send_password_reset_otp_email(
        to_email=otp_info["email"],
        full_name=otp_info["full_name"],
        otp_code=otp_info["otp_code"],
        expires_minutes=otp_info["expires_minutes"],
    )
    masked = auth.mask_email_address(otp_info["email"])

    if sent_smtp:
        return {
            "success": True,
            "delivery_mode": delivery_mode,
            "masked_email": masked,
            "expires_minutes": otp_info["expires_minutes"],
            "message": f"Đã gửi mã OTP 6 số tới {masked}. Vui lòng kiểm tra hộp thư (kể cả mục Spam).",
        }

    allow_demo_otp = os.environ.get("ALLOW_LOCAL_DEMO_OTP", "0").strip().lower() in ("1", "true", "yes", "on")
    if allow_demo_otp:
        return {
            "success": True,
            "delivery_mode": delivery_mode,
            "masked_email": masked,
            "expires_minutes": otp_info["expires_minutes"],
            "demo_otp": otp_info["otp_code"],
            "message": (
                f"Hệ thống đang bật chế độ OTP cục bộ (ALLOW_LOCAL_DEMO_OTP=1). "
                f"Mã OTP 6 số dành cho {masked} đã được cấp ngay bên dưới."
            ),
        }

    return {
        "success": True,
        "delivery_mode": "local_console",
        "masked_email": masked,
        "expires_minutes": otp_info["expires_minutes"],
        "message": (
            f"Hệ thống chưa cấu hình SMTP Email. Vì lý do bảo mật, mã OTP 6 số cho {masked} "
            f"không trả trực tiếp qua API mà chỉ ghi trên console máy chủ cục bộ."
        ),
    }


@app.post("/api/v1/auth/reset-password", tags=["Authentication"])
def confirm_password_reset(req: ResetPasswordRequest):
    """Bước 2 Quên mật khẩu: Xác thực mã OTP 6 số (tối đa 5 lần thử) và đặt mật khẩu mới."""
    if req.confirm_password is not None and req.new_password != req.confirm_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mật khẩu xác nhận không khớp!")
    try:
        result = db.verify_and_reset_password(
            email=req.email,
            otp_code=req.otp_code,
            new_password=req.new_password,
        )
        return {
            "success": True,
            "email": result["email"],
            "message": "Đặt lại mật khẩu thành công! Bạn có thể đăng nhập bằng mật khẩu mới.",
        }
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Lỗi đặt lại mật khẩu: {str(e)}")


# ==============================================================================
# 1. WEB DASHBOARD & HEALTH ENDPOINTS
# ==============================================================================

@app.get("/", tags=["Web Dashboard"])
async def serve_showcase(verify: Optional[str] = Query(default=None)):
    """Phục vụ trang Showcase điện ảnh chính (tự chuyển hướng /workspace?verify=... nếu quét mã QR cũ)."""
    if verify and verify.strip():
        return RedirectResponse(
            url=f"/workspace?verify={quote(verify.strip(), safe='')}",
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )
    showcase_index = os.path.join(SHOWCASE_DIR, "index.html")
    if os.path.exists(showcase_index):
        return FileResponse(showcase_index)
    index_file = os.path.join(WEB_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {
        "project": "AI-Generated Text Detection API (Ensemble PLMs)",
        "status": "online",
        "docs_url": "/docs",
    }


@app.get("/workspace", tags=["Web Dashboard"])
async def serve_workspace():
    """Phục vụ trạm làm việc Web Dashboard chính (Thẩm định, Chấm lớp, Lịch sử, Xác thực PDF)."""
    index_file = os.path.join(WEB_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {
        "project": "AI-Generated Text Detection API (Ensemble PLMs)",
        "status": "online",
        "docs_url": "/docs",
    }


@app.get("/health", tags=["General"])
@app.get("/api/v1/health", tags=["General"])
async def health_check():
    """Kiểm tra tình trạng hoạt động của Server và 8 mô hình Hybrid v4 đã nạp."""
    is_ready = detector_instance is not None
    device_info = "cpu"
    hybrid_rt = getattr(detector_instance, "_hybrid", None) if is_ready else None
    is_v4 = hybrid_rt is not None
    if is_ready:
        device_info = str(detector_instance.device)
        if detector_instance.device.type == "cuda":
            device_info += f" ({torch.cuda.get_device_name(0)})"

    models_map = {
        "bert": is_ready and detector_instance.model_bert is not None,
        "roberta": is_ready and detector_instance.model_roberta is not None,
        "longformer": is_ready and detector_instance.model_longformer is not None,
        "phobert": is_ready and detector_instance.model_phobert is not None,
        "phobert_v3_anchor": bool(is_v4 and "phobert_v3" in hybrid_rt.models),
        "xlmr": bool(is_v4 and "xlmr" in hybrid_rt.models),
        "gpt2_en": bool(is_v4 and "en" in hybrid_rt.extractors),
        "gpt2_vi": bool(is_v4 and "vi" in hybrid_rt.extractors),
        "stacking_meta_learner": is_ready and detector_instance.meta_classifier is not None,
        "vi_hybrid_stacking": bool(is_v4 and "vi" in hybrid_rt.pipelines),
    }
    neural_keys = ("bert", "roberta", "longformer", "phobert", "phobert_v3_anchor", "xlmr", "gpt2_en", "gpt2_vi")
    vi_weights = None
    if is_v4 and "vi" in hybrid_rt.pipelines:
        raw_vi_w = hybrid_rt.pipelines["vi"][1].get("plm_weights") or {}
        vi_weights = {k: round(float(v), 4) for k, v in raw_vi_w.items()}

    return {
        "status": "healthy" if is_ready else "initializing_or_error",
        "ready": is_ready,
        "version": "4.0.0",
        "engine": "hybrid_v4" if is_v4 else "legacy_v3",
        "device": device_info,
        "languages_supported": ["en", "vi"],
        "models_count": sum(1 for k in neural_keys if models_map[k]),
        "models_loaded": models_map,
        "ensemble_weights": {
            "longformer": round(float(detector_instance.weights[2]), 4) if is_ready else None,
            "bert": round(float(detector_instance.weights[0]), 4) if is_ready else None,
            "roberta": round(float(detector_instance.weights[1]), 4) if is_ready else None,
        } if is_ready else None,
        "vi_ensemble_weights": vi_weights,
        "inference_cache": get_combined_cache_stats(),
    }


# ==============================================================================
# 2. CORE DETECTION ENDPOINTS
# ==============================================================================

@app.post("/api/v1/detect", tags=["Detection"])
async def detect_text(
    req: DetectRequest,
    current_user: Optional[Dict[str, Any]] = Depends(auth.get_current_user_optional),
):
    """
    Phân tích một đoạn văn bản thô:
    Trả về xác suất văn bản do AI sinh (%), nhãn nhị phân, mức độ tin cậy
    và điểm số đóng góp của từng mô hình (BERT, RoBERTa, Longformer hoặc PhoBERT).
    """
    if detector_instance is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Mô hình AI chưa sẵn sàng hoặc đang khởi tạo. Vui lòng thử lại sau.",
        )

    clean_text = req.text.strip()
    if len(clean_text) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Văn bản quá ngắn để có thể nhận diện tin cậy.",
        )

    user_whitelist: List[str] = []
    if current_user and isinstance(current_user.get("preferences"), dict):
        user_whitelist = list(current_user["preferences"].get("domain_whitelist") or [])

    def _run_detect_pipeline():
        eff_threshold, preset_label = tfx.resolve_threshold(req.threshold, req.strictness_preset)
        bypass_raw = tfx.detect_bypass_attempts(clean_text)
        sanitized_text = bypass_raw["sanitized_text"] or clean_text
        filter_raw = tfx.apply_academic_filters(
            sanitized_text,
            filter_quotes=req.filter_quotes,
            filter_references=req.filter_references,
        )
        eval_text = filter_raw["filtered_text"] or sanitized_text

        result = detector_instance.predict(
            text=eval_text,
            threshold=eff_threshold,
            detailed=req.detailed,
            force_language=req.language,
        )
        xai_metrics = tfx.analyze_linguistic_xai(
            eval_text,
            language=result.get("language", "en"),
            domain_whitelist=user_whitelist,
        )
        result["preset_used"] = preset_label
        result["bypass_report"] = {k: v for k, v in bypass_raw.items() if k != "sanitized_text"}
        result["filter_report"] = {k: v for k, v in filter_raw.items() if k != "filtered_text"}
        result["xai_metrics"] = xai_metrics
        result["short_text_warning"] = bool(xai_metrics.get("short_text_warning", False))
        result["short_text_message"] = str(xai_metrics.get("short_text_message") or "")
        result["code_switching_note"] = str(xai_metrics.get("code_switching_note") or "")
        return result

    try:
        result = await run_in_threadpool(_run_detect_pipeline)
        return JSONResponse(status_code=status.HTTP_200_OK, content=result)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi trong quá trình suy luận mô hình: {str(e)}",
        )


MAX_UPLOAD_SIZE_BYTES = 15 * 1024 * 1024  # Giới hạn 15 MB cho tệp tài liệu lẻ
MAX_BATCH_ZIP_BYTES = 50 * 1024 * 1024    # Giới hạn 50 MB cho tệp .ZIP cả lớp
UPLOAD_CHUNK_SIZE = 256 * 1024            # Đọc từng mảnh 256 KB chống OOM DoS


async def _read_upload_bounded(upload: UploadFile, max_bytes: int, error_msg: str) -> bytes:
    """Đọc tệp tải lên theo từng chunk, dừng ngay khi vượt ngưỡng dung lượng cho phép."""
    chunks: List[bytes] = []
    total = 0
    try:
        while True:
            piece = await upload.read(UPLOAD_CHUNK_SIZE)
            if not piece:
                break
            total += len(piece)
            if total > max_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=error_msg,
                )
            chunks.append(piece)
        return b"".join(chunks)
    finally:
        await upload.close()


def _execute_full_analysis_and_save(
    clean_text: str,
    threshold: float,
    title: Optional[str] = None,
    filename: Optional[str] = None,
    language: Optional[str] = None,
    strictness_preset: Optional[str] = None,
    filter_quotes: bool = False,
    filter_references: bool = False,
    current_user: Optional[Dict[str, Any]] = None,
    batch_id: Optional[int] = None,
    student_label: Optional[str] = None,
    ocr_report: Optional[Dict[str, Any]] = None,
    class_code: Optional[str] = None,
    override_whitelist: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Helper dùng chung: Tiền kiểm Anti-Bypass -> Lọc học thuật -> Suy luận Song ngữ (AI + Cấp câu)
    -> Phân tích bằng chứng XAI (kèm Từ điển chuyên ngành miễn trừ cá nhân) -> Phân loại 4 cấp độ -> Lưu SQL Server VeriTextAI.
    """
    t0 = time.time()

    # Đọc trực tiếp Từ điển miễn trừ (ưu tiên Từ điển Giảng viên lớp học nếu có override_whitelist)
    user_whitelist: List[str] = []
    if override_whitelist is not None:
        user_whitelist = list(override_whitelist)
    elif current_user:
        if isinstance(current_user.get("preferences"), dict):
            user_whitelist = list(current_user["preferences"].get("domain_whitelist") or [])
        elif current_user.get("id"):
            try:
                full_user = db.get_user_by_id(int(current_user["id"]))
                if full_user and isinstance(full_user.get("preferences"), dict):
                    user_whitelist = list(full_user["preferences"].get("domain_whitelist") or [])
            except Exception:
                user_whitelist = []

    # 1. Ngưỡng & Tiền kiểm tra Anti-Bypass (phát hiện + khôi phục văn bản sạch)
    eff_threshold, preset_label = tfx.resolve_threshold(threshold, strictness_preset)
    bypass_raw = tfx.detect_bypass_attempts(clean_text)
    sanitized_text = bypass_raw["sanitized_text"] or clean_text

    # 2. Bộ lọc học thuật (bỏ trích dẫn / tài liệu tham khảo nếu giảng viên bật)
    filter_raw = tfx.apply_academic_filters(
        sanitized_text,
        filter_quotes=filter_quotes,
        filter_references=filter_references,
    )
    eval_text = filter_raw["filtered_text"] or sanitized_text

    # 3. Suy luận AI tổng thể & cấp câu trên văn bản đã làm sạch (đồng nhất tuyến ngôn ngữ)
    overall_pred = detector_instance.predict(
        eval_text,
        threshold=eff_threshold,
        detailed=True,
        force_language=language,
    )
    detected_lang = overall_pred.get("language", "en")
    sentences = detector_instance.analyze_sentences(
        eval_text,
        threshold=eff_threshold,
        force_language=detected_lang,
    )

    # 4. Phân tích bằng chứng ngôn ngữ học (XAI) & phân loại 4 mức can thiệp
    # Chế độ Khách (chưa đăng nhập — tương đương Extension): kiểm tra nhanh + giải thích XAI, KHÔNG lưu lịch sử SQL Server
    is_logged_in = bool(current_user and current_user.get("id"))
    xai_metrics = tfx.analyze_linguistic_xai(
        eval_text,
        language=detected_lang,
        domain_whitelist=user_whitelist,
    )
    authorship_tier = tfx.classify_authorship_tier(
        overall_ai_prob=overall_pred["ai_probability"],
        sentences=sentences,
        threshold=eff_threshold,
        has_bypass_warning=bypass_raw["has_bypass_warning"],
    )
    if is_logged_in:
        self_check_tips = tfx.build_student_self_check_tips(
            overall_ai_prob=overall_pred["ai_probability"],
            xai_metrics=xai_metrics,
            sentences=sentences,
            threshold=eff_threshold,
        )
        section_breakdown = tfx.analyze_section_breakdown(
            sentences=sentences,
            threshold=eff_threshold,
        )
        readability_report = tfx.analyze_readability_and_citations(
            text=eval_text,
            sentences=sentences,
            threshold=eff_threshold,
        )
    else:
        self_check_tips = []
        section_breakdown = []
        readability_report = None

    total_time_ms = round((time.time() - t0) * 1000, 2)

    red_count = sum(1 for s in sentences if s["highlight_color"] == "red")
    yellow_count = sum(1 for s in sentences if s["highlight_color"] == "yellow")
    green_count = sum(1 for s in sentences if s["highlight_color"] == "green")

    bypass_public = {k: v for k, v in bypass_raw.items() if k != "sanitized_text"}
    filter_public = {k: v for k, v in filter_raw.items() if k != "filtered_text"}
    risk_level = bp.classify_risk_level(
        overall_pred["ai_probability"],
        bypass_public["has_bypass_warning"],
        threshold=eff_threshold,
    )

    raw_auto_title = title or (f"Tài liệu: {filename}" if filename else sanitized_text[:45] + ("..." if len(sanitized_text) > 45 else ""))
    auto_title = bp._EXCEL_ILLEGAL_CTRL_RE.sub(" ", str(raw_auto_title)).strip() or "Tài liệu thẩm định"
    eval_word_count = len(eval_text.split())
    overall_pred["preset_used"] = preset_label

    scan_id: Optional[int] = None
    audit_code: Optional[str] = None
    if is_logged_in:
        scan_id = db.save_scan(
            title=auto_title,
            filename=filename,
            full_text=clean_text,
            word_count=eval_word_count,
            char_count=len(eval_text),
            ai_probability=overall_pred["ai_probability"],
            verdict=overall_pred["label"],
            confidence=overall_pred["confidence"],
            inference_time_ms=total_time_ms,
            details_json={
                "language": detected_lang,
                "language_label": overall_pred.get("language_label", "Tiếng Anh"),
                "detected_model": overall_pred.get("detected_model", ""),
                "preset_used": preset_label,
                "threshold_used": eff_threshold,
                "sentences": sentences,
                "model_breakdown": overall_pred.get("model_breakdown"),
                "xai_metrics": xai_metrics,
                "bypass_report": bypass_public,
                "filter_report": filter_public,
                "ocr_report": ocr_report,
                "authorship_tier": authorship_tier,
            },
            user_id=current_user["id"],
            language=detected_lang,
            perplexity_score=xai_metrics.get("perplexity_score"),
            burstiness_score=xai_metrics.get("burstiness_score"),
            has_bypass_warning=bypass_public["has_bypass_warning"],
            bypass_details=json.dumps(bypass_public, ensure_ascii=False) if bypass_public["has_bypass_warning"] else None,
            authorship_tier=authorship_tier["code"],
            xai_metrics=xai_metrics,
            batch_id=batch_id,
            student_label=student_label,
            risk_level=risk_level,
            class_code=class_code,
        )
        audit_code = auth.compute_audit_code(
            scan_id=scan_id,
            ai_probability=overall_pred["ai_probability"],
            word_count=eval_word_count,
        )

    return {
        "scan_id": scan_id,
        "audit_code": audit_code,
        "guest_mode": not is_logged_in,
        "class_code": (class_code or "").strip() if is_logged_in else "",
        "review_status": "",
        "teacher_note": "",
        "is_pinned": False,
        "saved_by_user": is_logged_in,
        "saved_user_name": current_user.get("full_name") if is_logged_in else None,
        "cache_hit": bool(overall_pred.get("cache_hit", False)),
        "overall": overall_pred,
        "risk_level": risk_level,
        "authorship_tier": authorship_tier,
        "bypass_report": bypass_public,
        "filter_report": filter_public,
        "ocr_report": ocr_report,
        "xai_metrics": xai_metrics,
        "short_text_warning": bool(xai_metrics.get("short_text_warning", False)),
        "short_text_message": str(xai_metrics.get("short_text_message") or ""),
        "code_switching_note": str(xai_metrics.get("code_switching_note") or ""),
        "self_check_tips": self_check_tips,
        "section_breakdown": section_breakdown,
        "readability_report": readability_report,
        "sentence_summary": {
            "total_sentences": len(sentences),
            "ai_hotspots_red": red_count,
            "ai_suspicious_yellow": yellow_count,
            "human_green": green_count,
        },
        "sentences": sentences,
        "total_processing_time_ms": total_time_ms,
    }


@app.post("/api/v1/detect/sentences", tags=["Detection"])
async def detect_sentences(
    req: SentenceAnalysisRequest,
    current_user: Optional[Dict[str, Any]] = Depends(auth.get_current_user_optional),
):
    """
    Phân tích diễn giải cấp câu (AI Hotspots) + Anti-Bypass + XAI phục vụ Chrome Extension & Web Dashboard.
    """
    if detector_instance is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Mô hình AI chưa sẵn sàng.",
        )

    clean_text = req.text.strip()
    if len(clean_text) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Văn bản quá ngắn để bóc tách câu.",
        )

    try:
        return await run_in_threadpool(
            _execute_full_analysis_and_save,
            clean_text=clean_text,
            threshold=req.threshold,
            title=req.title,
            language=req.language,
            strictness_preset=req.strictness_preset,
            filter_quotes=req.filter_quotes,
            filter_references=req.filter_references,
            current_user=current_user,
            class_code=req.class_code,
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi phân tích cấp câu: {str(e)}",
        )


@app.post("/api/v1/detect/web", tags=["Web Dashboard"])
async def detect_web(
    req: WebDetectRequest,
    current_user: Optional[Dict[str, Any]] = Depends(auth.get_current_user_optional),
):
    """
    Endpoint tối ưu cho Web Dashboard: Phân tích toàn diện cả đoạn văn, từng câu,
    Anti-Bypass, Bộ lọc học thuật, XAI và lưu lịch sử vào SQL Server.
    """
    return await detect_sentences(
        SentenceAnalysisRequest(
            text=req.text,
            threshold=req.threshold,
            title=req.title,
            language=req.language,
            strictness_preset=req.strictness_preset,
            filter_quotes=req.filter_quotes,
            filter_references=req.filter_references,
            class_code=req.class_code,
        ),
        current_user=current_user,
    )


@app.post("/api/v1/detect/upload", tags=["Web Dashboard"])
async def detect_uploaded_file(
    file: UploadFile = File(...),
    threshold: float = Form(0.5, ge=0.0, le=1.0),
    strictness_preset: Optional[str] = Form(None),
    filter_quotes: bool = Form(False),
    filter_references: bool = Form(False),
    language: Optional[str] = Form(None),
    class_code: Optional[str] = Form(None),
    current_user: Optional[Dict[str, Any]] = Depends(auth.get_current_user_optional),
):
    """
    Tiếp nhận tệp tin tải lên (.PDF, .PDF scan, .DOCX, .DOC, .TXT, và ảnh .PNG, .JPG, .JPEG, .WEBP, .BMP):
    Tự động trích xuất văn bản sạch (kích hoạt OCR ngoại tuyến nếu là ảnh hoặc PDF scan), kiểm tra Anti-Bypass,
    lọc trích dẫn/tài liệu tham khảo, suy luận AI + XAI và lưu lịch sử thẩm định kèm tên tệp gốc.
    """
    if detector_instance is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Mô hình AI chưa sẵn sàng.",
        )

    content_bytes = await _read_upload_bounded(
        file,
        MAX_UPLOAD_SIZE_BYTES,
        "Tệp tin vượt quá kích thước tối đa cho phép (15 MB).",
    )
    if not content_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tệp tin tải lên rỗng (Empty file).",
        )

    try:
        parse_meta = await run_in_threadpool(extract_text_with_meta, file.filename, content_bytes)
        extracted_text = parse_meta["text"]
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Lỗi đọc nội dung tệp tin: {str(e)}",
        )

    if len(extracted_text.split()) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nội dung văn bản trong tệp quá ngắn (yêu cầu ít nhất 5 từ).",
        )
    if len(extracted_text) > MAX_INPUT_TEXT_CHARS:
        extracted_text = extracted_text[:MAX_INPUT_TEXT_CHARS]

    ocr_report = {
        "ocr_used": bool(parse_meta.get("ocr_used")),
        "source_extension": parse_meta.get("extension", ""),
        "ocr_pages": int(parse_meta.get("ocr_pages", 0)),
        "ocr_total_pages": int(parse_meta.get("ocr_total_pages", 0)),
        "ocr_note": parse_meta.get("ocr_note", ""),
    }

    res = await run_in_threadpool(
        _execute_full_analysis_and_save,
        clean_text=extracted_text,
        threshold=threshold,
        filename=file.filename,
        strictness_preset=strictness_preset,
        filter_quotes=filter_quotes,
        filter_references=filter_references,
        language=(language if language in ("vi", "en") else None),
        current_user=current_user,
        ocr_report=ocr_report if ocr_report["ocr_used"] else None,
        class_code=class_code,
    )
    res["filename"] = file.filename
    res["extracted_text"] = extracted_text
    return res


@app.post("/api/v1/detect/batch", tags=["Detection"])
async def detect_batch(req: BatchDetectRequest):
    """Phân tích danh sách hàng loạt văn bản (Batch Processing)."""
    if detector_instance is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Mô hình AI chưa sẵn sàng.",
        )

    def _run_batch():
        t0 = time.time()
        results = []
        for idx, text in enumerate(req.texts):
            clean = (text or "").strip()
            if not clean:
                results.append({"index": idx, "success": False, "error": "Văn bản rỗng."})
                continue
            if len(clean) > MAX_INPUT_TEXT_CHARS:
                results.append({"index": idx, "success": False, "error": f"Văn bản vượt quá giới hạn {MAX_INPUT_TEXT_CHARS:,} ký tự."})
                continue
            try:
                bypass_raw = tfx.detect_bypass_attempts(clean)
                eval_text = bypass_raw["sanitized_text"] or clean
                pred = detector_instance.predict(eval_text, threshold=req.threshold, detailed=False)
                pred["bypass_report"] = {k: v for k, v in bypass_raw.items() if k != "sanitized_text"}
                results.append({"index": idx, "success": True, "result": pred})
            except Exception as e:
                results.append({"index": idx, "success": False, "error": f"Lỗi xử lý mẫu #{idx}: {str(e)}"})
        total_time_ms = round((time.time() - t0) * 1000, 2)
        return {
            "total_items": len(req.texts),
            "processed_items": len(results),
            "total_time_ms": total_time_ms,
            "results": results,
        }

    return await run_in_threadpool(_run_batch)


# ==============================================================================
# 3. HISTORY, STATISTICS & AUDIT REPORT ENDPOINTS
# ==============================================================================

@app.get("/api/v1/history", tags=["History"])
def get_scan_history(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    q: Optional[str] = Query(None, description="Từ khóa tìm kiếm tên tài liệu, người nộp hoặc mã ID"),
    language: Optional[str] = Query(None, description="Lọc ngôn ngữ: 'vi' hoặc 'en'"),
    verdict: Optional[str] = Query(None, description="Lọc nhãn: 'AI-generated' hoặc 'Human-written'"),
    bypass_only: bool = Query(False, description="Chỉ lấy các bài phát hiện tiểu xảo Anti-Bypass"),
    class_code: Optional[str] = Query(None, description="Lọc theo mã lớp học phần"),
    review_status: Optional[str] = Query(None, description="Lọc theo trạng thái duyệt: approved / revise / interview / unreviewed"),
    pinned_only: bool = Query(False, description="Chỉ lấy các bài đã ghim sao"),
    date_from: Optional[str] = Query(None, description="Lọc từ ngày (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(None, description="Lọc đến ngày (YYYY-MM-DD)"),
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Lấy danh sách các lần thẩm định từ CSDL Microsoft SQL Server theo RBAC kèm tìm kiếm & lọc đa chiều (yêu cầu đăng nhập)."""
    user_id = current_user["id"]
    role = current_user["role"]
    items = db.get_history(
        limit=limit,
        offset=offset,
        user_id=user_id,
        role=role,
        search_query=q,
        language=language,
        verdict=verdict,
        bypass_only=bypass_only,
        class_code=class_code,
        review_status=review_status,
        pinned_only=pinned_only,
        date_from=date_from,
        date_to=date_to,
    )
    for it in items:
        it["audit_code"] = auth.compute_audit_code(
            scan_id=it["id"],
            ai_probability=it["ai_probability"],
            word_count=it["word_count"],
        )
    return {"total": len(items), "history": items, "current_user": current_user}


@app.get("/api/v1/history/export", tags=["History"])
def export_filtered_history(
    format: str = Query("xlsx", description="Định dạng xuất: 'xlsx' (Excel 2 sheet) hoặc 'csv' (UTF-8 BOM)"),
    q: Optional[str] = Query(None),
    language: Optional[str] = Query(None),
    verdict: Optional[str] = Query(None),
    bypass_only: bool = Query(False),
    class_code: Optional[str] = Query(None),
    review_status: Optional[str] = Query(None),
    pinned_only: bool = Query(False),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    current_user: Dict[str, Any] = Depends(auth.get_required_user_from_header_or_query),
):
    """Xuất danh sách Lịch sử thẩm định đang lọc ra tệp Excel (.XLSX) hoặc .CSV đúng theo quyền RBAC (yêu cầu đăng nhập)."""
    user_id = current_user["id"]
    role = current_user["role"]
    items = db.get_history(
        limit=500,
        offset=0,
        user_id=user_id,
        role=role,
        search_query=q,
        language=language,
        verdict=verdict,
        bypass_only=bypass_only,
        class_code=class_code,
        review_status=review_status,
        pinned_only=pinned_only,
        date_from=date_from,
        date_to=date_to,
    )
    for it in items:
        it["audit_code"] = auth.compute_audit_code(
            scan_id=it["id"],
            ai_probability=it["ai_probability"],
            word_count=it["word_count"],
        )

    filter_parts = []
    if q:
        filter_parts.append(f"Từ khóa='{q}'")
    if class_code:
        filter_parts.append(f"Lớp={class_code}")
    if language in ("vi", "en"):
        filter_parts.append(f"Ngôn ngữ={language.upper()}")
    if verdict:
        filter_parts.append(f"Kết luận={verdict}")
    if review_status:
        filter_parts.append(f"Duyệt={review_status}")
    if bypass_only:
        filter_parts.append("Chỉ Anti-Bypass")
    if pinned_only:
        filter_parts.append("Chỉ bài đã ghim")
    if date_from or date_to:
        filter_parts.append(f"Ngày: {date_from or '...'} -> {date_to or '...'}")
    filter_summary = " | ".join(filter_parts) if filter_parts else "Tất cả bản ghi"
    user_label = (current_user.get("full_name") or current_user.get("email")) if current_user else "Khách vãng lai"

    fmt = (format or "xlsx").strip().lower()
    if fmt == "csv":
        csv_bytes = bp.generate_history_csv_bytes(items)
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=VeriText_LichSu_KiemDinh.csv"},
        )

    xlsx_bytes = bp.generate_history_excel_bytes(items, user_label=user_label, filter_summary=filter_summary)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=VeriText_LichSu_KiemDinh.xlsx"},
    )


@app.get("/api/v1/classes/summary", tags=["History"])
def get_classes_scan_summary(
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Thống kê số bài đã chấm & tỷ lệ AI trung bình theo từng lớp học phần (RBAC — yêu cầu đăng nhập)."""
    return {"classes": db.get_class_summaries(user_id=current_user["id"], role=current_user["role"])}


@app.get("/api/v1/history/{scan_id}", tags=["History"])
def get_scan_detail(
    scan_id: int,
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Lấy thông tin chi tiết một lượt quét theo ID (yêu cầu đăng nhập)."""
    user_id = current_user["id"]
    role = current_user["role"]
    if role == "student" and cdb.is_scan_ai_hidden_for_student(scan_id, user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Giảng viên đang tắt quyền xem điểm AI cho bài nộp này.",
        )
    item = db.get_scan_by_id(scan_id, user_id=user_id, role=role)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lượt quét này hoặc bạn không có quyền xem.")
    item["audit_code"] = auth.compute_audit_code(
        scan_id=item["id"],
        ai_probability=item["ai_probability"],
        word_count=item["word_count"],
    )
    stored_sents = (item.get("details") or {}).get("sentences") or []
    eff_thr = float(item.get("threshold_used") or 0.5)
    if not item.get("preset_used"):
        item["preset_used"] = tfx.get_preset_label(tfx.find_preset_by_threshold(eff_thr) or "balanced")
        if isinstance(item.get("details"), dict):
            item["details"]["preset_used"] = item["preset_used"]
    body_text = item.get("full_text") or item.get("text_snippet") or ""
    stored_xai = item.get("xai_metrics") if isinstance(item.get("xai_metrics"), dict) else {}
    if "short_text_warning" in stored_xai:
        item["short_text_warning"] = bool(stored_xai.get("short_text_warning"))
        item["short_text_message"] = str(stored_xai.get("short_text_message") or "")
        item["code_switching_note"] = str(stored_xai.get("code_switching_note") or "")
    else:
        stat_ctx = tfx.assess_statistical_context(body_text, item.get("language") or "vi")
        item["short_text_warning"] = bool(stat_ctx["short_text_warning"])
        item["short_text_message"] = str(stat_ctx["short_text_message"])
        item["code_switching_note"] = str(stat_ctx["code_switching_note"])
    item["self_check_tips"] = tfx.build_student_self_check_tips(
        overall_ai_prob=float(item.get("ai_probability") or 0.0),
        xai_metrics=item.get("xai_metrics"),
        sentences=stored_sents,
        threshold=eff_thr,
    )
    item["section_breakdown"] = tfx.analyze_section_breakdown(
        sentences=stored_sents,
        threshold=eff_thr,
    )
    item["readability_report"] = tfx.analyze_readability_and_citations(
        text=body_text,
        sentences=stored_sents,
        threshold=eff_thr,
    )
    return item


@app.post("/api/v1/compare", tags=["Detection"])
async def compare_document_versions_endpoint(
    req: CompareVersionsRequest,
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """
    So sánh 2 phiên bản bài viết (Version Diff & AI Reduction Tracker — yêu cầu đăng nhập):
    - Hỗ trợ chọn 2 lượt quét từ Lịch sử (có kiểm tra RBAC chặt chẽ) hoặc dán 2 đoạn văn bản trực tiếp.
    - Trả về mức giảm % AI, chênh lệch số từ và bảng đối chiếu chi tiết từng câu.
    """
    user_id = current_user["id"]
    role = current_user["role"]
    force_lang = req.language if req.language in ("vi", "en") else None

    def _resolve_side(scan_id: Optional[int], raw_text: Optional[str], side_label: str) -> Dict[str, Any]:
        if scan_id is not None:
            if role == "student" and cdb.is_scan_ai_hidden_for_student(int(scan_id), user_id):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Giảng viên đang tắt quyền xem điểm AI cho bài nộp này nên không thể đối chiếu % AI.",
                )
            rec = db.get_scan_by_id(int(scan_id), user_id=user_id, role=role)
            if not rec:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Không tìm thấy lượt quét #{scan_id} ({side_label}) hoặc bạn không có quyền xem.",
                )
            sents = (rec.get("details") or {}).get("sentences") or []
            if not sents and detector_instance is not None:
                sents = detector_instance.analyze_sentences(
                    rec.get("full_text") or rec.get("text_snippet") or "",
                    threshold=req.threshold,
                    force_language=rec.get("language") or force_lang,
                )
            return {
                "title": rec.get("title") or f"Lượt quét #{scan_id}",
                "scan_id": int(scan_id),
                "timestamp": rec.get("timestamp") or "",
                "language": rec.get("language") or "en",
                "ai_probability": float(rec.get("ai_probability") or 0.0),
                "word_count": int(rec.get("word_count") or 0),
                "sentences": sents,
            }

        clean = (raw_text or "").strip()
        if len(clean) < 10:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{side_label} cần có ít nhất 10 ký tự hoặc chọn 1 lượt quét trong Lịch sử.",
            )
        if detector_instance is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Mô hình AI chưa sẵn sàng.",
            )
        bypass = tfx.detect_bypass_attempts(clean)
        sanitized = bypass["sanitized_text"] or clean
        pred = detector_instance.predict(
            sanitized,
            threshold=req.threshold,
            detailed=False,
            force_language=force_lang,
        )
        lang = pred.get("language", "en")
        sents = detector_instance.analyze_sentences(
            sanitized,
            threshold=req.threshold,
            force_language=lang,
        )
        return {
            "title": side_label,
            "scan_id": None,
            "timestamp": "Văn bản dán trực tiếp",
            "language": lang,
            "ai_probability": float(pred.get("ai_probability") or 0.0),
            "word_count": len(sanitized.split()),
            "sentences": sents,
        }

    def _run_compare():
        t0 = time.time()
        old_side = _resolve_side(req.old_scan_id, req.old_text, "Bản cũ (Lần 1)")
        new_side = _resolve_side(req.new_scan_id, req.new_text, "Bản mới (Lần 2)")
        comparison = tfx.compare_document_versions(
            old_sentences=old_side["sentences"],
            new_sentences=new_side["sentences"],
            old_ai_prob=old_side["ai_probability"],
            new_ai_prob=new_side["ai_probability"],
            old_word_count=old_side["word_count"],
            new_word_count=new_side["word_count"],
            threshold=req.threshold,
        )
        return {
            "success": True,
            "old_meta": {
                "title": old_side["title"],
                "scan_id": old_side["scan_id"],
                "timestamp": old_side["timestamp"],
                "language": old_side["language"],
                "word_count": old_side["word_count"],
                "ai_probability": old_side["ai_probability"],
            },
            "new_meta": {
                "title": new_side["title"],
                "scan_id": new_side["scan_id"],
                "timestamp": new_side["timestamp"],
                "language": new_side["language"],
                "word_count": new_side["word_count"],
                "ai_probability": new_side["ai_probability"],
            },
            "comparison": comparison,
            "processing_time_ms": round((time.time() - t0) * 1000, 2),
        }

    return await run_in_threadpool(_run_compare)


@app.patch("/api/v1/history/{scan_id}/review", tags=["History"])
def save_teacher_review(
    scan_id: int,
    req: UpdateScanReviewRequest,
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """Giảng viên ghi trạng thái duyệt & lời phê cho lượt quét (đồng bộ 2 chiều sang Classroom Drive & PDF QR)."""
    sub_link = cdb.get_submission_link_by_scan(scan_id)
    if sub_link and current_user["role"] != "admin" and int(sub_link["teacher_id"]) != int(current_user["id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ giảng viên phụ trách lớp học phần này mới được phê duyệt bài nộp.",
        )
    if not db.get_scan_by_id(scan_id, user_id=current_user["id"], role=current_user["role"]):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy lượt quét hoặc bạn không có quyền đánh giá.",
        )
    org_parts = [p for p in [current_user.get("department_name"), current_user.get("school_name")] if p]
    reviewer_org = " — ".join(org_parts)
    try:
        updated = db.update_scan_review(
            scan_id=scan_id,
            reviewer_name=current_user.get("full_name") or "Giảng viên",
            reviewer_org=reviewer_org,
            review_status=req.review_status,
            teacher_note=req.teacher_note,
            class_code=req.class_code,
            sync_submission=True,
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lượt quét để đánh giá.")
    return {"success": True, "message": "Đã lưu đánh giá và đồng bộ biên bản!", "review": updated}


@app.patch("/api/v1/history/{scan_id}/pin", tags=["History"])
def toggle_scan_bookmark(
    scan_id: int,
    req: TogglePinRequest,
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Đánh dấu sao (ghim) hoặc bỏ ghim một lượt quét quan trọng (kiểm tra RBAC & ẩn điểm AI)."""
    if current_user["role"] == "student" and cdb.is_scan_ai_hidden_for_student(scan_id, current_user["id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Giảng viên đang tắt quyền xem điểm AI cho bài nộp này.",
        )
    result = db.toggle_scan_pin(scan_id=scan_id, is_pinned=req.is_pinned, user_id=current_user["id"], role=current_user["role"])
    if result is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lượt quét hoặc bạn không có quyền ghim.")
    return {"success": True, "scan_id": scan_id, "is_pinned": result}


@app.delete("/api/v1/history/{scan_id}", tags=["History"])
def delete_scan_record(
    scan_id: int,
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Xóa một bản ghi lịch sử thẩm định khỏi CSDL (bảo vệ toàn vẹn bài nộp chính thức trong Classroom Drive)."""
    if current_user["role"] != "admin" and cdb.get_submission_link_by_scan(scan_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Không thể xóa lượt chấm đã gắn với bài nộp chính thức trong Lớp học.",
        )
    success = db.delete_scan(scan_id, user_id=current_user["id"], role=current_user["role"])
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy mục để xóa hoặc bạn không có quyền.")
    return {"success": True, "deleted_id": scan_id}


@app.get("/api/v1/stats", tags=["History"])
def get_dashboard_stats(
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Lấy các chỉ số KPI thống kê tổng hợp phục vụ hiển thị trên Dashboard (yêu cầu đăng nhập)."""
    return db.get_statistics(user_id=current_user["id"], role=current_user["role"])


@app.get("/api/v1/report/pdf/{scan_id}", tags=["Audit Report"])
def export_pdf_report(
    scan_id: int,
    request: Request,
    current_user: Dict[str, Any] = Depends(auth.get_required_user_from_header_or_query),
):
    """
    Sinh và tải về Báo Cáo Giám Định Nguồn Gốc Văn Bản dạng PDF (AI Audit Certificate — yêu cầu đăng nhập)
    có đánh số trang, đóng dấu phân rã mô hình, mã QR động và bảng cấp câu AI Hotspots (có kiểm tra RBAC).
    """
    user_id = current_user["id"]
    role = current_user["role"]
    if role == "student" and cdb.is_scan_ai_hidden_for_student(scan_id, user_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Giảng viên đang tắt quyền xem biên bản điểm AI cho bài nộp này.",
        )
    scan_data = db.get_scan_by_id(scan_id, user_id=user_id, role=role)
    if not scan_data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy dữ liệu lượt quét hoặc bạn không có quyền truy cập.")

    try:
        scan_data["audit_code"] = auth.compute_audit_code(
            scan_id=scan_data["id"],
            ai_probability=scan_data["ai_probability"],
            word_count=scan_data["word_count"],
        )
        public_base = os.environ.get("PUBLIC_BASE_URL", "").strip().rstrip("/")
        if public_base:
            safe_verify_base = public_base
        else:
            req_host = (request.url.hostname or "").lower()
            if req_host in ("localhost", "127.0.0.1"):
                safe_verify_base = str(request.base_url).rstrip("/")
            else:
                safe_verify_base = "http://localhost:8000"
        scan_data["verify_base_url"] = safe_verify_base
        pdf_bytes = generate_pdf_report(scan_data)
        filename = f"AI_Audit_Report_{scan_id:06d}.pdf"
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f"inline; filename={filename}",
                "Content-Type": "application/pdf",
            },
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi khởi tạo tệp PDF: {str(e)}",
        )


@app.get("/api/v1/verify/{audit_code}", tags=["Audit Report"])
def verify_audit_certificate(audit_code: str):
    """
    Cổng Xác Thực Chống Làm Giả Biên Bản Kiểm Định PDF (HMAC-SHA256 + QR Code):
    Kiểm tra chữ ký mật mã của mã chứng thực (dạng VT-000123-A8F912BC) đối chiếu trực tiếp
    với bản ghi gốc bất biến trong CSDL Microsoft SQL Server VeriTextAI.
    """
    clean_code = (audit_code or "").strip().upper()
    m = auth.AUDIT_CODE_REGEX.match(clean_code)
    if not m:
        return {
            "valid": False,
            "audit_code": clean_code,
            "message": "Định dạng mã chứng thực không hợp lệ (Chuẩn: VT-XXXXXX-8KÝTỰHEX).",
        }

    scan_id = int(m.group(1))
    record = db.get_scan_public_verification(scan_id)
    if not record:
        return {
            "valid": False,
            "audit_code": clean_code,
            "message": "Không tìm thấy hồ sơ gốc trong hệ thống SQL Server VeriTextAI!",
        }

    is_authentic = auth.parse_and_verify_audit_code(clean_code, record)
    if not is_authentic:
        return {
            "valid": False,
            "audit_code": clean_code,
            "message": "CẢNH BÁO GIẢ MẠO: Chữ ký số không khớp! Biên bản PDF có dấu hiệu bị chỉnh sửa kết quả.",
        }

    if cdb.is_scan_ai_hidden_public(scan_id):
        return {
            "valid": False,
            "audit_code": clean_code,
            "ai_hidden_by_teacher": True,
            "message": "Giảng viên đang tắt chế độ công khai điểm AI cho bài nộp thuộc biên bản này.",
        }

    return {
        "valid": True,
        "audit_code": clean_code,
        "message": "Biên bản kiểm định hợp lệ — Khớp 100% với dữ liệu gốc trên SQL Server VeriTextAI.",
        "certificate": record,
    }


# ==============================================================================
# 4. CLASSROOM BATCH GRADING & EXCEL/CSV EXPORT ENDPOINTS (TEACHER RBAC)
# ==============================================================================

@app.post("/api/v1/classroom/batch-scan", tags=["Classroom Grading"])
async def classroom_batch_scan(
    batch_name: str = Form("Đợt chấm bài lớp học", max_length=200),
    class_code: Optional[str] = Form(None),
    threshold: float = Form(0.5, ge=0.0, le=1.0),
    strictness_preset: Optional[str] = Form(None),
    filter_quotes: bool = Form(False),
    filter_references: bool = Form(True),
    files: List[UploadFile] = File(...),
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """
    Chấm bài hàng loạt cả lớp dành riêng cho Giảng viên (RBAC role='teacher'):
    - Tiếp nhận 1 tệp .ZIP (nén từ LMS/Classroom/Moodle) hoặc chọn nhiều tệp (.docx, .doc, .pdf, .txt).
    - Tự động giải nén an toàn, chạy Anti-Bypass + Lọc học thuật + AI Song ngữ + XAI cho từng bài.
    - Lưu vào bảng classroom_batches & detection_history trong SQL Server và xếp hạng rủi ro giảm dần.
    """
    if detector_instance is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Mô hình AI chưa sẵn sàng.",
        )

    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vui lòng tải lên ít nhất 1 tệp bài nộp hoặc 1 tệp .ZIP.",
        )
    if len(files) > bp.MAX_BATCH_FILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Vượt quá giới hạn tối đa {bp.MAX_BATCH_FILES} tệp trong một đợt chấm.",
        )

    t0 = time.time()
    uploaded_items = []
    total_uploaded_bytes = 0
    try:
        for f in files:
            fname = f.filename or "untitled.txt"
            max_allowed = MAX_BATCH_ZIP_BYTES if fname.lower().endswith(".zip") else MAX_UPLOAD_SIZE_BYTES
            content = await _read_upload_bounded(
                f,
                max_allowed,
                f"Tệp '{fname}' vượt quá giới hạn dung lượng cho phép ({max_allowed // (1024 * 1024)} MB).",
            )
            total_uploaded_bytes += len(content)
            if total_uploaded_bytes > MAX_BATCH_ZIP_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"Tổng dung lượng tải lên vượt quá giới hạn {MAX_BATCH_ZIP_BYTES // (1024 * 1024)} MB cho mỗi đợt chấm.",
                )
            uploaded_items.append((fname, content))
    finally:
        for f in files:
            try:
                await f.close()
            except Exception:
                pass

    valid_docs, skipped_files = await run_in_threadpool(bp.extract_files_from_uploads, uploaded_items)
    if not valid_docs:
        reasons = "; ".join(f"{s['filename']}: {s['reason']}" for s in skipped_files[:5])
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Không trích xuất được bài nộp hợp lệ nào. Chi tiết: {reasons or 'Tệp rỗng hoặc sai định dạng.'}",
        )

    def _run_classroom_pipeline():
        clean_cc = (class_code or "").strip()[:60] or None
        batch_id = db.create_classroom_batch(
            teacher_id=current_user["id"],
            batch_name=batch_name.strip() or "Đợt chấm bài lớp học",
            class_code=clean_cc,
        )

        high_risk = 0
        moderate_risk = 0
        safe_cnt = 0
        bypass_cnt = 0
        prob_sum = 0.0
        analyzed_docs_for_sim: List[Dict[str, Any]] = []

        for doc in valid_docs:
            try:
                doc_ocr_report = (
                    {
                        "ocr_used": True,
                        "source_extension": doc.get("extension", ""),
                        "ocr_pages": int(doc.get("ocr_pages", 0)),
                        "ocr_total_pages": int(doc.get("ocr_total_pages", 0)),
                        "ocr_note": doc.get("ocr_note", ""),
                    }
                    if doc.get("ocr_used")
                    else None
                )
                doc_text = str(doc["text"] or "")[:MAX_INPUT_TEXT_CHARS]
                res = _execute_full_analysis_and_save(
                    clean_text=doc_text,
                    threshold=threshold,
                    title=doc["filename"],
                    filename=doc["filename"],
                    strictness_preset=strictness_preset,
                    filter_quotes=filter_quotes,
                    filter_references=filter_references,
                    current_user=current_user,
                    batch_id=batch_id,
                    student_label=doc["student_label"],
                    ocr_report=doc_ocr_report,
                    class_code=clean_cc,
                )
                analyzed_docs_for_sim.append({
                    "scan_id": res["scan_id"],
                    "filename": doc["filename"],
                    "student_label": doc["student_label"],
                    "text": doc_text,
                })
                r_level = res["risk_level"]
                if r_level == "high":
                    high_risk += 1
                elif r_level == "moderate":
                    moderate_risk += 1
                else:
                    safe_cnt += 1

                if res["bypass_report"]["has_bypass_warning"]:
                    bypass_cnt += 1
                prob_sum += float(res["overall"]["ai_probability"])
            except Exception as e:
                skipped_files.append({"filename": doc["filename"], "reason": f"Lỗi phân tích AI: {str(e)}"})

        processed_count = high_risk + moderate_risk + safe_cnt
        avg_prob = (prob_sum / processed_count) if processed_count > 0 else 0.0

        # Kiểm tra trùng lặp chéo nội bộ lớp học trên CPU (TF-IDF Cosine >= 75%, 0 tốn VRAM)
        similarity_pairs = bp.detect_cross_student_similarity(analyzed_docs_for_sim, threshold=0.75)

        db.finalize_classroom_batch(
            batch_id=batch_id,
            total_files=processed_count,
            high_risk_count=high_risk,
            moderate_risk_count=moderate_risk,
            safe_count=safe_cnt,
            bypass_count=bypass_cnt,
            avg_ai_probability=avg_prob,
            similarity_pairs=similarity_pairs,
        )
        return db.get_classroom_batch_detail(batch_id)

    batch_detail = await run_in_threadpool(_run_classroom_pipeline)
    total_time_ms = round((time.time() - t0) * 1000, 2)

    return {
        "success": True,
        "batch": batch_detail,
        "skipped_files": skipped_files,
        "total_processing_time_ms": total_time_ms,
    }


@app.get("/api/v1/classroom/batches", tags=["Classroom Grading"])
def list_classroom_batches(
    limit: int = Query(30, ge=1, le=100),
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """Lấy danh sách các đợt chấm bài lớp học đã lưu (Cô lập theo Giảng viên chống IDOR; Admin xem tất cả)."""
    owner_id = None if current_user.get("role") == "admin" else current_user["id"]
    batches = db.get_classroom_batches(teacher_id=owner_id, limit=limit)
    return {"total": len(batches), "batches": batches}


@app.get("/api/v1/classroom/batches/{batch_id}", tags=["Classroom Grading"])
def get_classroom_batch(
    batch_id: int,
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """Xem chi tiết một đợt chấm bài lớp học kèm danh sách xếp hạng sinh viên (chống IDOR)."""
    owner_id = None if current_user.get("role") == "admin" else current_user["id"]
    detail = db.get_classroom_batch_detail(batch_id, teacher_id=owner_id)
    if not detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đợt chấm bài này.")
    return detail


@app.delete("/api/v1/classroom/batches/{batch_id}", tags=["Classroom Grading"])
def remove_classroom_batch(
    batch_id: int,
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """Xóa một đợt chấm bài lớp học khỏi CSDL (chống IDOR)."""
    owner_id = None if current_user.get("role") == "admin" else current_user["id"]
    deleted = db.delete_classroom_batch(batch_id, teacher_id=owner_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đợt chấm để xóa.")
    return {"success": True, "deleted_batch_id": batch_id}


@app.get("/api/v1/classroom/batches/{batch_id}/export", tags=["Classroom Grading"])
def export_classroom_batch_grades(
    batch_id: int,
    format: str = Query("xlsx", pattern="^(xlsx|csv)$"),
    current_user: Optional[Dict[str, Any]] = Depends(auth.get_current_user_from_header_or_query),
):
    """
    Xuất Bảng Điểm Kiểm Định Toàn Lớp dạng Excel (.xlsx tô màu rủi ro) hoặc CSV (UTF-8 BOM).
    Yêu cầu quyền Giảng viên (role='teacher' hoặc 'admin').
    """
    if not current_user or current_user.get("role") not in ("teacher", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ tài khoản Giảng viên mới có quyền xuất bảng điểm lớp học!",
        )

    owner_id = None if current_user.get("role") == "admin" else current_user["id"]
    batch_detail = db.get_classroom_batch_detail(batch_id, teacher_id=owner_id)
    if not batch_detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đợt chấm bài này.")

    if format == "csv":
        csv_bytes = bp.generate_batch_csv_bytes(batch_detail)
        fname = f"Bang_Diem_Kiem_Dinh_Lop_{batch_id:04d}.csv"
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename={fname}"},
        )

    xlsx_bytes = bp.generate_batch_excel_bytes(batch_detail)
    fname = f"Bang_Diem_Kiem_Dinh_Lop_{batch_id:04d}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


# ==============================================================================
# 5. CLASSROOM & SUBMISSION DRIVE ENDPOINTS (OPTION A — SINH VIÊN <-> GIẢNG VIÊN)
# ==============================================================================

@app.post("/api/v1/courses", tags=["Classroom Drive"])
def create_course_endpoint(
    req: CreateCourseRequest,
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """Giảng viên tạo lớp học phần mới và tự sinh mã mời tham gia lớp (VD: VT-XXXXX)."""
    try:
        course = cdb.create_course(
            teacher_id=current_user["id"],
            course_code=req.course_code,
            course_name=req.course_name,
            semester=req.semester,
            description=req.description,
        )
        return {"success": True, "course": course}
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))


@app.get("/api/v1/courses", tags=["Classroom Drive"])
def list_courses_endpoint(
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Lấy danh sách lớp học theo vai trò (Giảng viên xem lớp tạo; Sinh viên xem lớp đã tham gia)."""
    courses = cdb.list_courses_for_user(user_id=current_user["id"], role=current_user["role"])
    return {"total": len(courses), "courses": courses}


@app.post("/api/v1/courses/join", tags=["Classroom Drive"])
def join_course_endpoint(
    req: JoinCourseRequest,
    current_user: Dict[str, Any] = Depends(require_role(["student"])),
):
    """Sinh viên nhập mã mời (VD: VT-23D5) để tham gia lớp học phần."""
    try:
        course, already = cdb.join_course_by_code(student_id=current_user["id"], join_code=req.join_code)
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    if not course:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy lớp học với mã mời này. Vui lòng kiểm tra lại với Giảng viên.",
        )
    return {
        "success": True,
        "already_enrolled": already,
        "message": "Bạn đã ở trong lớp học này rồi." if already else f"Đã tham gia lớp {course['course_code']} thành công!",
        "course": course,
    }


@app.get("/api/v1/courses/{course_id}", tags=["Classroom Drive"])
def get_course_detail_endpoint(
    course_id: int,
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Chi tiết lớp học phần, danh sách đợt bài tập và sĩ số (chống IDOR)."""
    detail = cdb.get_course_detail(course_id=course_id, user_id=current_user["id"], role=current_user["role"])
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy lớp học hoặc bạn chưa tham gia lớp này.",
        )
    return detail


@app.delete("/api/v1/courses/{course_id}", tags=["Classroom Drive"])
def delete_course_endpoint(
    course_id: int,
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """Giảng viên xóa lớp học phần kèm toàn bộ thư mục bài nộp vật lý."""
    ok = cdb.delete_course(course_id=course_id, teacher_id=current_user["id"], role=current_user["role"])
    if not ok:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lớp học để xóa.")
    return {"success": True, "deleted_course_id": course_id}


@app.post("/api/v1/courses/{course_id}/assignments", tags=["Classroom Drive"])
def create_assignment_endpoint(
    course_id: int,
    req: CreateAssignmentRequest,
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """Giảng viên mở một Thư mục Đợt nộp bài mới trong lớp học phần."""
    try:
        assign = cdb.create_assignment(
            course_id=course_id,
            teacher_id=current_user["id"],
            title=req.title,
            instructions=req.instructions,
            due_at=req.due_at,
            threshold=req.threshold,
            strictness_preset=req.strictness_preset,
            filter_quotes=req.filter_quotes,
            filter_references=req.filter_references,
            allow_student_see_ai=req.allow_student_see_ai,
            allow_resubmit=req.allow_resubmit,
            role=current_user["role"],
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    if not assign:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy lớp học hoặc bạn không phải Giảng viên phụ trách lớp này.",
        )
    return {"success": True, "assignment": assign}


@app.get("/api/v1/assignments/open-for-submit", tags=["Classroom Drive"])
def list_open_assignments_for_submit_endpoint(
    current_user: Dict[str, Any] = Depends(require_role(["student"])),
):
    """Liệt kê tất cả đợt bài tập đang mở mà sinh viên có thể nộp thẳng từ kết quả Tự kiểm tra."""
    items = cdb.list_open_assignments_for_student(current_user["id"])
    return {"total": len(items), "assignments": items}


@app.get("/api/v1/notifications/summary", tags=["Classroom Drive"])
def get_notifications_summary_endpoint(
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """Tổng hợp số lượng thông báo hành động (badge) và danh sách mục mới nhất cho cả Sinh viên & Giảng viên."""
    return cdb.get_notifications_summary(user_id=current_user["id"], role=current_user["role"])


@app.get("/api/v1/assignments/{assignment_id}", tags=["Classroom Drive"])
def get_assignment_detail_endpoint(
    assignment_id: int,
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """
    Chi tiết Đợt bài tập theo đúng vai trò:
    - Giảng viên: Bảng toàn bộ bài nộp mới nhất, sinh viên chưa nộp, trùng lặp chéo, KPI.
    - Sinh viên: Yêu cầu đề bài, lịch sử các phiên bản đã nộp (v1, v2...), lời phê GV và kết quả (theo cấu hình GV).
    """
    detail = cdb.get_assignment_detail(
        assignment_id=assignment_id,
        user_id=current_user["id"],
        role=current_user["role"],
    )
    if not detail:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy đợt bài tập hoặc bạn không có quyền truy cập.",
        )

    # Gắn mã chứng thực HMAC-SHA256 cho các bài nộp có scan_id (khi được phép xem điểm AI)
    def _attach_audit_codes(items: List[Dict[str, Any]]) -> None:
        for s in items:
            sid = s.get("scan_id")
            ai_p = s.get("ai_probability")
            if sid and ai_p is not None:
                s["audit_code"] = auth.compute_audit_code(
                    scan_id=int(sid),
                    ai_probability=float(ai_p),
                    word_count=int(s.get("word_count") or 0),
                )
            else:
                s["audit_code"] = None

    if "submissions" in detail:
        _attach_audit_codes(detail["submissions"])
    if "my_submissions" in detail:
        _attach_audit_codes(detail["my_submissions"])

    detail["disclaimer"] = bp.ACADEMIC_DISCLAIMER_VI
    return detail


@app.patch("/api/v1/assignments/{assignment_id}", tags=["Classroom Drive"])
def update_assignment_endpoint(
    assignment_id: int,
    req: UpdateAssignmentRequest,
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """Giảng viên cập nhật cấu hình đợt bài tập (đóng/mở đợt nộp, bật/tắt quyền xem điểm AI, hạn nộp)."""
    try:
        updated = cdb.update_assignment(
            assignment_id=assignment_id,
            teacher_id=current_user["id"],
            patch=req.model_dump(exclude_unset=True),
            role=current_user["role"],
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đợt bài tập để cập nhật.")
    return {"success": True, "assignment": updated}


@app.delete("/api/v1/assignments/{assignment_id}", tags=["Classroom Drive"])
def delete_assignment_endpoint(
    assignment_id: int,
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """Giảng viên xóa đợt bài tập kèm thư mục tệp nộp vật lý."""
    ok = cdb.delete_assignment(assignment_id=assignment_id, teacher_id=current_user["id"], role=current_user["role"])
    if not ok:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đợt bài tập để xóa.")
    return {"success": True, "deleted_assignment_id": assignment_id}


@app.post("/api/v1/assignments/{assignment_id}/submit", tags=["Classroom Drive"])
async def submit_assignment_endpoint(
    assignment_id: int,
    file: Optional[UploadFile] = File(default=None),
    text: Optional[str] = Form(default=None),
    title: Optional[str] = Form(default=None),
    source_scan_id: Optional[int] = Form(default=None),
    current_user: Dict[str, Any] = Depends(require_role(["student"])),
):
    """
    Sinh viên nộp bài trực tiếp vào Thư mục Đợt bài tập (hỗ trợ tệp .DOCX/.DOC/.PDF/.TXT/ảnh hoặc dán văn bản):
    - Kiểm tra đã tham gia lớp, đợt bài còn mở và chính sách nộp lại (v1 -> v2...).
    - Lưu nguyên bản tệp gốc vào Hybrid Storage (`backend/storage/submissions/`).
    - Tự động áp cấu hình ngưỡng, lọc học thuật và Từ điển thuật ngữ chuyên ngành của Giảng viên lớp đó.
    - Tự động chạy AI v4 + Anti-Bypass + XAI + cập nhật quét Trùng lặp chéo nội bộ lớp (TF-IDF CPU).
    """
    if detector_instance is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Mô hình AI chưa sẵn sàng.")

    ctx = cdb.get_assignment_context_for_submit(assignment_id)
    if not ctx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đợt bài tập này.")

    if not cdb.is_user_in_course(ctx["course_id"], current_user["id"], "student"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bạn chưa tham gia lớp học phần này nên không thể nộp bài.",
        )

    if ctx["status"] != "open":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Đợt bài tập này đã được Giảng viên đóng, không nhận thêm bài nộp mới.",
        )

    already_submitted = cdb.has_student_submitted_assignment(assignment_id, current_user["id"])
    if already_submitted and not ctx["allow_resubmit"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Đợt bài tập này chỉ cho phép nộp 1 lần duy nhất (Giảng viên đã tắt nộp lại).",
        )

    raw_bytes: bytes = b""
    orig_filename = "bai_nop.txt"
    extracted_text = ""
    ocr_report: Optional[Dict[str, Any]] = None

    if file is not None and (file.filename or "").strip():
        orig_filename = file.filename.strip()
        raw_bytes = await _read_upload_bounded(
            file,
            sm.MAX_SUBMISSION_FILE_BYTES,
            f"Tệp '{orig_filename}' vượt quá giới hạn tối đa {sm.MAX_SUBMISSION_FILE_BYTES // (1024 * 1024)} MB.",
        )
        try:
            meta_extract = await run_in_threadpool(extract_text_with_meta, orig_filename, raw_bytes)
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Không thể đọc nội dung tệp '{orig_filename}': {str(exc)}")
        extracted_text = str(meta_extract.get("text") or "").strip()
        if meta_extract.get("ocr_used"):
            ocr_report = {
                "ocr_used": True,
                "source_extension": meta_extract.get("extension", ""),
                "ocr_pages": int(meta_extract.get("ocr_pages", 0)),
                "ocr_total_pages": int(meta_extract.get("ocr_total_pages", 0)),
                "ocr_note": meta_extract.get("ocr_note", ""),
            }
    elif text is not None and text.strip():
        extracted_text = text.strip()
        safe_stem = sm._sanitize_filename_stem(title or ctx["title"] or "bai_nop", "bai_nop")
        orig_filename = f"{safe_stem}.txt"
        raw_bytes = extracted_text.encode("utf-8")
    elif source_scan_id is not None:
        if cdb.is_scan_ai_hidden_for_student(int(source_scan_id), current_user["id"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Không thể dùng lượt chấm đang ẩn điểm AI làm nguồn nộp bài.",
            )
        src_rec = db.get_scan_by_id(int(source_scan_id), user_id=current_user["id"], role="student")
        if not src_rec or int(src_rec.get("user_id") or 0) != int(current_user["id"]):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy lượt tự kiểm tra hợp lệ của bạn để chuyển nộp bài.",
            )
        extracted_text = str(src_rec.get("full_text") or src_rec.get("text_snippet") or "").strip()
        safe_stem = sm._sanitize_filename_stem(title or src_rec.get("title") or ctx["title"] or "bai_nop", "bai_nop")
        orig_filename = f"{safe_stem}.txt"
        raw_bytes = extracted_text.encode("utf-8")
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vui lòng chọn tệp bài làm (.DOCX, .PDF, .TXT, ảnh), dán nội dung hoặc chọn bài vừa tự kiểm tra để nộp.",
        )

    if len(extracted_text) < 30:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nội dung trích xuất từ bài nộp quá ngắn (cần tối thiểu 30 ký tự có nghĩa).",
        )
    if len(extracted_text) > MAX_INPUT_TEXT_CHARS:
        extracted_text = extracted_text[:MAX_INPUT_TEXT_CHARS]

    # Lưu tệp vật lý gốc vào Hybrid Storage
    try:
        file_meta = sm.save_submission_file(
            course_id=ctx["course_id"],
            assignment_id=assignment_id,
            student_id=current_user["id"],
            original_filename=orig_filename,
            raw_bytes=raw_bytes,
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))

    # Xác định nộp muộn hay đúng hạn
    is_late = False
    due_val = ctx.get("due_at")
    if isinstance(due_val, datetime):
        is_late = datetime.now() > due_val

    acode = (current_user.get("academic_code") or "").strip()
    sname = (current_user.get("full_name") or "Sinh viên").strip()
    student_label = f"{acode} — {sname}" if acode else sname
    scan_title = f"[{ctx['course_code']}] {ctx['title']} — {orig_filename}"[:250]

    def _run_submit_pipeline() -> Dict[str, Any]:
        analysis = _execute_full_analysis_and_save(
            clean_text=extracted_text,
            threshold=ctx["threshold"],
            title=scan_title,
            filename=orig_filename,
            language=None,
            strictness_preset=ctx["strictness_preset"],
            filter_quotes=ctx["filter_quotes"],
            filter_references=ctx["filter_references"],
            current_user=current_user,
            student_label=student_label,
            ocr_report=ocr_report,
            class_code=ctx["course_code"],
            override_whitelist=ctx["teacher_domain_whitelist"],
        )
        created_scan_id = analysis.get("scan_id")
        try:
            sub_rec = cdb.create_submission(
                assignment_id=assignment_id,
                student_id=current_user["id"],
                scan_id=created_scan_id,
                file_meta=file_meta,
                is_late=is_late,
                enforce_student_rules=True,
            )
        except Exception:
            if created_scan_id:
                try:
                    db.delete_scan(int(created_scan_id), role="admin")
                except Exception:
                    pass
            raise

        # Cập nhật tự động cảnh báo trùng lặp chéo nội bộ trong đợt bài (CPU TF-IDF, 0 tốn VRAM)
        try:
            sim_docs = cdb.get_latest_submissions_for_similarity(assignment_id)
            sim_pairs = bp.detect_cross_student_similarity(sim_docs, threshold=0.75)
            cdb.update_assignment_similarity(assignment_id, sim_pairs)
        except Exception:
            pass

        return {"submission": sub_rec, "analysis": analysis}

    try:
        res_pack = await run_in_threadpool(_run_submit_pipeline)
    except ValueError as ve:
        sm.delete_submission_file(file_meta.get("stored_rel_path"))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(ve),
        )
    except Exception as exc:
        sm.delete_submission_file(file_meta.get("stored_rel_path"))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Lỗi phân tích bài nộp: {str(exc)}",
        )

    sub_rec = res_pack["submission"]
    analysis = res_pack["analysis"]
    allow_see = bool(ctx["allow_student_see_ai"])
    safe_sub = dict(sub_rec)
    if not allow_see:
        safe_sub["scan_id"] = None

    resp: Dict[str, Any] = {
        "success": True,
        "message": f"Đã nộp bài phiên bản v{sub_rec['version_number']} thành công!" + (" (Nộp sau hạn)" if is_late else ""),
        "submission": safe_sub,
        "ai_hidden_by_teacher": not allow_see,
        "disclaimer": bp.ACADEMIC_DISCLAIMER_VI,
    }
    if allow_see:
        resp["analysis"] = {
            "scan_id": analysis["scan_id"],
            "audit_code": analysis["audit_code"],
            "ai_probability": analysis["overall"]["ai_probability"],
            "human_probability": analysis["overall"]["human_probability"],
            "verdict": analysis["overall"]["label"],
            "language": analysis["overall"].get("language", "vi"),
            "risk_level": analysis["risk_level"],
            "has_bypass_warning": analysis["bypass_report"]["has_bypass_warning"],
            "word_count": len(extracted_text.split()),
            "total_processing_time_ms": analysis["total_processing_time_ms"],
        }
    return resp


@app.get("/api/v1/submissions/{submission_id}/download", tags=["Classroom Drive"])
def download_submission_original_file(
    submission_id: int,
    current_user: Dict[str, Any] = Depends(auth.get_required_user_from_header_or_query),
):
    """Tải về nguyên bản tệp bài nộp (.DOCX/.PDF/.TXT/Ảnh) của sinh viên (chống IDOR)."""
    sub = cdb.get_submission_with_access(
        submission_id=submission_id,
        user_id=current_user["id"],
        role=current_user["role"],
    )
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy bài nộp hoặc bạn không có quyền tải tệp này.",
        )
    try:
        raw_bytes, _ = sm.read_submission_file(sub["stored_rel_path"])
    except FileNotFoundError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tệp gốc không còn tồn tại trên máy chủ.")
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))

    orig_name = sub["original_filename"] or f"submission_{submission_id}.bin"
    ascii_fallback = sm._sanitize_filename_stem(orig_name, f"submission_{submission_id}") + (os.path.splitext(orig_name)[1] or "")
    encoded_utf8 = quote(orig_name, safe="")
    return Response(
        content=raw_bytes,
        media_type=sub.get("mime_type") or "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{encoded_utf8}",
        },
    )


@app.get("/api/v1/submissions/{submission_id}/diff-previous", tags=["Classroom Drive"])
def diff_submission_with_previous(
    submission_id: int,
    current_user: Dict[str, Any] = Depends(auth.get_current_user),
):
    """So sánh tự động bài nộp phiên bản hiện tại (v_n) với phiên bản ngay trước đó (v_{n-1}) của cùng sinh viên."""
    role = current_user["role"]
    sub = cdb.get_submission_with_access(
        submission_id=submission_id,
        user_id=current_user["id"],
        role=role,
    )
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy bài nộp hoặc bạn không có quyền xem.",
        )
    if role == "student" and not sub["allow_student_see_ai"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Giảng viên đang tắt quyền xem đối chiếu điểm AI cho đợt bài này.",
        )

    prev = cdb.get_previous_submission(submission_id)
    if not prev:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Bài nộp này là phiên bản đầu tiên (v1), chưa có phiên bản trước để đối chiếu.",
        )

    cur_scan = db.get_scan_by_id(sub["scan_id"], user_id=current_user["id"], role=role) if sub.get("scan_id") else None
    prev_scan = db.get_scan_by_id(prev["scan_id"], user_id=current_user["id"], role=role) if prev.get("scan_id") else None
    if not cur_scan or not prev_scan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Thiếu dữ liệu phân tích cấp câu để đối chiếu hai phiên bản.",
        )

    old_sents = (prev_scan.get("details") or {}).get("sentences") or []
    new_sents = (cur_scan.get("details") or {}).get("sentences") or []
    comparison = tfx.compare_document_versions(
        old_sentences=old_sents,
        new_sentences=new_sents,
        old_ai_prob=float(prev_scan.get("ai_probability") or 0.0),
        new_ai_prob=float(cur_scan.get("ai_probability") or 0.0),
        old_word_count=int(prev_scan.get("word_count") or 0),
        new_word_count=int(cur_scan.get("word_count") or 0),
        threshold=0.5,
    )
    return {
        "success": True,
        "student_name": sub["student_name"],
        "student_code": sub["student_code"],
        "old_version": {
            "submission_id": prev["id"],
            "scan_id": prev["scan_id"],
            "version_number": prev["version_number"],
            "filename": prev["original_filename"],
            "submitted_at": prev["submitted_at"],
            "ai_probability": float(prev_scan.get("ai_probability") or 0.0),
            "word_count": int(prev_scan.get("word_count") or 0),
        },
        "new_version": {
            "submission_id": sub["id"],
            "scan_id": sub["scan_id"],
            "version_number": sub["version_number"],
            "filename": sub["original_filename"],
            "submitted_at": sub["submitted_at"],
            "ai_probability": float(cur_scan.get("ai_probability") or 0.0),
            "word_count": int(cur_scan.get("word_count") or 0),
        },
        "comparison": comparison,
    }


@app.patch("/api/v1/submissions/{submission_id}/review", tags=["Classroom Drive"])
def review_submission_endpoint(
    submission_id: int,
    req: ReviewSubmissionRequest,
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """Giảng viên phê duyệt, ghi điểm & lời phê cho bài nộp -> tự động đồng bộ sang Biên bản PDF QR."""
    org_parts = [p for p in [current_user.get("department_name"), current_user.get("school_name")] if p]
    reviewer_org = " — ".join(org_parts)
    try:
        updated = cdb.review_submission(
            submission_id=submission_id,
            teacher_id=current_user["id"],
            reviewer_name=current_user.get("full_name") or "Giảng viên",
            reviewer_org=reviewer_org,
            submission_status=req.submission_status,
            teacher_grade=req.teacher_grade,
            teacher_feedback=req.teacher_feedback,
            role=current_user["role"],
        )
    except ValueError as ve:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(ve))
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy bài nộp hoặc bạn không phải Giảng viên phụ trách lớp này.",
        )
    return {
        "success": True,
        "message": "Đã lưu phê duyệt & lời phê (tự động đồng bộ vào Biên bản PDF QR)!",
        "review": updated,
    }


@app.get("/api/v1/assignments/{assignment_id}/export", tags=["Classroom Drive"])
def export_assignment_endpoint(
    assignment_id: int,
    format: str = Query("xlsx", pattern="^(xlsx|csv|zip)$"),
    current_user: Optional[Dict[str, Any]] = Depends(auth.get_current_user_from_header_or_query),
):
    """
    Xuất dữ liệu Đợt nộp bài trực tuyến (dành riêng cho Giảng viên):
    - `format=xlsx`: Bảng điểm Excel 4 sheet (Bài nộp + Chưa nộp + Trùng lặp chéo + Tổng quan).
    - `format=csv`: Bảng điểm CSV chuẩn UTF-8 BOM.
    - `format=zip`: Nén toàn bộ tệp gốc mới nhất của sinh viên trong đợt thành 1 file .ZIP.
    """
    if not current_user or current_user.get("role") not in ("teacher", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ tài khoản Giảng viên mới có quyền xuất bảng điểm hoặc tải tệp bài nộp của lớp!",
        )
    detail = cdb.get_assignment_detail(
        assignment_id=assignment_id,
        user_id=current_user["id"],
        role=current_user["role"],
    )
    if not detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đợt bài tập này.")

    safe_code = sm._sanitize_filename_stem(detail.get("course_code") or f"Lop{assignment_id}", "Lop")
    if format == "zip":
        zip_bytes = sm.build_assignment_submissions_zip(detail.get("submissions") or [])
        fname = f"BaiNop_{safe_code}_Dot{assignment_id:03d}.zip"
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename={fname}"},
        )
    if format == "csv":
        csv_bytes = bp.generate_assignment_csv_bytes(detail)
        fname = f"BangDiem_{safe_code}_Dot{assignment_id:03d}.csv"
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename={fname}"},
        )
    xlsx_bytes = bp.generate_assignment_excel_bytes(detail)
    fname = f"BangDiem_{safe_code}_Dot{assignment_id:03d}.xlsx"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


@app.post("/api/v1/assignments/{assignment_id}/import-zip", tags=["Classroom Drive"])
async def import_zip_into_assignment_endpoint(
    assignment_id: int,
    files: List[UploadFile] = File(...),
    current_user: Dict[str, Any] = Depends(require_role(["teacher", "admin"])),
):
    """
    Hợp nhất Chấm lô .ZIP vào Kho Nộp Bài Trực Tuyến (Classroom Drive):
    - Giảng viên tải lên 1 tệp .ZIP (hoặc nhiều tệp bài nộp từ Moodle/USB/Email).
    - Tự động khớp MSSV/họ tên sinh viên (hoặc tạo hồ sơ sinh viên nhập khẩu & ghi danh vào lớp),
      lưu tệp gốc vào storage_manager, chạy AI Hybrid v4 + Anti-Bypass + XAI theo đúng cấu hình đợt nộp,
      tạo phiên bản bài nộp trong assignment_submissions và quét trùng lặp chéo >= 75%.
    """
    if detector_instance is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Mô hình AI chưa sẵn sàng.",
        )

    ctx = cdb.get_assignment_context_for_submit(assignment_id)
    if not ctx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy đợt bài tập này.")
    if current_user["role"] != "admin" and int(ctx["teacher_id"]) != int(current_user["id"]):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ giảng viên phụ trách lớp học phần này mới được nhập tệp .ZIP vào đợt nộp.",
        )

    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vui lòng chọn ít nhất 1 tệp .ZIP hoặc tệp bài làm của sinh viên.",
        )
    if len(files) > bp.MAX_BATCH_FILES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Vượt quá giới hạn tối đa {bp.MAX_BATCH_FILES} tệp trong một lần nhập.",
        )

    uploaded_items = []
    total_uploaded_bytes = 0
    try:
        for f in files:
            fname = f.filename or "untitled.txt"
            max_allowed = MAX_BATCH_ZIP_BYTES if fname.lower().endswith(".zip") else MAX_UPLOAD_SIZE_BYTES
            content = await _read_upload_bounded(
                f,
                max_allowed,
                f"Tệp '{fname}' vượt quá giới hạn dung lượng cho phép ({max_allowed // (1024 * 1024)} MB).",
            )
            total_uploaded_bytes += len(content)
            if total_uploaded_bytes > MAX_BATCH_ZIP_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"Tổng dung lượng tải lên vượt quá giới hạn {MAX_BATCH_ZIP_BYTES // (1024 * 1024)} MB.",
                )
            uploaded_items.append((fname, content))
    finally:
        for f in files:
            try:
                await f.close()
            except Exception:
                pass

    valid_docs, skipped_files = await run_in_threadpool(
        bp.extract_files_from_uploads, uploaded_items, True
    )
    if not valid_docs:
        reasons = "; ".join(f"{s['filename']}: {s['reason']}" for s in skipped_files[:5])
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Không trích xuất được bài nộp hợp lệ nào từ gói tải lên. Chi tiết: {reasons or 'Tệp rỗng hoặc sai định dạng.'}",
        )

    due_val = ctx.get("due_at")
    is_late = bool(due_val and datetime.now() > due_val)

    def _run_import_pipeline():
        imported_items: List[Dict[str, Any]] = []
        for doc in valid_docs:
            saved_rel_path = None
            saved_scan_id = None
            try:
                student_user = cdb.resolve_or_create_student_for_import(
                    course_id=ctx["course_id"],
                    student_label=doc.get("student_label") or "",
                    filename=doc.get("filename") or "",
                )
                ext = str(doc.get("extension") or "").lower()
                doc_text = str(doc.get("text") or "")[:MAX_INPUT_TEXT_CHARS]
                raw_bytes = doc.get("raw_bytes") or doc_text.encode("utf-8")
                file_meta = sm.save_submission_file(
                    course_id=ctx["course_id"],
                    assignment_id=assignment_id,
                    student_id=student_user["id"],
                    original_filename=doc["filename"],
                    raw_bytes=raw_bytes,
                )
                saved_rel_path = file_meta.get("stored_rel_path")
                doc_ocr_report = (
                    {
                        "ocr_used": True,
                        "source_extension": ext,
                        "ocr_pages": int(doc.get("ocr_pages", 0)),
                        "ocr_total_pages": int(doc.get("ocr_total_pages", 0)),
                        "ocr_note": doc.get("ocr_note", ""),
                    }
                    if doc.get("ocr_used")
                    else None
                )
                analysis = _execute_full_analysis_and_save(
                    clean_text=doc_text,
                    threshold=ctx["threshold"],
                    title=f"[{ctx['course_code']}] {ctx['title']} — {doc['filename']}"[:250],
                    filename=doc["filename"],
                    strictness_preset=ctx["strictness_preset"],
                    filter_quotes=ctx["filter_quotes"],
                    filter_references=ctx["filter_references"],
                    current_user=student_user,
                    student_label=student_user["full_name"],
                    ocr_report=doc_ocr_report,
                    class_code=ctx["course_code"],
                    override_whitelist=ctx.get("teacher_domain_whitelist") or [],
                )
                saved_scan_id = analysis.get("scan_id")
                sub_rec = cdb.create_submission(
                    assignment_id=assignment_id,
                    student_id=student_user["id"],
                    scan_id=saved_scan_id,
                    file_meta=file_meta,
                    is_late=is_late,
                    enforce_student_rules=False,
                )
                imported_items.append({
                    "submission_id": sub_rec["id"],
                    "scan_id": saved_scan_id,
                    "student_id": student_user["id"],
                    "student_name": student_user["full_name"],
                    "student_email": student_user["email"],
                    "filename": doc["filename"],
                    "version_number": sub_rec["version_number"],
                })
            except Exception as e:
                if saved_rel_path:
                    sm.delete_submission_file(saved_rel_path)
                if saved_scan_id:
                    try:
                        db.delete_scan(int(saved_scan_id), role="admin")
                    except Exception:
                        pass
                skipped_files.append({"filename": doc.get("filename", "unknown"), "reason": f"Lỗi nhập bài: {str(e)}"})

        # Cập nhật đối chiếu trùng lặp chéo nội bộ toàn đợt nộp (>= 75%)
        try:
            docs_for_sim = cdb.get_latest_submissions_for_similarity(assignment_id)
            sim_pairs = bp.detect_cross_student_similarity(docs_for_sim, threshold=0.75)
            cdb.update_assignment_similarity(assignment_id, sim_pairs)
        except Exception:
            pass

        updated_detail = cdb.get_assignment_detail(
            assignment_id=assignment_id,
            user_id=current_user["id"],
            role=current_user["role"],
        )
        return {
            "imported_items": imported_items,
            "assignment": updated_detail,
        }

    result_pack = await run_in_threadpool(_run_import_pipeline)
    imported_items = result_pack["imported_items"]
    return {
        "success": True,
        "message": f"Đã nhập và chấm thành công {len(imported_items)} bài nộp vào đợt '{ctx['title']}'!",
        "imported_count": len(imported_items),
        "imported_items": imported_items,
        "skipped_files": skipped_files,
        "assignment": result_pack["assignment"],
        "disclaimer": bp.ACADEMIC_DISCLAIMER_VI,
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "0.0.0.0")
    print(f"\n[*] Đang khởi chạy Uvicorn Server tại http://{host}:{port} ...")
    uvicorn.run("api:app", host=host, port=port, reload=False)
