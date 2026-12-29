"""
Module Xác thực & Quản lý Phiên Người Dùng (JWT Authentication & RBAC)
Đồ án Chuyên ngành Kỹ thuật Phần mềm: Hệ thống Phát hiện Văn bản do LLM sinh (Ensemble PLMs)
"""

import os
import re
import hmac
import html as _html
import hashlib
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any, List, Tuple
import jwt
from fastapi import HTTPException, status, Header, Depends, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

_bearer_scheme = HTTPBearer(auto_error=False)

try:
    from dotenv import load_dotenv
    _BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    load_dotenv(os.path.join(_BASE_DIR, "..", ".env"))
    load_dotenv(os.path.join(_BASE_DIR, ".env"))
except Exception:
    pass

# Khóa bí mật ký JWT (ưu tiên biến môi trường, fallback key mặc định cho môi trường local)
JWT_SECRET_KEY = (os.environ.get("JWT_SECRET_KEY") or "").strip() or "veritext-ai-super-secret-jwt-key-2026-academic-thesis"
JWT_ALGORITHM = "HS256"
JWT_ACCESS_TOKEN_EXPIRE_DAYS = 7  # Token có hiệu lực 7 ngày


def get_google_client_id() -> str:
    """Đọc GOOGLE_CLIENT_ID từ biến môi trường / file .env (bỏ qua giá trị placeholder)."""
    cid = os.environ.get("GOOGLE_CLIENT_ID", "").strip().strip('"').strip("'")
    if not cid or "your_google_client_id" in cid.lower():
        return ""
    return cid


def verify_google_id_token(credential: str) -> Dict[str, Any]:
    """
    Xác thực chữ ký số Google ID Token (Google Identity Services / OAuth 2.0)
    bằng thư viện chính chủ `google-auth`.
    """
    client_id = get_google_client_id()
    if not client_id:
        raise ValueError(
            "Chưa cấu hình GOOGLE_CLIENT_ID trong tệp .env. "
            "Vui lòng dán Google OAuth Client ID vào .env và khởi động lại server."
        )

    from google.oauth2 import id_token as google_id_token
    from google.auth.transport import requests as google_requests

    try:
        idinfo = google_id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            client_id,
            clock_skew_in_seconds=10,
        )
    except Exception as e:
        raise ValueError(f"Google ID Token không hợp lệ hoặc đã hết hạn: {str(e)}")

    if not idinfo.get("email") or not idinfo.get("email_verified", False):
        raise ValueError("Tài khoản Google chưa xác minh địa chỉ email.")

    return {
        "google_id": str(idinfo["sub"]),
        "email": str(idinfo["email"]).strip().lower(),
        "full_name": str(idinfo.get("name") or idinfo["email"].split("@")[0]).strip(),
        "avatar_url": str(idinfo.get("picture") or ""),
    }


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """Tạo mã JWT Access Token với payload chứa ID, email và vai trò người dùng."""
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta if expires_delta else timedelta(days=JWT_ACCESS_TOKEN_EXPIRE_DAYS))

    to_encode.update({
        "exp": expire,
        "iat": now,
    })
    return jwt.encode(to_encode, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Giải mã và xác thực tính hợp lệ của JWT Access Token."""
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        return payload
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        return None


def extract_bearer_token(authorization_header: Optional[str]) -> Optional[str]:
    """Bóc tách Bearer token từ Authorization header."""
    if not authorization_header:
        return None
    parts = authorization_header.strip().split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return authorization_header.strip()


def _resolve_active_user(payload: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Đối chiếu JWT payload với tài khoản thực trong SQL Server (chặn tài khoản bị khóa & đồng bộ quyền mới nhất)."""
    if not payload or payload.get("id") is None:
        return None
    try:
        import database as db

        user = db.get_user_by_id(int(payload["id"]))
        if not user or not user.get("is_active", True):
            return None
        return user
    except Exception:
        return None


async def get_current_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    authorization: Optional[str] = Header(None, alias="Authorization", include_in_schema=False),
) -> Optional[Dict[str, Any]]:
    """
    Dependency FastAPI: Trả về thông tin người dùng nếu có token hợp lệ và tài khoản đang hoạt động.
    Nếu là khách vãng lai (không gửi token), trả về None thay vì báo lỗi.
    """
    token = (credentials.credentials.strip() if credentials and credentials.credentials else None) or extract_bearer_token(authorization)
    if not token:
        return None
    payload = decode_access_token(token)
    return _resolve_active_user(payload)


async def get_current_user(
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user_optional)
) -> Dict[str, Any]:
    """
    Dependency FastAPI: Bắt buộc người dùng phải đăng nhập.
    Ném lỗi 401 Unauthorized nếu chưa đăng nhập hoặc token hết hạn.
    """
    if not current_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại!",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return current_user


async def get_current_user_from_header_or_query(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    authorization: Optional[str] = Header(None, alias="Authorization", include_in_schema=False),
    token: Optional[str] = Query(None, description="Optional JWT token for direct download links"),
) -> Optional[Dict[str, Any]]:
    """Hỗ trợ xác thực qua Header hoặc query ?token= (dùng riêng cho xuất file PDF/Excel trực tiếp)."""
    bearer_tok = credentials.credentials.strip() if credentials and credentials.credentials else None
    raw_token = bearer_tok or extract_bearer_token(authorization) or token
    if not raw_token:
        return None
    payload = decode_access_token(raw_token)
    return _resolve_active_user(payload)


async def get_required_user_from_header_or_query(
    current_user: Optional[Dict[str, Any]] = Depends(get_current_user_from_header_or_query),
) -> Dict[str, Any]:
    """Bắt buộc đăng nhập (qua Header hoặc query ?token=) cho các endpoint xuất báo cáo PDF/Excel."""
    if not current_user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để xuất báo cáo hoặc truy cập lịch sử thẩm định!",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return current_user


def require_role(allowed_roles: List[str]):
    """Kiểm tra phân quyền người dùng (Role-Based Access Control)."""
    async def role_checker(current_user: Dict[str, Any] = Depends(get_current_user)):
        user_role = current_user.get("role", "student")
        if user_role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Quyền truy cập bị từ chối. Tính năng này yêu cầu quyền: {', '.join(allowed_roles)}!",
            )
        return current_user
    return role_checker


AUDIT_CODE_REGEX = re.compile(r"^VT-(\d{1,10})-([0-9A-Fa-f]{8})$")
AUDIT_HMAC_SECRET = os.environ.get("AUDIT_HMAC_SECRET") or JWT_SECRET_KEY


def compute_audit_code(scan_id: int, ai_probability: float, word_count: int) -> str:
    """
    Sinh Mã Chứng Thực Chống Giả Mạo (HMAC-SHA256 rút gọn) từ dữ liệu gốc bất biến trong SQL Server.
    Nếu kẻ gian sửa điểm % AI hoặc số từ trên file PDF rồi giữ nguyên mã VT-..., đối chiếu sẽ phát hiện ngay.
    """
    canonical = f"VERITEXT|{int(scan_id)}|{round(float(ai_probability), 4):.4f}|{int(word_count)}"
    digest = hmac.new(
        AUDIT_HMAC_SECRET.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:8].upper()
    return f"VT-{int(scan_id):06d}-{digest}"


def parse_and_verify_audit_code(audit_code: str, scan_record: Optional[Dict[str, Any]]) -> bool:
    """Kiểm tra chữ ký HMAC-SHA256 của mã chứng thực đối với bản ghi gốc trong SQL Server."""
    if not audit_code or not scan_record:
        return False
    code_clean = audit_code.strip().upper()
    m = AUDIT_CODE_REGEX.match(code_clean)
    if not m:
        return False
    parsed_id = int(m.group(1))
    if parsed_id != int(scan_record.get("id", -1)):
        return False
    normalized_code = f"VT-{parsed_id:06d}-{m.group(2)}"
    expected = compute_audit_code(
        scan_id=parsed_id,
        ai_probability=float(scan_record.get("ai_probability", 0.0)),
        word_count=int(scan_record.get("word_count", 0)),
    )
    return hmac.compare_digest(normalized_code, expected)


# ==============================================================================
# GỬI EMAIL MÃ XÁC NHẬN OTP KHÔI PHỤC MẬT KHẨU (SMTP GMAIL + DỰ PHÒNG CỤC BỘ)
# ==============================================================================

def mask_email_address(email: str) -> str:
    """Che bớt tên email khi hiển thị trên UI (vd: giangvien@veritext.ai -> gi***n@veritext.ai)."""
    raw = (email or "").strip()
    if "@" not in raw:
        return raw
    local, domain = raw.split("@", 1)
    if len(local) <= 2:
        masked_local = local[0] + "*"
    elif len(local) <= 4:
        masked_local = local[0] + "**" + local[-1]
    else:
        masked_local = local[:2] + "***" + local[-1]
    return f"{masked_local}@{domain}"


def get_smtp_config() -> Optional[Dict[str, Any]]:
    """Đọc cấu hình SMTP Gmail từ biến môi trường / .env. Trả về None nếu chưa cấu hình."""
    smtp_email = os.environ.get("SMTP_EMAIL", "").strip()
    smtp_password = os.environ.get("SMTP_APP_PASSWORD", "").strip()
    if (
        not smtp_email
        or not smtp_password
        or "your_email" in smtp_email.lower()
        or "your_app_password" in smtp_password.lower()
    ):
        return None
    smtp_host = os.environ.get("SMTP_HOST", "smtp.gmail.com").strip() or "smtp.gmail.com"
    try:
        smtp_port = int(os.environ.get("SMTP_PORT", "587").strip())
    except ValueError:
        smtp_port = 587
    from_name = os.environ.get("SMTP_FROM_NAME", "VeriText AI").strip() or "VeriText AI"
    return {
        "host": smtp_host,
        "port": smtp_port,
        "email": smtp_email,
        "password": smtp_password,
        "from_name": from_name,
    }


def send_password_reset_otp_email(
    to_email: str,
    full_name: str,
    otp_code: str,
    expires_minutes: int = 10,
) -> Tuple[bool, str]:
    """
    Gửi email chứa mã OTP 6 số đặt lại mật khẩu qua SMTP (Gmail App Password).
    - Nếu đã cấu hình SMTP và gửi thành công -> trả về (True, "smtp").
    - Nếu chưa cấu hình SMTP hoặc không thể kết nối mạng -> in mã OTP ra log server
      và trả về (False, "local_demo") để giao diện hỗ trợ chế độ dự phòng cục bộ.
    """
    cfg = get_smtp_config()
    if not cfg:
        print(
            f"\n[VeriText AI • Local OTP Fallback] Email: {to_email} | "
            f"Mã OTP đặt lại mật khẩu: {otp_code} (hết hạn sau {expires_minutes} phút)\n"
        )
        return False, "local_demo"

    safe_name = (full_name or "Thầy/Cô & Sinh viên").strip()
    safe_name_html = _html.escape(safe_name)
    safe_email_html = _html.escape(to_email)
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"[VeriText AI] Mã xác nhận đặt lại mật khẩu: {otp_code}"
    msg["From"] = f"{cfg['from_name']} <{cfg['email']}>"
    msg["To"] = to_email

    text_body = (
        f"Xin chào {safe_name},\n\n"
        f"Bạn vừa yêu cầu đặt lại mật khẩu cho tài khoản VeriText AI ({to_email}).\n"
        f"Mã xác nhận OTP 6 số của bạn là: {otp_code}\n\n"
        f"Mã có hiệu lực trong {expires_minutes} phút và chỉ dùng được một lần.\n"
        f"Nếu bạn không thực hiện yêu cầu này, vui lòng bỏ qua email này.\n\n"
        f"Trân trọng,\nVeriText AI"
    )
    html_body = f"""<!DOCTYPE html>
<html lang="vi">
<body style="margin:0;padding:24px;background:#f4f5f7;font-family:Inter,Segoe UI,Arial,sans-serif;color:#111827;">
  <div style="max-width:460px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;border-radius:12px;padding:28px;">
    <div style="font-size:15px;font-weight:700;color:#111827;margin-bottom:14px;">VeriText AI</div>
    <p style="font-size:14px;line-height:1.6;margin:0 0 12px;">Xin chào <strong>{safe_name_html}</strong>,</p>
    <p style="font-size:14px;line-height:1.6;color:#4b5563;margin:0 0 18px;">
      Hệ thống nhận được yêu cầu đặt lại mật khẩu cho tài khoản <strong>{safe_email_html}</strong>.
      Vui lòng nhập mã xác nhận 6 số bên dưới để tạo mật khẩu mới:
    </p>
    <div style="text-align:center;padding:16px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;margin:0 0 18px;">
      <span style="font-family:Consolas,Menlo,monospace;font-size:28px;font-weight:700;letter-spacing:8px;color:#111827;">{otp_code}</span>
    </div>
    <p style="font-size:12.5px;line-height:1.55;color:#6b7280;margin:0;">
      Mã này có hiệu lực trong <strong>{expires_minutes} phút</strong> (tối đa 5 lần nhập sai).
      Nếu bạn không yêu cầu đặt lại mật khẩu, hãy bỏ qua email này.
    </p>
  </div>
</body>
</html>"""

    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        with smtplib.SMTP(cfg["host"], cfg["port"], timeout=10) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(cfg["email"], cfg["password"])
            server.sendmail(cfg["email"], [to_email], msg.as_string())
        return True, "smtp"
    except Exception as e:
        print(
            f"\n[VeriText AI • SMTP Warning] Không gửi được email tới {to_email} ({e}). "
            f"Chuyển sang mã OTP cục bộ: {otp_code}\n"
        )
        return False, "local_demo"
