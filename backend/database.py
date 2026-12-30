"""
Module Quản lý Cơ sở Dữ liệu Microsoft SQL Server (Database: VeriTextAI)
Đồ án Chuyên ngành Kỹ thuật Phần mềm: Hệ thống Phát hiện Văn bản do LLM sinh (Ensemble PLMs)
Hỗ trợ:
- Xác thực người dùng, phân quyền Giảng viên & Sinh viên (Role-based access).
- Lưu trữ lịch sử thẩm định chi tiết theo từng người dùng (User-specific audit logs).
- Quản lý các lô chấm bài tập hàng loạt của lớp học (Classroom batches).
"""

import os
import re
import hmac
import hashlib
import secrets
import sys
import json
from datetime import datetime
from typing import Dict, Any, List, Optional
from contextlib import contextmanager
import pyodbc
import bcrypt
import text_forensics as tfx

try:
    from dotenv import load_dotenv
    _DB_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    load_dotenv(os.path.join(_DB_BASE_DIR, "..", ".env"))
    load_dotenv(os.path.join(_DB_BASE_DIR, ".env"))
except Exception:
    pass

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")

# Đảm bảo in tiếng Việt UTF-8 chuẩn trên Windows Console
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ODBC_DRIVERS = [
    "ODBC Driver 17 for SQL Server",
    "ODBC Driver 18 for SQL Server",
    "SQL Server",
]

def get_connection_string() -> str:
    """Tự động phát hiện driver ODBC khả dụng và tạo connection string."""
    available_drivers = pyodbc.drivers()
    selected_driver = "ODBC Driver 17 for SQL Server"
    for d in ODBC_DRIVERS:
        if d in available_drivers:
            selected_driver = d
            break

    server = os.environ.get("DB_SERVER", "localhost")
    database = os.environ.get("DB_NAME", "VeriTextAI")
    trust_cert = ";TrustServerCertificate=yes" if "18" in selected_driver else ""
    return f"DRIVER={{{selected_driver}}};SERVER={server};DATABASE={database};Trusted_Connection=yes{trust_cert};"

DB_CONNECTION_STRING = get_connection_string()
_db_initialized = False


@contextmanager
def get_connection():
    """Khởi tạo kết nối tới Microsoft SQL Server và tự động đóng khi hoàn tất."""
    conn = pyodbc.connect(DB_CONNECTION_STRING, autocommit=False, timeout=15)
    try:
        yield conn
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        raise e
    finally:
        conn.close()


def init_db(force: bool = False):
    """Khởi tạo cấu trúc bảng CSDL và nâng cấp schema an toàn trong VeriTextAI."""
    global _db_initialized
    if _db_initialized and not force:
        return

    with get_connection() as conn:
        cursor = conn.cursor()

        # 1. Bảng Người dùng (users)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='users' AND xtype='U')
            BEGIN
                CREATE TABLE users (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    email NVARCHAR(255) NOT NULL UNIQUE,
                    password_hash NVARCHAR(255) NOT NULL,
                    full_name NVARCHAR(255) NOT NULL,
                    role NVARCHAR(50) NOT NULL DEFAULT 'student',
                    auth_provider NVARCHAR(30) NOT NULL DEFAULT 'local',
                    google_id NVARCHAR(255) NULL,
                    avatar_url NVARCHAR(500) NULL,
                    is_active BIT NOT NULL DEFAULT 1,
                    last_login DATETIME2 NULL,
                    created_at DATETIME2 DEFAULT GETDATE()
                );
            END;
        """)

        # Bổ sung các cột Google OAuth & Hồ sơ học thuật (Trường, Khoa, Mã số, Lớp, Lớp quản lý, Preset)
        for col_name, col_def in [
            ("auth_provider", "NVARCHAR(30) NOT NULL DEFAULT 'local'"),
            ("google_id", "NVARCHAR(255) NULL"),
            ("avatar_url", "NVARCHAR(MAX) NULL"),
            ("last_login", "DATETIME2 NULL"),
            ("school_name", "NVARCHAR(255) NULL"),
            ("department_name", "NVARCHAR(255) NULL"),
            ("academic_code", "NVARCHAR(60) NULL"),
            ("class_name", "NVARCHAR(120) NULL"),
            ("managed_classes", "NVARCHAR(MAX) NULL"),
            ("default_preset", "NVARCHAR(30) NULL"),
            ("preferences", "NVARCHAR(MAX) NULL"),
        ]:
            cursor.execute(f"""
                IF COL_LENGTH('users', '{col_name}') IS NULL
                BEGIN
                    ALTER TABLE users ADD {col_name} {col_def};
                END;
            """)

        # Mở rộng avatar_url sang NVARCHAR(MAX) để hỗ trợ lưu ảnh đại diện nén trực tiếp (Data URL)
        cursor.execute("""
            IF COL_LENGTH('users', 'avatar_url') IS NOT NULL AND COL_LENGTH('users', 'avatar_url') <> -1
            BEGIN
                ALTER TABLE users ALTER COLUMN avatar_url NVARCHAR(MAX) NULL;
            END;
        """)

        # 2. Bảng Lịch sử thẩm định (detection_history)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='detection_history' AND xtype='U')
            BEGIN
                CREATE TABLE detection_history (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    user_id INT NULL FOREIGN KEY REFERENCES users(id) ON DELETE SET NULL,
                    title NVARCHAR(255) NULL,
                    text_snippet NVARCHAR(MAX) NOT NULL,
                    full_text NVARCHAR(MAX) NULL,
                    language NVARCHAR(10) NOT NULL DEFAULT 'en',
                    label NVARCHAR(50) NOT NULL,
                    ai_probability FLOAT NOT NULL,
                    human_probability FLOAT NOT NULL,
                    confidence NVARCHAR(50) NOT NULL,
                    word_count INT NOT NULL,
                    char_count INT NOT NULL,
                    sentence_count INT NOT NULL,
                    model_breakdown NVARCHAR(MAX) NULL,
                    sentences_data NVARCHAR(MAX) NULL,
                    perplexity_score FLOAT NULL,
                    burstiness_score FLOAT NULL,
                    has_bypass_warning BIT NOT NULL DEFAULT 0,
                    bypass_details NVARCHAR(MAX) NULL,
                    inference_time_ms FLOAT NOT NULL,
                    created_at DATETIME2 DEFAULT GETDATE()
                );
            END;
        """)

        # Bổ sung các cột nâng cấp (full_text, authorship_tier, xai_metrics) và index nếu bảng đã tạo từ trước
        for col_name, col_def in [
            ("full_text", "NVARCHAR(MAX) NULL"),
            ("authorship_tier", "NVARCHAR(60) NULL"),
            ("xai_metrics", "NVARCHAR(MAX) NULL"),
        ]:
            cursor.execute(f"""
                IF COL_LENGTH('detection_history', '{col_name}') IS NULL
                BEGIN
                    ALTER TABLE detection_history ADD {col_name} {col_def};
                END;
            """)
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_detection_history_user_id' AND object_id = OBJECT_ID('detection_history'))
            BEGIN
                CREATE INDEX IX_detection_history_user_id ON detection_history(user_id);
            END;
        """)

        # 3. Bảng Lô bài tập lớp học (classroom_batches)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='classroom_batches' AND xtype='U')
            BEGIN
                CREATE TABLE classroom_batches (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    teacher_id INT NOT NULL FOREIGN KEY REFERENCES users(id) ON DELETE CASCADE,
                    batch_name NVARCHAR(255) NOT NULL,
                    total_files INT NOT NULL DEFAULT 0,
                    high_risk_count INT NOT NULL DEFAULT 0,
                    moderate_risk_count INT NOT NULL DEFAULT 0,
                    safe_count INT NOT NULL DEFAULT 0,
                    bypass_count INT NOT NULL DEFAULT 0,
                    avg_ai_probability FLOAT NOT NULL DEFAULT 0.0,
                    created_at DATETIME2 DEFAULT GETDATE()
                );
            END;
        """)

        # Nâng cấp schema classroom_batches & liên kết batch_id từ detection_history
        for col_name, col_def in [
            ("bypass_count", "INT NOT NULL DEFAULT 0"),
            ("avg_ai_probability", "FLOAT NOT NULL DEFAULT 0.0"),
            ("class_code", "NVARCHAR(60) NULL"),
            ("similarity_report", "NVARCHAR(MAX) NULL"),
        ]:
            cursor.execute(f"""
                IF COL_LENGTH('classroom_batches', '{col_name}') IS NULL
                BEGIN
                    ALTER TABLE classroom_batches ADD {col_name} {col_def};
                END;
            """)

        for col_name, col_def in [
            ("batch_id", "INT NULL"),
            ("student_label", "NVARCHAR(255) NULL"),
            ("risk_level", "NVARCHAR(20) NULL"),
            ("class_code", "NVARCHAR(60) NULL"),
            ("review_status", "NVARCHAR(30) NULL"),
            ("teacher_note", "NVARCHAR(MAX) NULL"),
            ("reviewed_by", "NVARCHAR(255) NULL"),
            ("reviewed_by_org", "NVARCHAR(255) NULL"),
            ("reviewed_at", "DATETIME2 NULL"),
            ("is_pinned", "BIT NOT NULL DEFAULT 0"),
        ]:
            cursor.execute(f"""
                IF COL_LENGTH('detection_history', '{col_name}') IS NULL
                BEGIN
                    ALTER TABLE detection_history ADD {col_name} {col_def};
                END;
            """)

        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_detection_history_batch_id' AND object_id = OBJECT_ID('detection_history'))
            BEGIN
                CREATE INDEX IX_detection_history_batch_id ON detection_history(batch_id);
            END;
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_detection_history_class_code' AND object_id = OBJECT_ID('detection_history'))
            BEGIN
                CREATE INDEX IX_detection_history_class_code ON detection_history(class_code, id DESC);
            END;
        """)
        conn.commit()

    # Nạp 2 tài khoản mẫu nếu chưa có (chỉ check email, không chạy bcrypt lặp lại)
        # Mở rộng cột confidence lên NVARCHAR(100) (tránh lỗi 2628 khi chuỗi nhãn dài) và tạo Index lịch sử theo user
        cursor.execute("""
            IF EXISTS (
                SELECT 1 FROM sys.columns
                WHERE object_id = OBJECT_ID(N'detection_history') AND name = 'confidence' AND max_length < 200
            )
            BEGIN
                ALTER TABLE detection_history ALTER COLUMN confidence NVARCHAR(100) NULL;
            END
        """)
        cursor.execute("""
            IF NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_detection_history_user_id_desc' AND object_id = OBJECT_ID(N'detection_history')
            )
            BEGIN
                CREATE INDEX IX_detection_history_user_id_desc ON detection_history(user_id, id DESC);
            END
        """)

        # 5. Bảng Mã OTP khôi phục mật khẩu (password_reset_otps)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='password_reset_otps' AND xtype='U')
            BEGIN
                CREATE TABLE password_reset_otps (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    user_id INT NOT NULL FOREIGN KEY REFERENCES users(id) ON DELETE CASCADE,
                    email NVARCHAR(255) NOT NULL,
                    otp_hash NVARCHAR(64) NOT NULL,
                    attempts INT NOT NULL DEFAULT 0,
                    is_used BIT NOT NULL DEFAULT 0,
                    expires_at DATETIME2 NOT NULL,
                    created_at DATETIME2 NOT NULL DEFAULT GETDATE()
                );
            END;
        """)
        cursor.execute("""
            IF NOT EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'IX_password_reset_otps_email' AND object_id = OBJECT_ID(N'password_reset_otps')
            )
            BEGIN
                CREATE INDEX IX_password_reset_otps_email ON password_reset_otps(email, id DESC);
            END
        """)

        # 6. Bảng Lớp học phần (courses — Classroom Drive)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='courses' AND xtype='U')
            BEGIN
                CREATE TABLE courses (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    teacher_id INT NOT NULL FOREIGN KEY REFERENCES users(id),
                    course_code NVARCHAR(60) NOT NULL,
                    course_name NVARCHAR(255) NOT NULL,
                    semester NVARCHAR(60) NOT NULL DEFAULT N'HK1 2026-2027',
                    join_code NVARCHAR(20) NOT NULL UNIQUE,
                    description NVARCHAR(MAX) NULL,
                    is_archived BIT NOT NULL DEFAULT 0,
                    created_at DATETIME2 NOT NULL DEFAULT GETDATE()
                );
            END;
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_courses_teacher_id' AND object_id = OBJECT_ID(N'courses'))
            BEGIN
                CREATE INDEX IX_courses_teacher_id ON courses(teacher_id, id DESC);
            END
        """)

        # 7. Bảng Ghi danh sinh viên vào lớp (course_enrollments)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='course_enrollments' AND xtype='U')
            BEGIN
                CREATE TABLE course_enrollments (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    course_id INT NOT NULL FOREIGN KEY REFERENCES courses(id) ON DELETE CASCADE,
                    student_id INT NOT NULL FOREIGN KEY REFERENCES users(id),
                    enrolled_at DATETIME2 NOT NULL DEFAULT GETDATE(),
                    CONSTRAINT UQ_course_enrollments_pair UNIQUE (course_id, student_id)
                );
            END;
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_course_enrollments_student' AND object_id = OBJECT_ID(N'course_enrollments'))
            BEGIN
                CREATE INDEX IX_course_enrollments_student ON course_enrollments(student_id, course_id);
            END
        """)

        # 8. Bảng Đợt bài tập / Thư mục thu bài (assignments)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='assignments' AND xtype='U')
            BEGIN
                CREATE TABLE assignments (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    course_id INT NOT NULL FOREIGN KEY REFERENCES courses(id) ON DELETE CASCADE,
                    teacher_id INT NOT NULL FOREIGN KEY REFERENCES users(id),
                    title NVARCHAR(255) NOT NULL,
                    instructions NVARCHAR(MAX) NULL,
                    due_at DATETIME2 NULL,
                    threshold FLOAT NOT NULL DEFAULT 0.5,
                    strictness_preset NVARCHAR(30) NOT NULL DEFAULT 'balanced',
                    filter_quotes BIT NOT NULL DEFAULT 0,
                    filter_references BIT NOT NULL DEFAULT 1,
                    allow_student_see_ai BIT NOT NULL DEFAULT 1,
                    allow_resubmit BIT NOT NULL DEFAULT 1,
                    similarity_report NVARCHAR(MAX) NULL,
                    status NVARCHAR(20) NOT NULL DEFAULT 'open',
                    created_at DATETIME2 NOT NULL DEFAULT GETDATE()
                );
            END;
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_assignments_course_id' AND object_id = OBJECT_ID(N'assignments'))
            BEGIN
                CREATE INDEX IX_assignments_course_id ON assignments(course_id, id DESC);
            END
        """)

        # 9. Bảng Kho bài nộp đa phiên bản của sinh viên (assignment_submissions)
        cursor.execute("""
            IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='assignment_submissions' AND xtype='U')
            BEGIN
                CREATE TABLE assignment_submissions (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    assignment_id INT NOT NULL FOREIGN KEY REFERENCES assignments(id) ON DELETE CASCADE,
                    student_id INT NOT NULL FOREIGN KEY REFERENCES users(id),
                    scan_id INT NULL FOREIGN KEY REFERENCES detection_history(id) ON DELETE SET NULL,
                    version_number INT NOT NULL DEFAULT 1,
                    original_filename NVARCHAR(255) NOT NULL,
                    stored_rel_path NVARCHAR(500) NOT NULL,
                    file_size_bytes BIGINT NOT NULL DEFAULT 0,
                    file_sha256 NVARCHAR(64) NOT NULL DEFAULT '',
                    mime_type NVARCHAR(120) NOT NULL DEFAULT 'application/octet-stream',
                    is_late BIT NOT NULL DEFAULT 0,
                    submission_status NVARCHAR(30) NOT NULL DEFAULT 'submitted',
                    teacher_grade NVARCHAR(30) NULL,
                    teacher_feedback NVARCHAR(MAX) NULL,
                    reviewed_by NVARCHAR(255) NULL,
                    reviewed_at DATETIME2 NULL,
                    is_latest BIT NOT NULL DEFAULT 1,
                    submitted_at DATETIME2 NOT NULL DEFAULT GETDATE()
                );
            END;
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_submissions_assign_student' AND object_id = OBJECT_ID(N'assignment_submissions'))
            BEGIN
                CREATE INDEX IX_submissions_assign_student ON assignment_submissions(assignment_id, student_id, version_number DESC);
            END
        """)
        # Bổ sung 5 chỉ mục truy vấn nóng (Hot-Path SQL Indexes) cho Google OAuth, Chấm lô, Thông báo & Chống rò rỉ ẩn AI
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_users_google_id' AND object_id = OBJECT_ID(N'users'))
            BEGIN
                CREATE INDEX IX_users_google_id ON users(google_id) WHERE google_id IS NOT NULL;
            END
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_classroom_batches_teacher' AND object_id = OBJECT_ID(N'classroom_batches'))
            BEGIN
                CREATE INDEX IX_classroom_batches_teacher ON classroom_batches(teacher_id, id DESC);
            END
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_assignments_teacher_status' AND object_id = OBJECT_ID(N'assignments'))
            BEGIN
                CREATE INDEX IX_assignments_teacher_status ON assignments(teacher_id, status, id DESC);
            END
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_submissions_assign_latest_status' AND object_id = OBJECT_ID(N'assignment_submissions'))
            BEGIN
                CREATE INDEX IX_submissions_assign_latest_status ON assignment_submissions(assignment_id, is_latest, submission_status);
            END
        """)
        cursor.execute("""
            IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_submissions_scan_id' AND object_id = OBJECT_ID(N'assignment_submissions'))
            BEGIN
                CREATE INDEX IX_submissions_scan_id ON assignment_submissions(scan_id) WHERE scan_id IS NOT NULL;
            END
        """)
        conn.commit()

    seed_sample_users()
    try:
        import classroom_db
        classroom_db.seed_sample_classroom()
    except Exception:
        pass
    _db_initialized = True


def _parse_managed_classes(raw_val: Any) -> List[Dict[str, Any]]:
    """Giải mã danh sách lớp học (managed_classes) an toàn từ JSON string hoặc list."""
    if not raw_val:
        return []
    parsed = raw_val
    if isinstance(raw_val, str):
        try:
            parsed = json.loads(raw_val)
        except Exception:
            return []
    if not isinstance(parsed, list):
        return []
    cleaned: List[Dict[str, Any]] = []
    for item in parsed[:20]:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code", "")).strip()[:40]
        name = str(item.get("name", "")).strip()[:120]
        if not code and not name:
            continue
        semester = str(item.get("semester", "HK1 2026-2027")).strip()[:50]
        try:
            student_count = max(0, min(999, int(item.get("student_count", 0) or 0)))
        except Exception:
            student_count = 0
        preset = tfx.normalize_preset(item.get("preset"), default="balanced")
        cleaned.append({
            "code": code or "LOP",
            "name": name or code,
            "semester": semester,
            "student_count": student_count,
            "preset": preset,
        })
    return cleaned


DEFAULT_QUICK_COMMENTS: List[str] = [
    "Bài làm đạt yêu cầu học thuật, lập luận rõ ràng và văn phong tự nhiên.",
    "Đề nghị tự viết lại các đoạn được đánh dấu đỏ bằng diễn đạt cá nhân kèm dẫn chứng cụ thể.",
    "Mời sinh viên trao đổi trực tiếp với giảng viên để giải trình quy trình thực hiện và nguồn tài liệu.",
    "Cần bổ sung trích dẫn nguồn chuẩn xác và kiểm tra lại mục Tài liệu tham khảo.",
]

VALID_REVIEW_STATUSES = {"approved", "revise", "interview", ""}


def _parse_user_preferences(raw_val: Any, default_preset: Optional[str] = "balanced") -> Dict[str, Any]:
    """Chuẩn hóa đối tượng cấu hình cá nhân hoá (preferences) từ JSON lưu trong SQL Server."""
    fallback_thresh = tfx.get_preset_threshold(default_preset, 0.50)

    defaults: Dict[str, Any] = {
        "default_threshold": fallback_thresh,
        "default_filter_quotes": False,
        "default_filter_references": False,
        "default_language": "auto",
        "domain_whitelist": [],
        "theme": "system",
        "reading_font_size": "standard",
        "default_result_view": "sentences",
        "quick_comment_templates": list(DEFAULT_QUICK_COMMENTS),
    }

    parsed: Dict[str, Any] = {}
    if isinstance(raw_val, dict):
        parsed = raw_val
    elif isinstance(raw_val, str) and raw_val.strip():
        try:
            loaded = json.loads(raw_val)
            if isinstance(loaded, dict):
                parsed = loaded
        except Exception:
            parsed = {}

    # 1. Ngưỡng mặc định (0.05 .. 0.95)
    try:
        t_val = float(parsed.get("default_threshold", defaults["default_threshold"]))
        if t_val > 1.0:
            t_val = t_val / 100.0
        t_val = round(max(0.05, min(0.95, t_val)), 2)
    except Exception:
        t_val = defaults["default_threshold"]

    # 2. Ngôn ngữ, giao diện, cỡ chữ, chế độ xem
    lang = str(parsed.get("default_language", "auto")).strip().lower()
    if lang not in ("auto", "vi", "en"):
        lang = "auto"

    theme = str(parsed.get("theme", "system")).strip().lower()
    if theme not in ("system", "dark", "light"):
        theme = "system"

    font_size = str(parsed.get("reading_font_size", "standard")).strip().lower()
    if font_size not in ("standard", "large"):
        font_size = "standard"

    result_view = str(parsed.get("default_result_view", "sentences")).strip().lower()
    if result_view not in ("sentences", "summary"):
        result_view = "sentences"

    # 3. Từ điển thuật ngữ chuyên ngành miễn trừ (tối đa 60 cụm từ)
    raw_wl = parsed.get("domain_whitelist", [])
    if isinstance(raw_wl, str):
        raw_wl = [p.strip() for p in re.split(r"[,;\n]+", raw_wl) if p.strip()]
    wl_clean: List[str] = []
    seen_wl = set()
    if isinstance(raw_wl, list):
        for item in raw_wl:
            s = str(item or "").strip()[:80]
            k = s.lower()
            if len(s) >= 2 and k not in seen_wl:
                seen_wl.add(k)
                wl_clean.append(s)
            if len(wl_clean) >= 60:
                break

    # 4. Mẫu lời phê nhanh cá nhân (tối đa 12 mẫu)
    raw_tpl = parsed.get("quick_comment_templates")
    if isinstance(raw_tpl, list):
        tpl_clean: List[str] = []
        seen_tpl = set()
        for item in raw_tpl:
            s = str(item or "").strip()[:280]
            if len(s) >= 3 and s.lower() not in seen_tpl:
                seen_tpl.add(s.lower())
                tpl_clean.append(s)
            if len(tpl_clean) >= 12:
                break
    else:
        tpl_clean = list(DEFAULT_QUICK_COMMENTS)

    return {
        "default_threshold": t_val,
        "default_filter_quotes": bool(parsed.get("default_filter_quotes", False)),
        "default_filter_references": bool(parsed.get("default_filter_references", False)),
        "default_language": lang,
        "domain_whitelist": wl_clean,
        "theme": theme,
        "reading_font_size": font_size,
        "default_result_view": result_view,
        "quick_comment_templates": tpl_clean,
    }


def seed_sample_users():
    """Tạo sẵn 2 tài khoản mẫu để demo vấn đáp thuận tiện: 1 Giảng viên + 1 Sinh viên kèm hồ sơ học thuật."""
    teacher_classes = [
        {"code": "23DTHD5", "name": "Công nghệ Phần mềm & AI Ứng dụng", "semester": "HK1 2026-2027", "student_count": 45, "preset": "balanced"},
        {"code": "SE347-K16", "name": "Kỹ thuật Phần mềm (K16-KTPM01)", "semester": "HK1 2026-2027", "student_count": 48, "preset": "balanced"},
        {"code": "SE501-K15", "name": "Hội đồng Khóa luận Tốt nghiệp K15", "semester": "HK1 2026-2027", "student_count": 16, "preset": "strict"},
    ]
    student_classes = [
        {"code": "23DTHD5", "name": "Công nghệ Phần mềm & AI Ứng dụng", "semester": "HK1 2026-2027", "student_count": 45, "preset": "balanced"},
        {"code": "SE347-K16", "name": "Đồ án Chuyên ngành Kỹ thuật Phần mềm", "semester": "HK1 2026-2027", "student_count": 48, "preset": "strict"},
    ]
    sample_accounts = [
        (
            "giangvien@veritext.ai", "123456", "TS. Hoàng Văn Thầy (Giảng viên)", "teacher",
            {
                "school_name": "Đại học Công nghệ & Kỹ thuật",
                "department_name": "Khoa Kỹ thuật Phần mềm",
                "academic_code": "GV-SE-018",
                "class_name": "Cố vấn học tập K16-KTPM",
                "managed_classes": teacher_classes,
                "default_preset": "balanced",
            },
        ),
        (
            "sinhvien@veritext.ai", "123456", "Nguyễn Văn Sinh Viên (K16)", "student",
            {
                "school_name": "Đại học Công nghệ & Kỹ thuật",
                "department_name": "Khoa Kỹ thuật Phần mềm",
                "academic_code": "22110086",
                "class_name": "K16-KTPM01",
                "managed_classes": student_classes,
                "default_preset": "strict",
            },
        ),
    ]
    missing_accounts = []
    backfill_accounts = []
    with get_connection() as conn:
        cursor = conn.cursor()
        for acc in sample_accounts:
            cursor.execute("SELECT id, school_name FROM users WHERE email = ?;", (acc[0],))
            row = cursor.fetchone()
            if not row:
                missing_accounts.append(acc)
            elif not row[1]:
                backfill_accounts.append((row[0], acc[4]))

    for email, pwd, full_name, role, profile_meta in missing_accounts:
        try:
            u = create_user(email=email, password=pwd, full_name=full_name, role=role)
            update_user_profile(
                user_id=u["id"],
                full_name=full_name,
                role=role,
                school_name=profile_meta["school_name"],
                department_name=profile_meta["department_name"],
                academic_code=profile_meta["academic_code"],
                class_name=profile_meta["class_name"],
                managed_classes=profile_meta["managed_classes"],
                default_preset=profile_meta["default_preset"],
            )
        except Exception:
            pass

    for uid, profile_meta in backfill_accounts:
        try:
            with get_connection() as conn:
                conn.cursor().execute(
                    """
                    UPDATE users
                    SET school_name = ?, department_name = ?, academic_code = ?,
                        class_name = ?, managed_classes = ?, default_preset = ?
                    WHERE id = ?;
                    """,
                    (
                        profile_meta["school_name"],
                        profile_meta["department_name"],
                        profile_meta["academic_code"],
                        profile_meta["class_name"],
                        json.dumps(profile_meta["managed_classes"], ensure_ascii=False),
                        profile_meta["default_preset"],
                        uid,
                    ),
                )
                conn.commit()
        except Exception:
            pass


# ==============================================================================
# 1. QUẢN LÝ NGƯỜI DÙNG & XÁC THỰC (USERS & AUTH)
# ==============================================================================

def hash_password(password: str) -> str:
    """Mã hóa mật khẩu bằng thuật toán bcrypt an toàn tuyệt đối (kiểm tra giới hạn 72 bytes của bcrypt 5.x)."""
    pwd_bytes = password.encode("utf-8")
    if len(pwd_bytes) > 72:
        raise ValueError("Mật khẩu vượt quá giới hạn tối đa 72 byte (khoảng 72 ký tự ASCII).")
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Kiểm tra tính trùng khớp của mật khẩu."""
    try:
        pwd_bytes = plain_password.encode("utf-8")
        if len(pwd_bytes) > 72:
            return False
        return bcrypt.checkpw(pwd_bytes, hashed_password.encode("utf-8"))
    except Exception:
        return False


def create_user(
    email: str,
    password: str,
    full_name: str,
    role: str = "student",
    auth_provider: str = "local",
    google_id: Optional[str] = None,
    avatar_url: Optional[str] = None,
) -> Dict[str, Any]:
    """Đăng ký tài khoản người dùng mới (Sinh viên hoặc Giảng viên)."""
    email_clean = email.strip().lower()[:255]
    if not EMAIL_REGEX.match(email_clean):
        raise ValueError("Định dạng email không hợp lệ! Vui lòng kiểm tra lại.")
    full_name_clean = full_name.strip()[:255]
    if len(full_name_clean) < 2:
        raise ValueError("Họ và tên phải có ít nhất 2 ký tự.")
    role_clean = "teacher" if role.lower() in ["teacher", "giangvien", "giảng viên"] else "student"
    pwd_hash = hash_password(password)

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE email = ?;", (email_clean,))
        if cursor.fetchone():
            raise ValueError(f"Email '{email_clean}' đã được đăng ký trong hệ thống!")

        try:
            cursor.execute("""
                INSERT INTO users (email, password_hash, full_name, role, auth_provider, google_id, avatar_url, last_login)
                OUTPUT INSERTED.id, INSERTED.created_at, INSERTED.last_login
                VALUES (?, ?, ?, ?, ?, ?, ?, GETDATE());
            """, (email_clean, pwd_hash, full_name_clean, role_clean, auth_provider, google_id, avatar_url))
            row = cursor.fetchone()
            conn.commit()
        except pyodbc.IntegrityError:
            raise ValueError(f"Email '{email_clean}' đã được đăng ký trong hệ thống!")

        return {
            "id": row[0],
            "email": email_clean,
            "full_name": full_name_clean,
            "role": role_clean,
            "auth_provider": auth_provider,
            "is_google_linked": bool(google_id),
            "avatar_url": avatar_url or "",
            "school_name": "",
            "department_name": "",
            "academic_code": "",
            "class_name": "",
            "managed_classes": [],
            "default_preset": "balanced",
            "preferences": _parse_user_preferences(None, "balanced"),
            "created_at": row[1].strftime("%Y-%m-%d %H:%M:%S") if row[1] else "",
            "last_login": row[2].strftime("%Y-%m-%d %H:%M:%S") if row[2] else "",
        }


def authenticate_user(email: str, password: str) -> Optional[Dict[str, Any]]:
    """Xác thực đăng nhập người dùng bằng email & mật khẩu (bcrypt)."""
    email_clean = email.strip().lower()
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, email, password_hash, full_name, role, is_active, created_at,
                   auth_provider, google_id, avatar_url,
                   school_name, department_name, academic_code, class_name, managed_classes, default_preset, preferences
            FROM users
            WHERE email = ?;
        """, (email_clean,))
        row = cursor.fetchone()
        if not row:
            return None

        (
            user_id, user_email, pwd_hash, full_name, role, is_active, created_at,
            provider, google_id, avatar_url,
            school_name, department_name, academic_code, class_name, managed_classes, default_preset, preferences_raw,
        ) = row
        if not is_active:
            return None

        if verify_password(password, pwd_hash):
            cursor.execute("UPDATE users SET last_login = GETDATE() WHERE id = ?;", (user_id,))
            conn.commit()
            return {
                "id": user_id,
                "email": user_email,
                "full_name": full_name,
                "role": role,
                "auth_provider": provider or "local",
                "is_google_linked": bool(google_id),
                "avatar_url": avatar_url or "",
                "school_name": school_name or "",
                "department_name": department_name or "",
                "academic_code": academic_code or "",
                "class_name": class_name or "",
                "managed_classes": _parse_managed_classes(managed_classes),
                "default_preset": default_preset or "balanced",
                "preferences": _parse_user_preferences(preferences_raw, default_preset or "balanced"),
                "created_at": created_at.strftime("%Y-%m-%d %H:%M:%S") if created_at else "",
                "last_login": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        return None


def upsert_google_user(
    google_id: str,
    email: str,
    full_name: str,
    avatar_url: str = "",
    role: str = "student",
) -> Dict[str, Any]:
    """
    Đăng nhập hoặc tự động đăng ký tài khoản bằng Google OAuth 2.0 (ID Token):
    - Nếu email/google_id đã tồn tại: liên kết google_id, cập nhật avatar & last_login, giữ nguyên vai trò hiện tại.
    - Nếu là người dùng Google mới: tạo tài khoản mới trong SQL Server với auth_provider='google'.
    """
    email_clean = email.strip().lower()
    name_clean = (full_name or email_clean.split("@")[0]).strip()
    role_clean = "teacher" if role.lower() in ["teacher", "giangvien", "giảng viên"] else "student"

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, is_active, avatar_url, auth_provider
            FROM users
            WHERE google_id = ? OR email = ?;
        """, (google_id, email_clean))
        row = cursor.fetchone()

        if row:
            uid, is_active, u_avatar, u_provider = row
            if not is_active:
                raise ValueError("Tài khoản này đã bị vô hiệu hóa.")
            new_avatar = u_avatar or avatar_url or ""
            next_provider = "hybrid" if (u_provider or "local") == "local" else (u_provider or "google")
            cursor.execute("""
                UPDATE users
                SET google_id = ?, avatar_url = ?, auth_provider = ?, last_login = GETDATE()
                WHERE id = ?;
            """, (google_id, new_avatar, next_provider, uid))
            conn.commit()
            return get_user_by_id(uid)

    # Tạo tài khoản mới cho người dùng đăng nhập Google lần đầu
    random_pwd = secrets.token_urlsafe(24)
    return create_user(
        email=email_clean,
        password=random_pwd,
        full_name=name_clean,
        role=role_clean,
        auth_provider="google",
        google_id=google_id,
        avatar_url=avatar_url,
    )


def link_google_account(
    user_id: int,
    google_id: str,
    avatar_url: str = "",
) -> Dict[str, Any]:
    """Liên kết tài khoản Google (google_id) vào tài khoản VeriText đang đăng nhập."""
    gid = str(google_id or "").strip()
    if not gid:
        raise ValueError("Thiếu định danh Google (sub) hợp lệ.")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE google_id = ? AND id <> ?;", (gid, int(user_id)))
        if cursor.fetchone():
            raise ValueError("Tài khoản Google này đã được liên kết với một tài khoản VeriText khác.")

        cursor.execute("SELECT auth_provider, avatar_url FROM users WHERE id = ?;", (int(user_id),))
        row = cursor.fetchone()
        if not row:
            raise ValueError("Không tìm thấy tài khoản người dùng.")
        provider, cur_avatar = row
        next_provider = "hybrid" if (provider or "local") == "local" else (provider or "hybrid")
        next_avatar = cur_avatar or avatar_url or ""

        cursor.execute(
            "UPDATE users SET google_id = ?, auth_provider = ?, avatar_url = ? WHERE id = ?;",
            (gid, next_provider, next_avatar, int(user_id)),
        )
        conn.commit()

    return get_user_by_id(int(user_id))


def unlink_google_account(user_id: int) -> Dict[str, Any]:
    """Hủy liên kết tài khoản Google khỏi tài khoản hiện tại (chỉ cho phép khi đã có mật khẩu đăng nhập)."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT auth_provider, google_id FROM users WHERE id = ?;", (int(user_id),))
        row = cursor.fetchone()
        if not row:
            raise ValueError("Không tìm thấy tài khoản người dùng.")
        provider, gid = row
        if not gid:
            raise ValueError("Tài khoản này chưa liên kết với Google.")
        if (provider or "local") == "google":
            raise ValueError("Vui lòng đặt mật khẩu đăng nhập ở mục Đổi Mật Khẩu trước khi hủy liên kết Google.")

        cursor.execute(
            "UPDATE users SET google_id = NULL, auth_provider = 'local' WHERE id = ?;",
            (int(user_id),),
        )
        conn.commit()

    return get_user_by_id(int(user_id))


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    """Lấy thông tin người dùng theo ID kèm hồ sơ học thuật, danh sách lớp & cấu hình cá nhân hoá."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, email, full_name, role, is_active, created_at,
                   auth_provider, google_id, avatar_url, last_login,
                   school_name, department_name, academic_code, class_name, managed_classes, default_preset, preferences
            FROM users WHERE id = ?;
        """, (user_id,))
        row = cursor.fetchone()
        if not row:
            return None
        preset_val = row[15] or "balanced"
        return {
            "id": row[0],
            "email": row[1],
            "full_name": row[2],
            "role": row[3],
            "is_active": bool(row[4]),
            "created_at": row[5].strftime("%Y-%m-%d %H:%M:%S") if row[5] else "",
            "auth_provider": row[6] or "local",
            "is_google_linked": bool(row[7]),
            "avatar_url": row[8] or "",
            "last_login": row[9].strftime("%Y-%m-%d %H:%M:%S") if row[9] else "",
            "school_name": row[10] or "",
            "department_name": row[11] or "",
            "academic_code": row[12] or "",
            "class_name": row[13] or "",
            "managed_classes": _parse_managed_classes(row[14]),
            "default_preset": preset_val,
            "preferences": _parse_user_preferences(row[16], preset_val),
        }


def update_user_preferences(user_id: int, patch: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Cập nhật (merge) cấu hình cá nhân hoá của người dùng vào SQL Server."""
    user = get_user_by_id(user_id)
    if not user:
        return None

    patch_clean = dict(patch or {})
    explicit_preset = patch_clean.pop("default_preset", None)
    base_preset = tfx.normalize_preset(explicit_preset, default=user.get("default_preset") or "balanced") if explicit_preset is not None else tfx.normalize_preset(user.get("default_preset"), default="balanced")

    merged = dict(user.get("preferences") or _parse_user_preferences(None, base_preset))
    if explicit_preset is not None and patch_clean.get("default_threshold") is None:
        merged["default_threshold"] = tfx.get_preset_threshold(base_preset, 0.50)
    for k, v in patch_clean.items():
        if v is not None:
            merged[k] = v

    normalized = _parse_user_preferences(merged, base_preset)
    prefs_json = json.dumps(normalized, ensure_ascii=False)

    # Đồng bộ ngược default_preset theo toàn bộ bảng thể loại kiểm tra AI (Single Source of Truth)
    matched_preset = tfx.find_preset_by_threshold(normalized["default_threshold"])
    synced_preset = explicit_preset and base_preset or matched_preset or base_preset

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE users SET preferences = ?, default_preset = ? WHERE id = ?;",
            (prefs_json, synced_preset, user_id),
        )
        conn.commit()

    return get_user_by_id(user_id)


def update_user_profile(
    user_id: int,
    full_name: Optional[str] = None,
    role: Optional[str] = None,
    avatar_url: Optional[str] = None,
    school_name: Optional[str] = None,
    department_name: Optional[str] = None,
    academic_code: Optional[str] = None,
    class_name: Optional[str] = None,
    managed_classes: Optional[List[Dict[str, Any]]] = None,
    default_preset: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Cập nhật toàn diện hồ sơ cá nhân, avatar, trường/lớp và lớp quản lý trong SQL Server."""
    updates: List[str] = []
    params: List[Any] = []

    if full_name is not None:
        clean_name = full_name.strip()
        if len(clean_name) < 2:
            raise ValueError("Họ và tên phải có ít nhất 2 ký tự.")
        updates.append("full_name = ?")
        params.append(clean_name[:120])

    if role is not None:
        role_clean = "teacher" if role.lower() in ["teacher", "giangvien", "giảng viên"] else "student"
        updates.append("role = ?")
        params.append(role_clean)

    if avatar_url is not None:
        av = avatar_url.strip()
        if av:
            if len(av) > 500_000:
                raise ValueError("Ảnh đại diện vượt quá kích thước cho phép (tối đa 350 KB sau nén).")
            if any(bad in av for bad in ('"', "'", "<", ">", "\n", "\r", " ")):
                raise ValueError("Đường dẫn ảnh đại diện chứa ký tự không hợp lệ.")
            valid_prefix = (
                av.startswith("https://")
                or av.startswith("http://")
                or av.startswith("/static/")
                or bool(re.match(r"^data:image/(png|jpeg|jpg|webp|gif);base64,[A-Za-z0-9+/=]+$", av, flags=re.IGNORECASE))
            )
            if not valid_prefix:
                raise ValueError("Định dạng ảnh đại diện không hợp lệ (chỉ chấp nhận URL an toàn hoặc PNG/JPEG/WebP/GIF).")
        updates.append("avatar_url = ?")
        params.append(av)

    if school_name is not None:
        updates.append("school_name = ?")
        params.append(school_name.strip()[:255])

    if department_name is not None:
        updates.append("department_name = ?")
        params.append(department_name.strip()[:255])

    if academic_code is not None:
        updates.append("academic_code = ?")
        params.append(academic_code.strip()[:60])

    if class_name is not None:
        updates.append("class_name = ?")
        params.append(class_name.strip()[:120])

    if managed_classes is not None:
        cleaned_classes = _parse_managed_classes(managed_classes)
        updates.append("managed_classes = ?")
        params.append(json.dumps(cleaned_classes, ensure_ascii=False))

    if default_preset is not None:
        preset_clean = tfx.normalize_preset(default_preset, default="balanced")
        updates.append("default_preset = ?")
        params.append(preset_clean)
        # Đồng bộ ngưỡng mặc định trong preferences theo đúng thể loại vừa chọn
        current_user = get_user_by_id(user_id)
        if current_user:
            prefs_synced = dict(current_user.get("preferences") or _parse_user_preferences(None, preset_clean))
            prefs_synced["default_threshold"] = tfx.get_preset_threshold(preset_clean, 0.50)
            updates.append("preferences = ?")
            params.append(json.dumps(_parse_user_preferences(prefs_synced, preset_clean), ensure_ascii=False))

    if updates:
        params.append(user_id)
        with get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f"UPDATE users SET {', '.join(updates)} WHERE id = ?;", params)
            conn.commit()

    return get_user_by_id(user_id)


def change_user_password(user_id: int, old_password: Optional[str], new_password: str) -> None:
    """Đổi mật khẩu tài khoản (yêu cầu mật khẩu cũ với tài khoản local; hỗ trợ đặt mật khẩu cho tài khoản Google)."""
    if not new_password or len(new_password) < 6:
        raise ValueError("Mật khẩu mới phải có ít nhất 6 ký tự.")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT password_hash, auth_provider FROM users WHERE id = ?;", (user_id,))
        row = cursor.fetchone()
        if not row:
            raise ValueError("Tài khoản không tồn tại.")

        pwd_hash, provider = row
        # Cả tài khoản 'local' lẫn 'hybrid' (Google đã từng đặt mật khẩu) đều bắt buộc xác thực mật khẩu cũ
        if (provider or "local") != "google":
            if not old_password or not verify_password(old_password, pwd_hash):
                raise ValueError("Mật khẩu hiện tại không chính xác!")

        new_hash = hash_password(new_password)
        if (provider or "local") == "google":
            cursor.execute(
                "UPDATE users SET password_hash = ?, auth_provider = 'hybrid' WHERE id = ?;",
                (new_hash, user_id),
            )
        else:
            cursor.execute("UPDATE users SET password_hash = ? WHERE id = ?;", (new_hash, user_id))
        conn.commit()


_OTP_HMAC_SECRET = (os.environ.get("JWT_SECRET_KEY") or "").strip() or "veritext-ai-super-secret-jwt-key-2026-academic-thesis"
MAX_OTP_ATTEMPTS = 5


def _hash_otp_code(user_id: int, email_clean: str, otp_code: str) -> str:
    """Băm mã OTP 6 số bằng HMAC-SHA256 để không bao giờ lưu mã thô trong SQL Server."""
    payload = f"OTP|{int(user_id)}|{email_clean}|{otp_code.strip()}"
    return hmac.new(_OTP_HMAC_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def create_password_reset_otp(email: str, ttl_minutes: int = 10) -> Optional[Dict[str, Any]]:
    """
    Sinh mã OTP 6 số có hiệu lực `ttl_minutes` phút cho tài khoản đang hoạt động.
    Tự vô hiệu hóa các mã cũ chưa dùng của cùng người dùng.
    """
    email_clean = (email or "").strip().lower()
    if not email_clean or not EMAIL_REGEX.match(email_clean):
        raise ValueError("Địa chỉ email không hợp lệ.")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, email, full_name, is_active FROM users WHERE email = ?;",
            (email_clean,),
        )
        row = cursor.fetchone()
        if not row:
            return None

        user_id, user_email, full_name, is_active = row
        if not is_active:
            raise ValueError("Tài khoản này đang bị tạm khóa. Vui lòng liên hệ quản trị viên.")

        # Vô hiệu hóa các mã OTP cũ chưa dùng của tài khoản này
        cursor.execute(
            "UPDATE password_reset_otps SET is_used = 1 WHERE user_id = ? AND is_used = 0;",
            (user_id,),
        )

        otp_code = f"{secrets.randbelow(1_000_000):06d}"
        otp_hash = _hash_otp_code(user_id, email_clean, otp_code)
        ttl_safe = max(1, min(60, int(ttl_minutes)))

        cursor.execute(
            """
            INSERT INTO password_reset_otps (user_id, email, otp_hash, attempts, is_used, expires_at)
            VALUES (?, ?, ?, 0, 0, DATEADD(MINUTE, ?, GETDATE()));
            """,
            (user_id, email_clean, otp_hash, ttl_safe),
        )
        conn.commit()

        return {
            "user_id": int(user_id),
            "email": user_email,
            "full_name": full_name,
            "otp_code": otp_code,
            "expires_minutes": ttl_safe,
        }


def verify_and_reset_password(email: str, otp_code: str, new_password: str) -> Dict[str, Any]:
    """
    Xác thực mã OTP 6 số (giới hạn tối đa 5 lần nhập sai, còn hạn, chưa sử dụng)
    và cập nhật mật khẩu mới đã băm bằng bcrypt.
    """
    email_clean = (email or "").strip().lower()
    otp_clean = re.sub(r"\s+", "", str(otp_code or ""))
    if not email_clean or not EMAIL_REGEX.match(email_clean):
        raise ValueError("Địa chỉ email không hợp lệ.")
    if not re.fullmatch(r"\d{6}", otp_clean):
        raise ValueError("Mã xác nhận OTP phải gồm đúng 6 chữ số.")
    if not new_password or len(new_password) < 6:
        raise ValueError("Mật khẩu mới phải có ít nhất 6 ký tự.")

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT TOP 1 o.id, o.user_id, o.otp_hash, o.attempts, o.is_used,
                   CASE WHEN o.expires_at > GETDATE() THEN 1 ELSE 0 END AS is_valid_time,
                   u.full_name, u.auth_provider, u.is_active
            FROM password_reset_otps o WITH (UPDLOCK, ROWLOCK)
            INNER JOIN users u ON u.id = o.user_id
            WHERE o.email = ? AND o.is_used = 0
            ORDER BY o.id DESC;
            """,
            (email_clean,),
        )
        row = cursor.fetchone()
        if not row:
            raise ValueError("Chưa có mã OTP hợp lệ cho email này hoặc mã đã được sử dụng. Vui lòng yêu cầu mã mới.")

        otp_id, user_id, stored_hash, attempts, is_used, is_valid_time, full_name, provider, is_active = row
        if not is_active:
            raise ValueError("Tài khoản này đang bị tạm khóa.")
        if not is_valid_time:
            cursor.execute("UPDATE password_reset_otps SET is_used = 1 WHERE id = ?;", (otp_id,))
            conn.commit()
            raise ValueError("Mã xác nhận OTP đã hết hạn. Vui lòng bấm gửi lại mã mới.")
        if int(attempts) >= MAX_OTP_ATTEMPTS:
            cursor.execute("UPDATE password_reset_otps SET is_used = 1 WHERE id = ?;", (otp_id,))
            conn.commit()
            raise ValueError("Bạn đã nhập sai mã OTP quá 5 lần. Vui lòng yêu cầu mã mới.")

        expected_hash = _hash_otp_code(user_id, email_clean, otp_clean)
        if not hmac.compare_digest(expected_hash, str(stored_hash)):
            cursor.execute(
                """
                UPDATE password_reset_otps
                SET attempts = attempts + 1,
                    is_used = CASE WHEN attempts + 1 >= ? THEN 1 ELSE is_used END
                OUTPUT INSERTED.attempts
                WHERE id = ?;
                """,
                (MAX_OTP_ATTEMPTS, otp_id),
            )
            upd_row = cursor.fetchone()
            new_attempts = int(upd_row[0]) if upd_row else (int(attempts) + 1)
            conn.commit()
            if new_attempts >= MAX_OTP_ATTEMPTS:
                raise ValueError("Mã OTP không chính xác (đã hết 5 lượt thử). Vui lòng yêu cầu mã mới.")
            remaining = MAX_OTP_ATTEMPTS - new_attempts
            raise ValueError(f"Mã OTP không chính xác. Bạn còn {remaining} lần thử.")

        # OTP hợp lệ -> băm mật khẩu mới, khóa OTP đã dùng và nâng cấp provider nếu là Google
        new_hash = hash_password(new_password)
        cursor.execute("UPDATE password_reset_otps SET is_used = 1 WHERE user_id = ? AND is_used = 0;", (user_id,))
        if (provider or "local") == "google":
            cursor.execute(
                "UPDATE users SET password_hash = ?, auth_provider = 'hybrid' WHERE id = ?;",
                (new_hash, user_id),
            )
        else:
            cursor.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?;",
                (new_hash, user_id),
            )
        conn.commit()

        return {
            "user_id": int(user_id),
            "email": email_clean,
            "full_name": full_name,
        }


# ==============================================================================
# 2. QUẢN LÝ LỊCH SỬ THẨM ĐỊNH (DETECTION HISTORY)
# ==============================================================================

def save_scan(
    title: str,
    full_text: str,
    word_count: int,
    char_count: int,
    ai_probability: float,
    verdict: str,
    confidence: str,
    inference_time_ms: float,
    details_json: Dict[str, Any],
    filename: Optional[str] = None,
    user_id: Optional[int] = None,
    language: str = "en",
    perplexity_score: Optional[float] = None,
    burstiness_score: Optional[float] = None,
    has_bypass_warning: bool = False,
    bypass_details: Optional[str] = None,
    authorship_tier: Optional[str] = None,
    xai_metrics: Optional[Dict[str, Any]] = None,
    batch_id: Optional[int] = None,
    student_label: Optional[str] = None,
    risk_level: Optional[str] = None,
    class_code: Optional[str] = None,
) -> int:
    """Lưu trữ một lượt quét mới vào CSDL SQL Server gắn liền với tài khoản (và đợt chấm / lớp học phần nếu có)."""
    snippet = full_text[:180] + ("..." if len(full_text) > 180 else "")
    sentences_data_json = json.dumps(details_json.get("sentences", []), ensure_ascii=False)
    mb_payload = dict(details_json.get("model_breakdown") or {})
    # Bảo toàn siêu dữ liệu lọc học thuật, OCR, thể loại kiểm tra AI và mô hình nhận diện khi xem lại lịch sử / xuất PDF
    extra_meta = {}
    for k in ("filter_report", "ocr_report", "detected_model", "authorship_tier", "preset_used", "threshold_used"):
        if details_json.get(k) is not None:
            extra_meta[k] = details_json[k]
    if extra_meta:
        mb_payload["_meta"] = extra_meta
    model_breakdown_json = json.dumps(mb_payload, ensure_ascii=False)
    xai_metrics_json = json.dumps(xai_metrics, ensure_ascii=False) if xai_metrics else None
    sentence_count = len(details_json.get("sentences", []))

    safe_filename = os.path.basename(filename) if filename else ""
    safe_title = str(title or safe_filename or "Văn bản không tên").strip()[:255]
    safe_confidence = str(confidence or "")[:100]
    safe_student_label = str(student_label).strip()[:120] if student_label else None
    safe_class_code = str(class_code).strip()[:60] if class_code and str(class_code).strip() else None

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO detection_history (
                user_id, title, text_snippet, full_text, language, label,
                ai_probability, human_probability, confidence,
                word_count, char_count, sentence_count,
                model_breakdown, sentences_data,
                perplexity_score, burstiness_score,
                has_bypass_warning, bypass_details,
                authorship_tier, xai_metrics,
                batch_id, student_label, risk_level, class_code,
                inference_time_ms
            )
            OUTPUT INSERTED.id
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """, (
            user_id,
            safe_title,
            snippet,
            full_text,
            (language or "en")[:10],
            str(verdict or "")[:50],
            round(float(ai_probability), 4),
            round(1.0 - float(ai_probability), 4),
            safe_confidence,
            int(word_count),
            int(char_count),
            int(sentence_count),
            model_breakdown_json,
            sentences_data_json,
            perplexity_score,
            burstiness_score,
            1 if has_bypass_warning else 0,
            bypass_details,
            authorship_tier,
            xai_metrics_json,
            batch_id,
            safe_student_label,
            risk_level,
            safe_class_code,
            round(float(inference_time_ms), 2),
        ))
        inserted_id = cursor.fetchone()[0]
        conn.commit()
        return inserted_id


_HIDDEN_STUDENT_SCAN_SQL = (
    "NOT EXISTS ("
    "SELECT 1 FROM assignment_submissions _sub_hide "
    "INNER JOIN assignments _asg_hide ON _sub_hide.assignment_id = _asg_hide.id "
    "WHERE _sub_hide.scan_id = h.id AND _asg_hide.allow_student_see_ai = 0"
    ")"
)

_TEACHER_VISIBLE_SCAN_SQL = (
    "("
    "h.user_id = ? "
    "OR EXISTS (SELECT 1 FROM classroom_batches _cb WHERE _cb.id = h.batch_id AND _cb.teacher_id = ?) "
    "OR EXISTS ("
    "SELECT 1 FROM assignment_submissions _sub "
    "INNER JOIN assignments _asg ON _sub.assignment_id = _asg.id "
    "WHERE _sub.scan_id = h.id AND _asg.teacher_id = ?"
    ")"
    ")"
)

_DRIVE_NOTE_PREFIX_RE = re.compile(r"^(?:\[[^\]]+\]\s*—\s*)?(?:Điểm GV:\s*[^—\n]+\s*—\s*)?")


def _strip_drive_note_prefix(note: str) -> str:
    """Loại bỏ tiền tố hiển thị PDF ([Mã lớp • Tên đợt] — Điểm GV: ...) để tránh lặp chồng khi đồng bộ 2 chiều."""
    cur = str(note or "").strip()
    for _ in range(4):
        nxt = _DRIVE_NOTE_PREFIX_RE.sub("", cur, count=1).strip()
        if nxt == cur:
            break
        cur = nxt
    return cur


def get_history(
    limit: int = 50,
    offset: int = 0,
    user_id: Optional[int] = None,
    role: Optional[str] = None,
    search_query: Optional[str] = None,
    language: Optional[str] = None,
    verdict: Optional[str] = None,
    bypass_only: bool = False,
    class_code: Optional[str] = None,
    review_status: Optional[str] = None,
    pinned_only: bool = False,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Truy xuất danh sách lịch sử thẩm định theo phân quyền RBAC kết hợp tìm kiếm & lọc đa tiêu chí:
    - Sinh viên: Chỉ xem lịch sử cá nhân (user_id = ?).
    - Giảng viên / Quản trị viên: Xem toàn bộ lịch sử của sinh viên và lớp học.
    - Khách chưa đăng nhập: Chỉ xem các bài quét ẩn danh (user_id IS NULL).
    """
    with get_connection() as conn:
        cursor = conn.cursor()

        select_cols = """
                SELECT h.id, h.created_at, h.title, h.text_snippet, h.word_count, h.char_count,
                       h.ai_probability, h.label, h.confidence, h.inference_time_ms,
                       h.language, h.perplexity_score, h.burstiness_score, h.has_bypass_warning,
                       u.full_name as author_name, u.role as author_role, h.authorship_tier,
                       h.class_code, h.review_status, h.teacher_note, h.reviewed_by, h.reviewed_at, h.is_pinned,
                       CASE WHEN ISJSON(h.model_breakdown) = 1 THEN JSON_VALUE(h.model_breakdown, '$._meta.preset_used') ELSE NULL END AS preset_used
                FROM detection_history h
                LEFT JOIN users u ON h.user_id = u.id
        """
        conditions: List[str] = []
        params: List[Any] = []

        if role == "admin":
            pass
        elif role == "teacher" and user_id is not None:
            conditions.append(_TEACHER_VISIBLE_SCAN_SQL)
            tid = int(user_id)
            params.extend([tid, tid, tid])
        elif role == "student" and user_id is not None:
            conditions.append("h.user_id = ?")
            params.append(user_id)
            conditions.append(_HIDDEN_STUDENT_SCAN_SQL)
        else:
            conditions.append("h.user_id IS NULL")

        if search_query and search_query.strip():
            q_raw = search_query.strip()
            # Escape các ký tự wildcard của T-SQL LIKE (\, %, _, [) để tìm chính xác chuỗi như "[LMS/Web]"
            q_escaped = (
                q_raw.replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
                .replace("[", "\\[")
            )
            like_pat = f"%{q_escaped}%"
            q_num = q_raw.lstrip("#")
            is_valid_int32 = bool(q_num) and q_num.isascii() and q_num.isdigit() and len(q_num) <= 9
            if is_valid_int32:
                conditions.append(
                    "(h.id = ? OR h.title LIKE ? ESCAPE '\\' OR u.full_name LIKE ? ESCAPE '\\' OR h.student_label LIKE ? ESCAPE '\\' OR h.class_code LIKE ? ESCAPE '\\')"
                )
                params.extend([int(q_num), like_pat, like_pat, like_pat, like_pat])
            else:
                conditions.append(
                    "(h.title LIKE ? ESCAPE '\\' OR u.full_name LIKE ? ESCAPE '\\' OR h.student_label LIKE ? ESCAPE '\\' OR h.class_code LIKE ? ESCAPE '\\')"
                )
                params.extend([like_pat, like_pat, like_pat, like_pat])

        if language in ("vi", "en"):
            conditions.append("h.language = ?")
            params.append(language)

        if verdict in ("AI-generated", "Human-written"):
            conditions.append("h.label = ?")
            params.append(verdict)

        if bypass_only:
            conditions.append("h.has_bypass_warning = 1")

        if class_code and class_code.strip():
            conditions.append("h.class_code = ?")
            params.append(class_code.strip()[:60])

        if review_status and review_status.strip():
            rs = review_status.strip().lower()
            if rs == "unreviewed":
                conditions.append("(h.review_status IS NULL OR h.review_status = '')")
            elif rs in ("approved", "revise", "interview"):
                conditions.append("h.review_status = ?")
                params.append(rs)

        if pinned_only:
            conditions.append("h.is_pinned = 1")

        # Lọc theo khoảng thời gian (YYYY-MM-DD) an toàn bằng parameterized query
        if date_from and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_from.strip()):
            conditions.append("h.created_at >= TRY_CONVERT(DATETIME2, ?)")
            params.append(f"{date_from.strip()} 00:00:00")
        if date_to and re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_to.strip()):
            conditions.append("h.created_at <= TRY_CONVERT(DATETIME2, ?)")
            params.append(f"{date_to.strip()} 23:59:59.999")

        where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""
        query = (
            select_cols
            + where_sql
            + """
                ORDER BY h.is_pinned DESC, h.id DESC
                OFFSET ? ROWS FETCH NEXT ? ROWS ONLY;
            """
        )
        params.extend([offset, limit])
        cursor.execute(query, tuple(params))

        rows = cursor.fetchall()
        result = []
        for r in rows:
            result.append({
                "id": r[0],
                "timestamp": r[1].strftime("%Y-%m-%d %H:%M:%S") if r[1] else "",
                "title": r[2],
                "text_snippet": r[3],
                "word_count": r[4],
                "char_count": r[5],
                "ai_probability": r[6],
                "verdict": r[7],
                "confidence": r[8],
                "inference_time_ms": r[9],
                "language": r[10],
                "perplexity_score": r[11],
                "burstiness_score": r[12],
                "has_bypass_warning": bool(r[13]),
                "author_name": r[14] or "Khách",
                "author_role": r[15] or "guest",
                "authorship_tier": r[16] or "",
                "class_code": r[17] or "",
                "review_status": r[18] or "",
                "teacher_note": r[19] or "",
                "reviewed_by": r[20] or "",
                "reviewed_at": r[21].strftime("%Y-%m-%d %H:%M:%S") if r[21] else "",
                "is_pinned": bool(r[22]) if r[22] is not None else False,
                "preset_used": r[23] or "",
            })
        return result


def get_scan_by_id(scan_id: int, user_id: Optional[int] = None, role: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Truy xuất chi tiết một lượt quét theo ID kèm kiểm tra quyền truy cập."""
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT h.*, u.full_name as author_name, u.email as author_email
            FROM detection_history h
            LEFT JOIN users u ON h.user_id = u.id
            WHERE h.id = ?;
        """, (scan_id,))
        row = cursor.fetchone()
        if not row:
            return None

        # Kiểm tra phân quyền RBAC chặt chẽ (cô lập đa Giảng viên chống IDOR):
        # - Admin: xem toàn bộ
        # - Giảng viên: chỉ xem bài của mình, lô chấm .ZIP của mình, hoặc bài nộp trong lớp của mình
        # - Sinh viên: chỉ xem bài của mình (hoặc bài ẩn danh)
        # - Khách: chỉ xem bài ẩn danh (user_id IS NULL)
        if role == "admin":
            pass
        elif role == "teacher" and user_id is not None:
            tid = int(user_id)
            if row.user_id != tid:
                cursor.execute(
                    f"SELECT 1 FROM detection_history h WHERE h.id = ? AND {_TEACHER_VISIBLE_SCAN_SQL};",
                    (int(scan_id), tid, tid, tid),
                )
                if not cursor.fetchone():
                    return None
        elif role == "student" and user_id is not None:
            if row.user_id is not None and row.user_id != user_id:
                return None
        else:
            if row.user_id is not None:
                return None

        sentences = []
        model_breakdown = {}
        xai_metrics = None
        bypass_report = None
        if row.sentences_data:
            try:
                sentences = json.loads(row.sentences_data)
            except Exception:
                sentences = []
        if row.model_breakdown:
            try:
                model_breakdown = json.loads(row.model_breakdown)
            except Exception:
                model_breakdown = {}
        raw_xai = getattr(row, "xai_metrics", None)
        if raw_xai:
            try:
                xai_metrics = json.loads(raw_xai)
            except Exception:
                xai_metrics = None
        if row.bypass_details:
            try:
                bypass_report = json.loads(row.bypass_details)
            except Exception:
                bypass_report = {"has_bypass_warning": bool(row.has_bypass_warning), "summary": str(row.bypass_details)}

        created_str = row.created_at.strftime("%Y-%m-%d %H:%M:%S") if row.created_at else ""
        full_text_val = getattr(row, "full_text", None) or row.text_snippet
        authorship_tier_val = getattr(row, "authorship_tier", None)
        reviewed_at_raw = getattr(row, "reviewed_at", None)
        reviewed_at_str = reviewed_at_raw.strftime("%Y-%m-%d %H:%M:%S") if reviewed_at_raw else ""

        saved_meta = model_breakdown.get("_meta", {}) if isinstance(model_breakdown, dict) else {}

        return {
            "id": row.id,
            "user_id": row.user_id,
            "author_name": row.author_name or "Khách",
            "author_email": row.author_email or "",
            "title": row.title,
            "text_snippet": row.text_snippet,
            "full_text": full_text_val,
            "language": row.language,
            "label": row.label,
            "verdict": row.label,
            "ai_probability": row.ai_probability,
            "human_probability": row.human_probability,
            "confidence": row.confidence,
            "word_count": row.word_count,
            "char_count": row.char_count,
            "sentence_count": row.sentence_count,
            "perplexity_score": row.perplexity_score,
            "burstiness_score": row.burstiness_score,
            "has_bypass_warning": bool(row.has_bypass_warning),
            "bypass_details": row.bypass_details,
            "bypass_report": bypass_report,
            "authorship_tier": authorship_tier_val,
            "xai_metrics": xai_metrics,
            "filter_report": saved_meta.get("filter_report"),
            "ocr_report": saved_meta.get("ocr_report"),
            "detected_model": saved_meta.get("detected_model"),
            "preset_used": saved_meta.get("preset_used") or "",
            "threshold_used": saved_meta.get("threshold_used"),
            "class_code": getattr(row, "class_code", None) or "",
            "review_status": getattr(row, "review_status", None) or "",
            "teacher_note": getattr(row, "teacher_note", None) or "",
            "reviewed_by": getattr(row, "reviewed_by", None) or "",
            "reviewed_by_org": getattr(row, "reviewed_by_org", None) or "",
            "reviewed_at": reviewed_at_str,
            "is_pinned": bool(getattr(row, "is_pinned", False)),
            "inference_time_ms": row.inference_time_ms,
            "timestamp": created_str,
            "created_at": created_str,
            "details": {
                "sentences": sentences,
                "model_breakdown": model_breakdown,
                "text_stats": model_breakdown.get("text_stats") if isinstance(model_breakdown, dict) else None,
                "xai_metrics": xai_metrics,
                "bypass_report": bypass_report,
                "filter_report": saved_meta.get("filter_report"),
                "ocr_report": saved_meta.get("ocr_report"),
                "detected_model": saved_meta.get("detected_model"),
                "authorship_tier": saved_meta.get("authorship_tier"),
                "preset_used": saved_meta.get("preset_used") or "",
                "threshold_used": saved_meta.get("threshold_used"),
            }
        }


def update_scan_review(
    scan_id: int,
    reviewer_name: str,
    reviewer_org: str = "",
    review_status: Optional[str] = None,
    teacher_note: Optional[str] = None,
    class_code: Optional[str] = None,
    sync_submission: bool = True,
) -> Optional[Dict[str, Any]]:
    """Giảng viên cập nhật trạng thái duyệt, lời phê và mã lớp học phần cho lượt quét (đồng bộ 2 chiều sang assignment_submissions)."""
    if review_status is not None:
        rs = str(review_status).strip().lower()
        if rs not in VALID_REVIEW_STATUSES:
            raise ValueError("Trạng thái duyệt không hợp lệ (chấp nhận: approved, revise, interview hoặc rỗng).")

    clean_reviewer = str(reviewer_name or "Giảng viên").strip()[:255]
    clean_org = str(reviewer_org or "").strip()[:255]

    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT id, class_code, review_status, teacher_note FROM detection_history WHERE id = ?;",
            (scan_id,),
        )
        existing = cursor.fetchone()
        if not existing:
            return None

        clean_status = (
            str(review_status).strip().lower()
            if review_status is not None
            else str(existing[2] or "").strip().lower()
        )
        clean_note = (
            str(teacher_note).strip()[:2000]
            if teacher_note is not None
            else str(existing[3] or "").strip()[:2000]
        )
        final_class_code = (
            str(class_code).strip()[:60]
            if class_code is not None
            else (existing[1] or "")
        ) or None

        cursor.execute(
            """
            UPDATE detection_history
            SET review_status = ?,
                teacher_note = ?,
                reviewed_by = ?,
                reviewed_by_org = ?,
                reviewed_at = GETDATE(),
                class_code = ?
            WHERE id = ?;
            """,
            (
                clean_status or None,
                clean_note or None,
                clean_reviewer,
                clean_org or None,
                final_class_code,
                int(scan_id),
            ),
        )
        if sync_submission:
            mapped_sub_status = clean_status if clean_status in ("approved", "revise", "interview") else "submitted"
            clean_sub_feedback = _strip_drive_note_prefix(clean_note) if teacher_note is not None else None
            if teacher_note is not None:
                cursor.execute(
                    """
                    UPDATE assignment_submissions
                    SET submission_status = ?,
                        teacher_feedback = ?,
                        reviewed_by = ?,
                        reviewed_at = GETDATE()
                    WHERE scan_id = ?;
                    """,
                    (
                        mapped_sub_status,
                        clean_sub_feedback or None,
                        clean_reviewer,
                        int(scan_id),
                    ),
                )
            else:
                cursor.execute(
                    """
                    UPDATE assignment_submissions
                    SET submission_status = ?,
                        reviewed_by = ?,
                        reviewed_at = GETDATE()
                    WHERE scan_id = ?;
                    """,
                    (
                        mapped_sub_status,
                        clean_reviewer,
                        int(scan_id),
                    ),
                )
        conn.commit()

        return {
            "scan_id": int(scan_id),
            "review_status": clean_status,
            "teacher_note": clean_note,
            "reviewed_by": clean_reviewer,
            "reviewed_by_org": clean_org,
            "class_code": final_class_code or "",
            "reviewed_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }


def toggle_scan_pin(
    scan_id: int,
    is_pinned: bool,
    user_id: Optional[int] = None,
    role: Optional[str] = None,
) -> Optional[bool]:
    """Đánh dấu sao / ghim lượt quét quan trọng (kiểm tra RBAC cô lập chặt chẽ)."""
    with get_connection() as conn:
        cursor = conn.cursor()
        pin_val = 1 if is_pinned else 0
        if role == "admin":
            cursor.execute("UPDATE detection_history SET is_pinned = ? WHERE id = ?;", (pin_val, int(scan_id)))
        elif role == "teacher" and user_id is not None:
            tid = int(user_id)
            cursor.execute(
                f"UPDATE h SET h.is_pinned = ? FROM detection_history h WHERE h.id = ? AND {_TEACHER_VISIBLE_SCAN_SQL};",
                (pin_val, int(scan_id), tid, tid, tid),
            )
        elif role == "student" and user_id is not None:
            cursor.execute(
                f"UPDATE h SET h.is_pinned = ? FROM detection_history h WHERE h.id = ? AND h.user_id = ? AND {_HIDDEN_STUDENT_SCAN_SQL};",
                (pin_val, int(scan_id), int(user_id)),
            )
        else:
            cursor.execute(
                "UPDATE detection_history SET is_pinned = ? WHERE id = ? AND user_id IS NULL;",
                (pin_val, int(scan_id)),
            )
        conn.commit()
        if cursor.rowcount <= 0:
            return None
        return bool(is_pinned)


def get_class_summaries(user_id: Optional[int] = None, role: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """Thống kê số bài đã chấm và tỷ lệ AI trung bình theo từng mã lớp học phần (RBAC)."""
    with get_connection() as conn:
        cursor = conn.cursor()
        conditions = ["h.class_code IS NOT NULL AND h.class_code <> ''"]
        params: List[Any] = []
        if role == "admin":
            pass
        elif role == "teacher" and user_id is not None:
            conditions.append(_TEACHER_VISIBLE_SCAN_SQL)
            tid = int(user_id)
            params.extend([tid, tid, tid])
        elif role == "student" and user_id is not None:
            conditions.append("h.user_id = ?")
            params.append(int(user_id))
            conditions.append(_HIDDEN_STUDENT_SCAN_SQL)
        else:
            conditions.append("h.user_id IS NULL")

        where_sql = " WHERE " + " AND ".join(conditions)
        cursor.execute(
            f"""
            SELECT h.class_code,
                   COUNT(*) AS total_scans,
                   AVG(h.ai_probability) AS avg_ai,
                   SUM(CASE WHEN h.label = 'AI-generated' THEN 1 ELSE 0 END) AS ai_cnt
            FROM detection_history h
            {where_sql}
            GROUP BY h.class_code;
            """,
            tuple(params),
        )
        summary: Dict[str, Dict[str, Any]] = {}
        for r in cursor.fetchall():
            code = str(r[0] or "").strip()
            if not code:
                continue
            summary[code] = {
                "class_code": code,
                "total_scans": int(r[1] or 0),
                "avg_ai_pct": round(float(r[2] or 0.0) * 100.0, 1),
                "ai_count": int(r[3] or 0),
            }
        return summary


def get_scan_public_verification(scan_id: int) -> Optional[Dict[str, Any]]:
    """
    Lấy thông tin tóm tắt chứng chỉ kiểm định phục vụ cổng Tra Cứu Xác Thực Mã QR / Hash.
    Tuyệt đối KHÔNG trả về nội dung bài viết gốc (full_text) để bảo mật quyền riêng tư học thuật.
    """
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT h.id, h.title, h.language, h.label, h.ai_probability, h.human_probability,
                   h.confidence, h.word_count, h.char_count, h.has_bypass_warning,
                   h.authorship_tier, h.created_at, COALESCE(u.full_name, N'Khách vãng lai') as author_name,
                   h.class_code, h.review_status, h.reviewed_by, h.reviewed_at,
                   sub.teacher_grade
            FROM detection_history h
            LEFT JOIN users u ON h.user_id = u.id
            OUTER APPLY (
                SELECT TOP 1 s.teacher_grade
                FROM assignment_submissions s
                WHERE s.scan_id = h.id
                ORDER BY s.is_latest DESC, s.id DESC
            ) sub
            WHERE h.id = ?;
        """, (scan_id,))
        row = cursor.fetchone()
        if not row:
            return None
        return {
            "id": int(row[0]),
            "title": row[1] or "Tài liệu thẩm định",
            "language": row[2] or "en",
            "verdict": row[3],
            "ai_probability": float(row[4] or 0.0),
            "human_probability": float(row[5] or 0.0),
            "confidence": row[6] or "",
            "word_count": int(row[7] or 0),
            "char_count": int(row[8] or 0),
            "has_bypass_warning": bool(row[9]),
            "authorship_tier": row[10] or "",
            "timestamp": row[11].strftime("%Y-%m-%d %H:%M:%S") if row[11] else "",
            "author_name": row[12] or "Khách vãng lai",
            "class_code": row[13] or "",
            "review_status": row[14] or "",
            "reviewed_by": row[15] or "",
            "reviewed_at": row[16].strftime("%Y-%m-%d %H:%M:%S") if row[16] else "",
            "teacher_grade": row[17] or "",
        }


def delete_scan(scan_id: int, user_id: Optional[int] = None, role: Optional[str] = None) -> bool:
    """Xóa một lượt quét theo phạm vi sở hữu RBAC chặt chẽ (chống xóa chéo giữa các Giảng viên)."""
    with get_connection() as conn:
        cursor = conn.cursor()
        if role == "admin":
            cursor.execute("DELETE FROM detection_history WHERE id = ?;", (scan_id,))
        elif role == "teacher" and user_id is not None:
            tid = int(user_id)
            cursor.execute(
                """
                DELETE h
                FROM detection_history h
                WHERE h.id = ?
                  AND (
                      h.user_id = ?
                      OR EXISTS (SELECT 1 FROM classroom_batches _cb WHERE _cb.id = h.batch_id AND _cb.teacher_id = ?)
                  );
                """,
                (int(scan_id), tid, tid),
            )
        elif role == "student" and user_id is not None:
            cursor.execute("DELETE FROM detection_history WHERE id = ? AND user_id = ?;", (scan_id, user_id))
        else:
            cursor.execute("DELETE FROM detection_history WHERE id = ? AND user_id IS NULL;", (scan_id,))
        conn.commit()
        return cursor.rowcount > 0


def get_statistics(user_id: Optional[int] = None, role: Optional[str] = None) -> Dict[str, Any]:
    """Tính toán thống kê Dashboard theo quyền người dùng trong 1 truy vấn SQL duy nhất."""
    with get_connection() as conn:
        cursor = conn.cursor()
        where_clause = ""
        params = []
        if role == "admin":
            where_clause = ""
        elif role == "teacher" and user_id is not None:
            where_clause = f"WHERE {_TEACHER_VISIBLE_SCAN_SQL}"
            tid = int(user_id)
            params.extend([tid, tid, tid])
        elif role == "student" and user_id is not None:
            where_clause = f"WHERE h.user_id = ? AND {_HIDDEN_STUDENT_SCAN_SQL}"
            params.append(user_id)
        else:
            where_clause = "WHERE h.user_id IS NULL"

        cursor.execute(
            f"""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN h.label = 'AI-generated' THEN 1 ELSE 0 END) AS ai_cnt,
                AVG(h.inference_time_ms) AS avg_time,
                SUM(h.word_count) AS total_words
            FROM detection_history h {where_clause};
            """,
            tuple(params),
        )
        row = cursor.fetchone()
        total = int(row[0] or 0) if row else 0
        if total == 0:
            return {
                "total_scans": 0,
                "ai_count": 0,
                "human_count": 0,
                "ai_percentage": 0.0,
                "avg_inference_time_ms": 0.0,
                "total_words_scanned": 0,
            }

        ai_cnt = int(row[1] or 0)
        avg_time = float(row[2] or 0.0)
        total_words = int(row[3] or 0)

        return {
            "total_scans": total,
            "ai_count": ai_cnt,
            "human_count": total - ai_cnt,
            "ai_percentage": round((ai_cnt / total) * 100, 1),
            "avg_inference_time_ms": round(avg_time, 1),
            "total_words_scanned": total_words,
        }


# ==============================================================================
# 3. QUẢN LÝ ĐỢT CHẤM BÀI LỚP HỌC (CLASSROOM BATCHES)
# ==============================================================================

def create_classroom_batch(teacher_id: int, batch_name: str, class_code: Optional[str] = None) -> int:
    """Tạo một đợt chấm bài lớp học mới trong SQL Server (có thể gắn mã lớp học phần)."""
    clean_name = (batch_name or "Đợt chấm bài lớp học").strip()[:250]
    clean_code = str(class_code).strip()[:60] if class_code and str(class_code).strip() else None
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO classroom_batches (teacher_id, batch_name, class_code)
            OUTPUT INSERTED.id
            VALUES (?, ?, ?);
        """, (teacher_id, clean_name, clean_code))
        batch_id = cursor.fetchone()[0]
        conn.commit()
        return int(batch_id)


def finalize_classroom_batch(
    batch_id: int,
    total_files: int,
    high_risk_count: int,
    moderate_risk_count: int,
    safe_count: int,
    bypass_count: int,
    avg_ai_probability: float,
    similarity_pairs: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """Cập nhật số liệu thống kê tổng hợp và báo cáo trùng lặp chéo sau khi quét xong toàn bộ các tệp của lớp."""
    sim_json = json.dumps(similarity_pairs or [], ensure_ascii=False)
    with get_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE classroom_batches
            SET total_files = ?,
                high_risk_count = ?,
                moderate_risk_count = ?,
                safe_count = ?,
                bypass_count = ?,
                avg_ai_probability = ?,
                similarity_report = ?
            WHERE id = ?;
        """, (
            int(total_files),
            int(high_risk_count),
            int(moderate_risk_count),
            int(safe_count),
            int(bypass_count),
            round(float(avg_ai_probability), 4),
            sim_json,
            int(batch_id),
        ))
        conn.commit()


def _parse_similarity_report(raw_val: Any) -> List[Dict[str, Any]]:
    if not raw_val:
        return []
    if isinstance(raw_val, list):
        return raw_val
    try:
        parsed = json.loads(raw_val)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def get_classroom_batches(teacher_id: Optional[int] = None, limit: int = 30) -> List[Dict[str, Any]]:
    """Lấy danh sách các đợt chấm bài lớp học gần nhất."""
    with get_connection() as conn:
        cursor = conn.cursor()
        base_sql = """
            SELECT b.id, b.teacher_id, u.full_name as teacher_name, b.batch_name,
                   b.total_files, b.high_risk_count, b.moderate_risk_count, b.safe_count,
                   b.bypass_count, b.avg_ai_probability, b.created_at, b.class_code, b.similarity_report
            FROM classroom_batches b
            LEFT JOIN users u ON b.teacher_id = u.id
        """
        if teacher_id is not None:
            cursor.execute(
                base_sql + " WHERE b.teacher_id = ? ORDER BY b.id DESC OFFSET 0 ROWS FETCH NEXT ? ROWS ONLY;",
                (teacher_id, limit),
            )
        else:
            cursor.execute(
                base_sql + " ORDER BY b.id DESC OFFSET 0 ROWS FETCH NEXT ? ROWS ONLY;",
                (limit,),
            )
        rows = cursor.fetchall()
        batches = []
        for r in rows:
            sim_pairs = _parse_similarity_report(r[12])
            batches.append({
                "id": r[0],
                "teacher_id": r[1],
                "teacher_name": r[2] or "Giảng viên",
                "batch_name": r[3],
                "total_files": int(r[4] or 0),
                "high_risk_count": int(r[5] or 0),
                "moderate_risk_count": int(r[6] or 0),
                "safe_count": int(r[7] or 0),
                "bypass_count": int(r[8] or 0),
                "avg_ai_probability": round(float(r[9] or 0.0), 4),
                "created_at": r[10].strftime("%Y-%m-%d %H:%M:%S") if r[10] else "",
                "class_code": r[11] or "",
                "similarity_pair_count": len(sim_pairs),
            })
        return batches


def get_classroom_batch_detail(batch_id: int, teacher_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Lấy thông tin tổng quan đợt chấm kèm danh sách bài sinh viên & báo cáo trùng lặp chéo (chống IDOR)."""
    with get_connection() as conn:
        cursor = conn.cursor()
        if teacher_id is not None:
            cursor.execute("""
                SELECT b.id, b.teacher_id, u.full_name as teacher_name, b.batch_name,
                       b.total_files, b.high_risk_count, b.moderate_risk_count, b.safe_count,
                       b.bypass_count, b.avg_ai_probability, b.created_at, b.class_code, b.similarity_report
                FROM classroom_batches b
                LEFT JOIN users u ON b.teacher_id = u.id
                WHERE b.id = ? AND b.teacher_id = ?;
            """, (batch_id, teacher_id))
        else:
            cursor.execute("""
                SELECT b.id, b.teacher_id, u.full_name as teacher_name, b.batch_name,
                       b.total_files, b.high_risk_count, b.moderate_risk_count, b.safe_count,
                       b.bypass_count, b.avg_ai_probability, b.created_at, b.class_code, b.similarity_report
                FROM classroom_batches b
                LEFT JOIN users u ON b.teacher_id = u.id
                WHERE b.id = ?;
            """, (batch_id,))
        b = cursor.fetchone()
        if not b:
            return None

        cursor.execute("""
            SELECT id, title, student_label, language, label, ai_probability, human_probability,
                   confidence, word_count, perplexity_score, burstiness_score,
                   has_bypass_warning, authorship_tier, risk_level, inference_time_ms, created_at
            FROM detection_history
            WHERE batch_id = ?
            ORDER BY has_bypass_warning DESC, ai_probability DESC, id ASC;
        """, (batch_id,))
        scan_rows = cursor.fetchall()
        submissions = []
        for s in scan_rows:
            ai_prob = float(s[5] or 0.0)
            has_bp = bool(s[11])
            r_level = s[13] or ("high" if (ai_prob >= 0.75 or has_bp) else "moderate" if ai_prob >= 0.45 else "safe")
            submissions.append({
                "scan_id": s[0],
                "title": s[1],
                "student_label": s[2] or s[1],
                "language": s[3] or "en",
                "verdict": s[4],
                "ai_probability": ai_prob,
                "human_probability": float(s[6] or (1.0 - ai_prob)),
                "confidence": s[7],
                "word_count": int(s[8] or 0),
                "perplexity_score": s[9],
                "burstiness_score": s[10],
                "has_bypass_warning": has_bp,
                "authorship_tier": s[12] or "",
                "risk_level": r_level,
                "inference_time_ms": float(s[14] or 0.0),
                "created_at": s[15].strftime("%Y-%m-%d %H:%M:%S") if s[15] else "",
            })

        sim_pairs = _parse_similarity_report(b[12])
        return {
            "id": b[0],
            "teacher_id": b[1],
            "teacher_name": b[2] or "Giảng viên",
            "batch_name": b[3],
            "total_files": int(b[4] or len(submissions)),
            "high_risk_count": int(b[5] or 0),
            "moderate_risk_count": int(b[6] or 0),
            "safe_count": int(b[7] or 0),
            "bypass_count": int(b[8] or 0),
            "avg_ai_probability": round(float(b[9] or 0.0), 4),
            "created_at": b[10].strftime("%Y-%m-%d %H:%M:%S") if b[10] else "",
            "class_code": b[11] or "",
            "similarity_pairs": sim_pairs,
            "similarity_pair_count": len(sim_pairs),
            "submissions": submissions,
        }


def delete_classroom_batch(batch_id: int, teacher_id: Optional[int] = None) -> bool:
    """Xóa một đợt chấm lớp học và gỡ liên kết batch_id khỏi bảng detection_history (chống IDOR)."""
    with get_connection() as conn:
        cursor = conn.cursor()
        if teacher_id is not None:
            cursor.execute("SELECT id FROM classroom_batches WHERE id = ? AND teacher_id = ?;", (batch_id, teacher_id))
            if not cursor.fetchone():
                return False
        cursor.execute("UPDATE detection_history SET batch_id = NULL WHERE batch_id = ?;", (batch_id,))
        if teacher_id is not None:
            cursor.execute("DELETE FROM classroom_batches WHERE id = ? AND teacher_id = ?;", (batch_id, teacher_id))
        else:
            cursor.execute("DELETE FROM classroom_batches WHERE id = ?;", (batch_id,))
        conn.commit()
        return cursor.rowcount > 0


# Tự động khởi tạo database khi import
init_db()
