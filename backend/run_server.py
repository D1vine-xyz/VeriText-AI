"""
Script Khởi chạy Máy chủ và Tự động Bật Trình duyệt khi Mô hình Đã Sẵn Sàng
Đồ án Chuyên ngành Kỹ thuật Phần mềm: VeriText AI v4 (Hybrid Ensemble EN/VI — 8 mô hình)
"""

import os
import sys
import json
import time
import socket
import threading
import webbrowser
import urllib.request
from typing import Optional
import uvicorn

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

# Đảm bảo in tiếng Việt UTF-8 chuẩn trên Windows Console
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Đảm bảo thư mục chứa script luôn có trong sys.path và làm working directory
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, ".."))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)
os.chdir(CURRENT_DIR)

if load_dotenv is not None:
    env_path = os.path.join(PROJECT_ROOT, ".env")
    if os.path.exists(env_path):
        load_dotenv(env_path)


def detect_lan_ipv4() -> Optional[str]:
    """
    Phát hiện địa chỉ IPv4 mạng LAN nội bộ để thiết bị Mobile (Expo Go) kết nối qua Wi-Fi.
    Không gửi gói tin ra Internet; trả về None an toàn khi máy đang ngoại tuyến.
    """
    sock: Optional[socket.socket] = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.5)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
        return None
    except Exception:
        return None
    finally:
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass


def wait_and_open_browser(port: int = 8000, max_wait_sec: int = 90):
    """
    Tiến trình ngầm liên tục kiểm tra endpoint /health qua 127.0.0.1 (tránh proxy hệ thống / delay IPv6).
    Chỉ khi toàn bộ 8 mô hình Hybrid v4 đã nạp xong và server phản hồi ready=True, trình duyệt mới tự mở.
    """
    display_url = f"http://localhost:{port}"
    health_url = f"http://127.0.0.1:{port}/health"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    start_time = time.time()
    opened = False

    while time.time() - start_time < max_wait_sec:
        time.sleep(1.0)
        try:
            with opener.open(health_url, timeout=1.5) as response:
                if response.status == 200:
                    payload = json.loads(response.read().decode("utf-8", errors="ignore") or "{}")
                    if not payload.get("ready"):
                        continue
                    device_str = payload.get("device", "unknown")
                    lan_ip = detect_lan_ipv4()
                    mobile_lan_url = f"http://{lan_ip}:{port}" if lan_ip else None
                    time.sleep(0.3)
                    print("\n" + "=" * 70)
                    print("  [v] SERVER ĐÃ SẴN SÀNG! ĐANG TỰ ĐỘNG MỞ TRÌNH DUYỆT...")
                    print(f"  [*] Thiết bị suy luận          : {device_str}")
                    print(f"  [*] Trang Giới thiệu (Showcase): {display_url}/")
                    print(f"  [*] Trạm Thẩm định (Workspace) : {display_url}/workspace")
                    print(f"  [*] Tài liệu API Swagger       : {display_url}/docs")
                    if mobile_lan_url:
                        print(f"  [*] Mobile LAN (Wi-Fi)         : {mobile_lan_url}")
                    else:
                        print("  [*] Mobile LAN (Wi-Fi)         : Không phát hiện IP LAN (ngoại tuyến)")
                    print(f"  [*] Mobile USB (ADB Reverse)   : adb reverse tcp:{port} tcp:{port} -> {display_url}")
                    print("=" * 70 + "\n")
                    webbrowser.open(display_url)
                    opened = True
                    break
        except Exception:
            # Server đang trong quá trình nạp mô hình, tiếp tục chờ
            pass

    if not opened:
        print(f"\n[!] Lưu ý: Bạn có thể tự mở trình duyệt và truy cập: {display_url}")


def main():
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "0.0.0.0")

    print("\n" + "=" * 70)
    print("  KHỞI ĐỘNG HỆ THỐNG VERITEXT AI v4 (FASTAPI + SONG NGỮ EN / VI)")
    print("======================================================================")
    print("[*] Đang nạp 8 mô hình Hybrid v4 (EN: BERT/RoBERTa/Longformer/GPT-2; VI: PhoBERT/Anchor/XLM-R/GPT-2)...")
    print("[*] Chế độ khởi động Offline-Ready từ checkpoint cục bộ...")
    print("======================================================================\n")

    threading.Thread(target=wait_and_open_browser, args=(port,), daemon=True).start()
    uvicorn.run("api:app", host=host, port=port, reload=False, log_level="info")


if __name__ == "__main__":
    main()
