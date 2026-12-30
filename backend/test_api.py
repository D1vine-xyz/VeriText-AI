"""
Unit & Integration Test Suite cho FastAPI Backend Server & Web Application
Đồ án Chuyên ngành Kỹ thuật Phần mềm (Chủ đề 6)
Kiểm thử toàn bộ endpoints:
- GET  /                           : Phục vụ Web Dashboard HTML
- GET  /health                    : Kiểm tra trạng thái server & models
- POST /api/v1/detect             : Dự đoán văn bản đơn lẻ
- POST /api/v1/detect/sentences   : Phân tích cấp câu (AI Hotspots)
- POST /api/v1/detect/web         : Phân tích từ Web Dashboard
- POST /api/v1/detect/upload      : Tải tệp tài liệu (.txt, .docx, .pdf)
- POST /api/v1/detect/batch       : Dự đoán hàng loạt
- GET  /api/v1/history            : Nhật ký lịch sử thẩm định
- GET  /api/v1/history/{id}       : Chi tiết lượt thẩm định
- GET  /api/v1/stats              : Chỉ số KPI Dashboard
- GET  /api/v1/report/pdf/{id}    : Tải báo cáo PDF
- DELETE /api/v1/history/{id}     : Xóa bản ghi lịch sử
"""

import os
import sys
import io
import unittest

# Đảm bảo đường dẫn backend luôn có trong sys.path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from fastapi.testclient import TestClient
from api import app


class TestDetectionAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        print("\n[*] Đang khởi động TestClient và nạp mô hình vào Lifespan...")
        cls.client_cm = TestClient(app)
        cls.client = cls.client_cm.__enter__()
        login_res = cls.client.post("/api/v1/auth/login", json={
            "email": "giangvien@veritext.ai", "password": "123456"
        })
        cls.teacher_token = login_res.json().get("access_token", "")
        cls.teacher_headers = {"Authorization": f"Bearer {cls.teacher_token}"}

    @classmethod
    def tearDownClass(cls):
        print("\n[*] Đang đóng TestClient...")
        cls.client_cm.__exit__(None, None, None)

    def test_01_root_endpoint_dashboard(self):
        """Kiểm tra endpoint gốc GET / (Showcase), GET /workspace (Dashboard) và chuyển hướng QR /?verify=..."""
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers.get("content-type", ""))
        self.assertEqual(response.headers.get("x-content-type-options"), "nosniff")
        self.assertIn("VeriText AI", response.text)

        ws_resp = self.client.get("/workspace")
        self.assertEqual(ws_resp.status_code, 200)
        self.assertIn("text/html", ws_resp.headers.get("content-type", ""))
        self.assertIn("VeriText AI", ws_resp.text)

        redir = self.client.get("/?verify=VT-000001-12345678", follow_redirects=False)
        self.assertEqual(redir.status_code, 307)
        self.assertEqual(redir.headers.get("location"), "/workspace?verify=VT-000001-12345678")

    def test_02_health_endpoint(self):
        """Kiểm tra endpoint sức khỏe GET /health (đủ 8 mô hình Hybrid v4)"""
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "healthy")
        self.assertTrue(data["ready"])
        self.assertEqual(data["version"], "4.0.0")
        self.assertTrue(data["models_loaded"]["bert"])
        self.assertTrue(data["models_loaded"]["roberta"])
        self.assertTrue(data["models_loaded"]["longformer"])
        self.assertTrue(data["models_loaded"]["phobert"])
        if data.get("engine") == "hybrid_v4":
            self.assertEqual(data["models_count"], 8)
            self.assertTrue(data["models_loaded"]["phobert_v3_anchor"])
            self.assertTrue(data["models_loaded"]["xlmr"])
            self.assertTrue(data["models_loaded"]["gpt2_en"])
            self.assertTrue(data["models_loaded"]["gpt2_vi"])
            self.assertTrue(data["models_loaded"]["vi_hybrid_stacking"])
        self.assertIsNotNone(data["ensemble_weights"])

    def test_03_detect_endpoint(self):
        """Kiểm tra phân tích đoạn văn POST /api/v1/detect"""
        ai_sample = (
            "Artificial intelligence models have demonstrated notable capabilities in generating sophisticated text. "
            "These pre-trained architectures capture intricate syntactic and semantic structures across diverse linguistic domains."
        )
        response = self.client.post("/api/v1/detect", json={
            "text": ai_sample,
            "threshold": 0.5,
            "detailed": True,
        })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("label", data)
        self.assertIn("ai_probability", data)
        self.assertIn("confidence", data)
        self.assertIn("model_breakdown", data)

    def test_04_detect_sentences_and_db_save(self):
        """Kiểm tra phân tích cấp câu POST /api/v1/detect/sentences (đã đăng nhập) và lưu vào SQL Server"""
        paragraph = (
            "Yesterday afternoon, I went to the park and enjoyed walking my dog. "
            "Meanwhile, large language models are transforming modern digital content creation with high fluency. "
            "It was a sunny and pleasant day overall."
        )
        response = self.client.post(
            "/api/v1/detect/sentences",
            json={"text": paragraph, "threshold": 0.5},
            headers=self.teacher_headers,
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNotNone(data["scan_id"])
        self.assertTrue(data["saved_by_user"])
        self.assertIn("overall", data)
        self.assertIn("sentences", data)
        self.assertGreaterEqual(len(data["sentences"]), 2)

        # Lưu lại scan_id để test tải PDF
        self.__class__.last_scan_id = data["scan_id"]

    def test_05_upload_text_file(self):
        """Kiểm tra tiếp nhận tệp tải lên POST /api/v1/detect/upload ở chế độ Khách (như Extension — không lưu rác DB)"""
        content = (
            "The quick brown fox jumps over the lazy dog. "
            "Artificial neural networks are computational models inspired by biological neural systems in the brain. "
            "They learn complex representations through iterative backpropagation."
        )
        file_bytes = io.BytesIO(content.encode("utf-8"))
        response = self.client.post(
            "/api/v1/detect/upload",
            files={"file": ("test_essay.txt", file_bytes, "text/plain")},
            data={"threshold": 0.5},
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["guest_mode"])
        self.assertIsNone(data["scan_id"])
        self.assertFalse(data["saved_by_user"])
        self.assertEqual(data["filename"], "test_essay.txt")
        self.assertIn("overall", data)
        self.assertIn("xai_metrics", data)

    def test_06_get_history_and_stats(self):
        """Kiểm tra truy xuất lịch sử và thống kê KPI (yêu cầu đăng nhập)"""
        stats_res = self.client.get("/api/v1/stats", headers=self.teacher_headers)
        self.assertEqual(stats_res.status_code, 200)
        stats = stats_res.json()
        self.assertIn("total_scans", stats)
        self.assertGreaterEqual(stats["total_scans"], 1)

        hist_res = self.client.get("/api/v1/history?limit=10", headers=self.teacher_headers)
        self.assertEqual(hist_res.status_code, 200)
        hist = hist_res.json()
        self.assertIn("history", hist)
        self.assertGreaterEqual(len(hist["history"]), 1)

    def test_07_export_pdf_report(self):
        """Kiểm tra sinh và tải báo cáo PDF GET /api/v1/report/pdf/{scan_id} (yêu cầu đăng nhập)"""
        scan_id = getattr(self.__class__, "last_scan_id", 1)
        response = self.client.get(f"/api/v1/report/pdf/{scan_id}", headers=self.teacher_headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("content-type"), "application/pdf")
        self.assertGreater(len(response.content), 1000)
        self.client.delete(f"/api/v1/history/{scan_id}", headers=self.teacher_headers)

    def test_08_batch_detect(self):
        """Kiểm tra phân tích hàng loạt POST /api/v1/detect/batch"""
        texts = [
            "This is the first simple short test sentence.",
            "Deep neural networks continue to excel in complex classification benchmarks across natural language processing."
        ]
        response = self.client.post("/api/v1/detect/batch", json={
            "texts": texts,
            "threshold": 0.5,
        })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["total_items"], 2)

    def test_09_vietnamese_detection(self):
        """Kiểm tra nhận diện và định tuyến văn bản Tiếng Việt qua PhoBERT"""
        vi_sample = (
            "Trí tuệ nhân tạo ngày nay đang đóng vai trò then chốt trong sự phát triển của công nghệ toàn cầu. "
            "Các mô hình xử lý ngôn ngữ tự nhiên hiện đại có khả năng tiếp nhận và xử lý lượng thông tin khổng lồ."
        )
        response = self.client.post("/api/v1/detect", json={
            "text": vi_sample,
            "threshold": 0.5,
            "detailed": True,
        })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["language"], "vi")
        self.assertIn("PhoBERT", data["detected_model"])
        self.assertIn("ai_probability", data)

    def test_10_vietnamese_sentence_analysis(self):
        """Kiểm tra bóc tách cấp câu Tiếng Việt và lưu CSDL"""
        vi_paragraph = (
            "Bộ Giáo dục và Đào tạo vừa công bố phương án thi tốt nghiệp trung học phổ thông mới. "
            "Học sinh sẽ thi hai môn bắt buộc và hai môn tự chọn theo định hướng nghề nghiệp cá nhân."
        )
        response = self.client.post(
            "/api/v1/detect/sentences",
            json={"text": vi_paragraph, "threshold": 0.5},
            headers=self.teacher_headers,
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["overall"]["language"], "vi")
        self.assertGreaterEqual(len(data["sentences"]), 2)

        # Kiểm tra xuất PDF tiếng Việt có lưu full_text và XML escape an toàn
        vi_scan_id = data["scan_id"]
        pdf_res = self.client.get(f"/api/v1/report/pdf/{vi_scan_id}", headers=self.teacher_headers)
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res.headers.get("content-type"), "application/pdf")
        self.client.delete(f"/api/v1/history/{vi_scan_id}", headers=self.teacher_headers)

    def test_11_auth_rbac_pdf_and_language_routing_guard(self):
        """Kiểm tra đăng nhập RBAC, cô lập PDF/History, lưu full_text và chặn nhận nhầm ngôn ngữ"""
        # 1. Đăng nhập sinh viên & giảng viên
        s_res = self.client.post("/api/v1/auth/login", json={
            "email": "sinhvien@veritext.ai", "password": "123456"
        })
        self.assertEqual(s_res.status_code, 200)
        s_token = s_res.json()["access_token"]

        t_res = self.client.post("/api/v1/auth/login", json={
            "email": "giangvien@veritext.ai", "password": "123456"
        })
        self.assertEqual(t_res.status_code, 200)
        t_token = t_res.json()["access_token"]

        # 2. Quét văn bản tiếng Anh có chứa tên riêng tiếng Việt & ký tự XML (<tag> & symbol)
        en_with_vn_name = (
            "Research by Dr. Nguyễn shows that transformer models with <attention> & self-regulation "
            "produce remarkably consistent syntactic structures across academic essays."
        )
        scan_res = self.client.post(
            "/api/v1/detect/web",
            json={"text": en_with_vn_name, "threshold": 0.5, "title": "Paper <A> & B"},
            headers={"Authorization": f"Bearer {t_token}"},
        )
        self.assertEqual(scan_res.status_code, 200)
        scan_data = scan_res.json()
        # Phải giữ đúng tuyến Tiếng Anh dù có 1 từ 'Nguyễn'
        self.assertEqual(scan_data["overall"]["language"], "en")
        teacher_scan_id = scan_data["scan_id"]

        # 3. Sinh viên & Khách (chưa đăng nhập) KHÔNG được xem chi tiết, tải PDF hoặc xóa bài riêng của giảng viên
        s_detail = self.client.get(
            f"/api/v1/history/{teacher_scan_id}",
            headers={"Authorization": f"Bearer {s_token}"},
        )
        self.assertEqual(s_detail.status_code, 404)

        s_pdf = self.client.get(
            f"/api/v1/report/pdf/{teacher_scan_id}",
            headers={"Authorization": f"Bearer {s_token}"},
        )
        self.assertEqual(s_pdf.status_code, 404)

        g_detail = self.client.get(f"/api/v1/history/{teacher_scan_id}")
        self.assertEqual(g_detail.status_code, 401)

        g_pdf = self.client.get(f"/api/v1/report/pdf/{teacher_scan_id}")
        self.assertEqual(g_pdf.status_code, 401)

        g_del = self.client.delete(f"/api/v1/history/{teacher_scan_id}")
        self.assertEqual(g_del.status_code, 401)

        # 4. Giảng viên xem được full_text và tải được PDF (kể cả chứa ký tự < > &)
        t_detail = self.client.get(
            f"/api/v1/history/{teacher_scan_id}",
            headers={"Authorization": f"Bearer {t_token}"},
        )
        self.assertEqual(t_detail.status_code, 200)
        detail_json = t_detail.json()
        self.assertEqual(detail_json["full_text"], en_with_vn_name)
        self.assertEqual(detail_json["title"], "Paper <A> & B")

        t_pdf = self.client.get(
            f"/api/v1/report/pdf/{teacher_scan_id}",
            headers={"Authorization": f"Bearer {t_token}"},
        )
        self.assertEqual(t_pdf.status_code, 200)
        self.assertEqual(t_pdf.headers.get("content-type"), "application/pdf")

        # 5. Dọn bản ghi test để giữ sạch DB
        del_res = self.client.delete(
            f"/api/v1/history/{teacher_scan_id}",
            headers={"Authorization": f"Bearer {t_token}"},
        )
        self.assertEqual(del_res.status_code, 200)

    def test_12_forensics_bypass_filters_and_xai_pdf(self):
        """Kiểm tra toàn luồng Giai đoạn 1: Anti-Bypass + Lọc Tài liệu tham khảo + XAI + Lưu SQL + Xuất PDF."""
        poisoned_vi = (
            "Trí\u200b tuệ\u200b nhân t\u0430o đóng v\u0430i trò then chốt trong bối cảnh hiện nay. "
            "Không thể phủ nhận rằng các mô hình ngôn ngữ lớn mang lại nhiều lợi ích vượt trội. "
            "Tóm lại, việc xây dựng hệ thống kiểm định là vô cùng cấp thiết.\n\n"
            "Tài liệu tham khảo:\n"
            "[1] Vaswani et al. (2017). Attention Is All You Need."
        )
        res = self.client.post("/api/v1/detect/web", json={
            "text": poisoned_vi,
            "threshold": 0.5,
            "strictness_preset": "strict",
            "filter_quotes": True,
            "filter_references": True,
            "title": "Test Phase 1 Bypass & XAI",
        }, headers=self.teacher_headers)
        self.assertEqual(res.status_code, 200)
        data = res.json()

        # 1. Anti-Bypass phải bật cảnh báo
        self.assertTrue(data["bypass_report"]["has_bypass_warning"])
        self.assertGreaterEqual(data["bypass_report"]["zero_width_count"], 2)
        self.assertGreaterEqual(data["bypass_report"]["homoglyph_count"], 2)

        # 2. Bộ lọc học thuật phải cắt mục Tài liệu tham khảo
        self.assertTrue(data["filter_report"]["references_stripped"])

        # 3. Preset strict phải đặt threshold = 0.30
        self.assertAlmostEqual(data["overall"]["threshold_used"], 0.30)

        # 4. XAI metrics & 4-tier authorship phải đầy đủ
        self.assertIn("burstiness_score", data["xai_metrics"])
        self.assertIn("perplexity_score", data["xai_metrics"])
        self.assertGreaterEqual(data["xai_metrics"]["ai_cliche_count"], 3)
        self.assertIn(data["authorship_tier"]["code"], ("AI_PURE", "HYBRID_MIXED", "AI_ASSISTED", "HUMAN_PURE"))

        # 5. Đọc lại từ SQL Server và xuất PDF có chứa XAI + Anti-Bypass
        scan_id = data["scan_id"]
        detail = self.client.get(f"/api/v1/history/{scan_id}", headers=self.teacher_headers).json()
        self.assertTrue(detail["has_bypass_warning"])
        self.assertIsNotNone(detail["burstiness_score"])
        self.assertIsNotNone(detail["perplexity_score"])
        self.assertIsNotNone(detail["xai_metrics"])

        pdf_res = self.client.get(f"/api/v1/report/pdf/{scan_id}", headers=self.teacher_headers)
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res.headers.get("content-type"), "application/pdf")
        self.assertGreater(len(pdf_res.content), 2000)

        # Dọn bản ghi test
        self.client.delete(f"/api/v1/history/{scan_id}", headers=self.teacher_headers)

    def test_13_classroom_batch_zip_rbac_and_excel_export(self):
        """Kiểm tra toàn luồng Giai đoạn 2: Chặn Sinh viên (403), Giảng viên chấm .ZIP, lưu SQL & Xuất Excel/CSV."""
        import zipfile

        # 1. Lấy token Sinh viên và Giảng viên
        s_token = self.client.post("/api/v1/auth/login", json={
            "email": "sinhvien@veritext.ai", "password": "123456"
        }).json()["access_token"]
        t_token = self.client.post("/api/v1/auth/login", json={
            "email": "giangvien@veritext.ai", "password": "123456"
        }).json()["access_token"]

        # Tạo 1 file .ZIP mẫu 2 bài nộp (1 bài cài ký tự ẩn Bypass, 1 bài tự viết)
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w") as zf:
            zf.writestr(
                "22110001_SV_Bypass.txt",
                "Trí\u200b tuệ\u200b nhân t\u0430o đóng v\u0430i trò then chốt trong bối cảnh hiện nay. Không thể phủ nhận lợi ích vượt trội.".encode("utf-8"),
            )
            zf.writestr(
                "22110002_SV_Human.txt",
                "Last weekend my friends and I went hiking near the lake and cooked instant noodles by the trail.".encode("utf-8"),
            )
        zip_bytes = zip_buf.getvalue()

        # 2. Sinh viên gọi API chấm lớp học phải bị từ chối 403 Forbidden
        s_resp = self.client.post(
            "/api/v1/classroom/batch-scan",
            files=[("files", ("test_lop.zip", io.BytesIO(zip_bytes), "application/zip"))],
            data={"batch_name": "Unauthorized Batch"},
            headers={"Authorization": f"Bearer {s_token}"},
        )
        self.assertEqual(s_resp.status_code, 403)

        # 3. Giảng viên chấm file .ZIP thành công
        t_resp = self.client.post(
            "/api/v1/classroom/batch-scan",
            files=[("files", ("test_lop.zip", io.BytesIO(zip_bytes), "application/zip"))],
            data={"batch_name": "K16 Test Batch", "strictness_preset": "balanced", "filter_references": "true"},
            headers={"Authorization": f"Bearer {t_token}"},
        )
        self.assertEqual(t_resp.status_code, 200)
        b_data = t_resp.json()["batch"]
        batch_id = b_data["id"]
        self.assertEqual(b_data["total_files"], 2)
        self.assertGreaterEqual(b_data["bypass_count"], 1)
        self.assertEqual(len(b_data["submissions"]), 2)
        # Bài dính bypass phải được xếp lên đầu danh sách rủi ro
        self.assertTrue(b_data["submissions"][0]["has_bypass_warning"])

        # 4. Xuất Excel (.xlsx) và CSV (.csv) thành công với token Giảng viên
        xlsx_res = self.client.get(
            f"/api/v1/classroom/batches/{batch_id}/export?format=xlsx",
            headers={"Authorization": f"Bearer {t_token}"},
        )
        self.assertEqual(xlsx_res.status_code, 200)
        self.assertTrue(xlsx_res.content[:2] == b"PK")

        csv_res = self.client.get(
            f"/api/v1/classroom/batches/{batch_id}/export?format=csv",
            headers={"Authorization": f"Bearer {t_token}"},
        )
        self.assertEqual(csv_res.status_code, 200)
        self.assertTrue(csv_res.content.startswith(b"\xef\xbb\xbf"))

        # 5. Sinh viên không được xuất bảng điểm Excel (403)
        s_export = self.client.get(
            f"/api/v1/classroom/batches/{batch_id}/export?format=xlsx",
            headers={"Authorization": f"Bearer {s_token}"},
        )
        self.assertEqual(s_export.status_code, 403)

        # 6. Dọn sạch đợt test và 2 bản ghi scan con
        for sub in b_data["submissions"]:
            self.client.delete(f"/api/v1/history/{sub['scan_id']}", headers={"Authorization": f"Bearer {t_token}"})
        del_batch = self.client.delete(
            f"/api/v1/classroom/batches/{batch_id}",
            headers={"Authorization": f"Bearer {t_token}"},
        )
        self.assertEqual(del_batch.status_code, 200)

    def test_14_complete_auth_profile_password_and_google_oauth(self):
        """Kiểm tra toàn diện Đăng ký (confirm_password, email validation), Đổi mật khẩu, Cập nhật hồ sơ & Google OAuth."""
        from unittest.mock import patch
        import database as db_mod

        # 1. Kiểm tra /api/v1/auth/config
        cfg = self.client.get("/api/v1/auth/config")
        self.assertEqual(cfg.status_code, 200)
        self.assertIn("google_enabled", cfg.json())

        # 2. Đăng ký sai confirm_password -> 400
        bad_reg = self.client.post("/api/v1/auth/register", json={
            "email": "test_auth_user@veritext.ai",
            "password": "Password123!",
            "confirm_password": "MismatchPassword",
            "full_name": "Test Auth User",
            "role": "student",
        })
        self.assertEqual(bad_reg.status_code, 400)

        # 3. Đăng ký hợp lệ
        test_email = "test_auth_complete@veritext.ai"
        with db_mod.get_connection() as conn:
            conn.cursor().execute("DELETE FROM users WHERE email IN (?, ?);", (test_email, "google_demo@gmail.com"))
            conn.commit()

        reg = self.client.post("/api/v1/auth/register", json={
            "email": test_email,
            "password": "OldPassword123",
            "confirm_password": "OldPassword123",
            "full_name": "Nguyen Test User",
            "role": "student",
        })
        self.assertEqual(reg.status_code, 200)
        token = reg.json()["access_token"]

        # 4. Cập nhật hồ sơ mở rộng (họ tên, vai trò, avatar, trường/lớp, danh sách lớp quản lý) -> trả JWT mới
        # Chặn Stored XSS qua SVG hoặc ký tự thoát attribute trong avatar_url
        bad_svg = self.client.put(
            "/api/v1/auth/profile",
            json={"avatar_url": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(bad_svg.status_code, 400)
        bad_attr = self.client.put(
            "/api/v1/auth/profile",
            json={"avatar_url": 'https://example.com/a" onerror="alert(1)'},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(bad_attr.status_code, 400)

        # 4b. RBAC: Chặn sinh viên tự leo thang đặc quyền lên giảng viên qua PUT /api/v1/auth/profile
        escalate_res = self.client.put(
            "/api/v1/auth/profile",
            json={"role": "teacher"},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(escalate_res.status_code, 403)

        upd = self.client.put(
            "/api/v1/auth/profile",
            json={
                "full_name": "TS. Nguyen Updated",
                "school_name": "ĐH Công nghệ Thông tin",
                "department_name": "Khoa Kỹ thuật Phần mềm",
                "academic_code": "SV-999",
                "class_name": "K16-SE",
                "default_preset": "strict",
                "avatar_url": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==",
                "managed_classes": [
                    {"code": "SE347", "name": "Kỹ thuật Phần mềm", "semester": "HK1 2026-2027", "student_count": 45, "preset": "strict"}
                ],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(upd.status_code, 200)
        u_upd = upd.json()["user"]
        self.assertEqual(u_upd["full_name"], "TS. Nguyen Updated")
        self.assertEqual(u_upd["role"], "student")
        self.assertEqual(u_upd["school_name"], "ĐH Công nghệ Thông tin")
        self.assertEqual(u_upd["academic_code"], "SV-999")
        self.assertEqual(len(u_upd["managed_classes"]), 1)
        self.assertEqual(u_upd["managed_classes"][0]["code"], "SE347")
        self.assertEqual(u_upd["default_preset"], "strict")
        token = upd.json()["access_token"]

        # 5. Đổi mật khẩu -> sai mật khẩu cũ phải báo 400, đúng mật khẩu cũ phải thành công
        bad_pwd = self.client.post(
            "/api/v1/auth/change-password",
            json={"old_password": "WrongOldPassword", "new_password": "NewPassword456!"},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(bad_pwd.status_code, 400)

        ok_pwd = self.client.post(
            "/api/v1/auth/change-password",
            json={"old_password": "OldPassword123", "new_password": "NewPassword456!"},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(ok_pwd.status_code, 200)

        # Đăng nhập lại bằng mật khẩu mới
        relogin = self.client.post("/api/v1/auth/login", json={
            "email": test_email, "password": "NewPassword456!"
        })
        self.assertEqual(relogin.status_code, 200)

        # 6. Kiểm tra luồng Google OAuth 2.0 (mock verify_google_id_token)
        mock_google_payload = {
            "google_id": "google-sub-123456789",
            "email": "google_demo@gmail.com",
            "full_name": "Google Demo User",
            "avatar_url": "https://lh3.googleusercontent.com/a/demo-avatar",
        }
        with patch("auth.verify_google_id_token", return_value=mock_google_payload):
            g_res = self.client.post("/api/v1/auth/google", json={
                "credential": "fake.valid.google.jwt.token",
                "role": "teacher",
            })
            self.assertEqual(g_res.status_code, 200)
            g_user = g_res.json()["user"]
            self.assertEqual(g_user["email"], "google_demo@gmail.com")
            self.assertEqual(g_user["auth_provider"], "google")
            self.assertTrue(g_user["is_google_linked"])
            self.assertEqual(g_user["avatar_url"], mock_google_payload["avatar_url"])

        # Dọn 2 tài khoản test khỏi SQL Server
        with db_mod.get_connection() as conn:
            conn.cursor().execute("DELETE FROM users WHERE email IN (?, ?);", (test_email, "google_demo@gmail.com"))
            conn.commit()

    def test_15_extension_jwt_sync_and_demo_zip_e2e(self):
        """Kiểm tra toàn luồng Giai đoạn 3 (Extension JWT sync thật/giả) và chấm thử bộ Demo ZIP thật của Giai đoạn 2."""
        t_token = self.client.post("/api/v1/auth/login", json={
            "email": "giangvien@veritext.ai", "password": "123456"
        }).json()["access_token"]

        # 1. Chrome Extension gửi token hợp lệ -> saved_by_user = True
        ext_ok = self.client.post(
            "/api/v1/detect/sentences",
            json={
                "text": "Trí tuệ nhân tạo đang hỗ trợ rất lớn trong phân tích văn bản học thuật hiện đại.",
                "threshold": 0.5,
                "title": "[LMS/Web] Bài nộp Moodle K16",
            },
            headers={"Authorization": f"Bearer {t_token}"},
        )
        self.assertEqual(ext_ok.status_code, 200)
        ok_data = ext_ok.json()
        self.assertTrue(ok_data["saved_by_user"])
        self.assertIn("Hoàng Văn Thầy", ok_data["saved_user_name"])
        self.client.delete(f"/api/v1/history/{ok_data['scan_id']}", headers={"Authorization": f"Bearer {t_token}"})

        # 2. Chrome Extension gửi token giả/hết hạn -> fallback khách an toàn & saved_by_user = False
        ext_expired = self.client.post(
            "/api/v1/detect/sentences",
            json={
                "text": "This paragraph verifies expired token fallback behavior for Chrome Extension.",
                "threshold": 0.5,
            },
            headers={"Authorization": "Bearer invalid.expired.jwt.token"},
        )
        self.assertEqual(ext_expired.status_code, 200)
        exp_data = ext_expired.json()
        self.assertFalse(exp_data["saved_by_user"])
        self.assertTrue(exp_data["guest_mode"])
        self.assertIsNone(exp_data["scan_id"])

        # 3. Chấm toàn bộ file Demo ZIP thật (docs/demo_samples/Lop_K16_TieuLuan_Demo.zip)
        demo_zip_path = os.path.abspath(os.path.join(BASE_DIR, "..", "docs", "demo_samples", "Lop_K16_TieuLuan_Demo.zip"))
        if os.path.exists(demo_zip_path):
            with open(demo_zip_path, "rb") as f:
                z_res = self.client.post(
                    "/api/v1/classroom/batch-scan",
                    files=[("files", ("Lop_K16_TieuLuan_Demo.zip", f, "application/zip"))],
                    data={"batch_name": "E2E Demo ZIP Audit", "strictness_preset": "balanced"},
                    headers={"Authorization": f"Bearer {t_token}"},
                )
            self.assertEqual(z_res.status_code, 200)
            batch = z_res.json()["batch"]
            self.assertGreaterEqual(batch["total_files"], 5)
            self.assertGreaterEqual(batch["bypass_count"], 1)
            # Dọn sạch sau test
            for sub in batch["submissions"]:
                self.client.delete(f"/api/v1/history/{sub['scan_id']}", headers={"Authorization": f"Bearer {t_token}"})
            self.client.delete(f"/api/v1/classroom/batches/{batch['id']}", headers={"Authorization": f"Bearer {t_token}"})

    def test_16_sliding_window_long_essay_qr_verify_and_history_filters(self):
        """Kiểm tra Sliding-Window bài dài (>256 tokens), chống chấm oan tiêu đề ngắn, xác thực HMAC QR & bộ lọc lịch sử."""
        long_hybrid_vi = (
            "1. Mở đầu\n"
            "Hôm qua tôi đi bộ dọc bờ hồ lúc trời vừa hửng nắng sớm, nghe tiếng rao bánh khúc quen thuộc ở góc phố nhỏ "
            "và nhớ lại những buổi chiều tụ tập ăn chè cùng đám bạn thời sinh viên. Hồi đó cả nhóm hay rủ nhau đạp xe "
            "vòng quanh khu tập thể cũ, vừa ăn xôi xéo vừa bàn chuyện thi cử, chẳng mấy khi nghĩ ngợi sâu xa về công nghệ. "
            "Bà cụ bán nước chè đầu ngõ vẫn nhớ tên từng đứa, cứ thấy mặt là mỉm cười rót ngay cốc trà đá mát lạnh. "
            "Những mảnh ký ức bình dị ấy khiến bài ghi chép tay hôm nay mang đậm cảm xúc đời thường rất tự nhiên. "
            "Khi mùa thu ghé qua, lá bàng rơi rụng đầy khoảng sân trường cũ, đám học trò lại í ới gọi nhau chụp vài tấm ảnh kỷ niệm. "
            "Tôi vẫn giữ thói quen ghi chép mọi chuyện vặt vãnh vào cuốn sổ tay bìa sờn cũ để mỗi lúc rảnh rỗi lật ra đọc lại. "
            "Cảm giác viết từng dòng chữ bằng mực xanh lên trang giấy thơm mùi gỗ luôn đem tới sự thư thái kỳ lạ mà không màn hình nào thay thế nổi.\n\n"
            "2. Phân tích AI\n"
            "Trí tuệ nhân tạo ngày nay đang đóng vai trò then chốt trong sự phát triển vượt bậc của nền công nghệ số toàn cầu. "
            "Không thể phủ nhận rằng các mô hình ngôn ngữ lớn hiện đại có khả năng tiếp nhận, tổng hợp và tái cấu trúc "
            "lượng thông tin khổng lồ với độ mạch lạc và tính nhất quán cú pháp đáng kinh ngạc. "
            "Bên cạnh đó, sự phổ biến rộng rãi của các công cụ sinh văn bản tự động cũng đặt ra hàng loạt thách thức cấp bách "
            "đối với tính trung thực học thuật, quyền sở hữu trí tuệ và công tác kiểm định chất lượng đào tạo tại các trường đại học. "
            "Do đó, việc nghiên cứu và triển khai các giải pháp phát hiện nội dung do máy sinh dựa trên kiến trúc Transformer kết hợp "
            "là một hướng đi chiến lược vô cùng cần thiết trong kỷ nguyên chuyển đổi số hiện đại. "
            "Tóm lại, việc kết hợp phân tích thống kê ngôn ngữ học với các mô hình học sâu sẽ đảm bảo tính minh bạch và công bằng."
        )

        res = self.client.post("/api/v1/detect/web", json={
            "text": long_hybrid_vi,
            "threshold": 0.5,
            "title": "KiemThu_SlidingWindow_QR_Verify",
        }, headers=self.teacher_headers)
        self.assertEqual(res.status_code, 200)
        data = res.json()

        # 1. Sliding-Window phải chia >= 2 đoạn bao phủ 100% văn bản > 256 tokens
        stats = data["overall"]["text_stats"]
        self.assertGreaterEqual(stats["chunk_count"], 2)
        self.assertIn("Sliding-Window", stats["context_coverage"])

        # 2. Tiêu đề ngắn (<= 4 từ: "1. Mở đầu") phải được bảo vệ ở trạng thái xanh trung tính
        first_sent = data["sentences"][0]
        self.assertLessEqual(first_sent["word_count"], 4)
        self.assertEqual(first_sent["highlight_color"], "green")
        self.assertIn("Tiêu đề", first_sent["assessment"])

        # 3. Audit Code HMAC-SHA256 hợp lệ & PDF QR export thành công
        scan_id = data["scan_id"]
        audit_code = data.get("audit_code", "")
        self.assertRegex(audit_code, r"^VT-\d{6}-[A-F0-9]{8}$")

        pdf_res = self.client.get(f"/api/v1/report/pdf/{scan_id}", headers=self.teacher_headers)
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res.headers.get("content-type"), "application/pdf")
        self.assertGreater(len(pdf_res.content), 2000)

        # 4. Cổng xác thực chống giả mạo GET /api/v1/verify/{audit_code} (CÔNG KHAI — không cần đăng nhập)
        ok_verify = self.client.get(f"/api/v1/verify/{audit_code}").json()
        self.assertTrue(ok_verify["valid"])
        self.assertEqual(ok_verify["certificate"]["id"], scan_id)

        last_ch = "0" if audit_code[-1] != "0" else "1"
        tampered_code = audit_code[:-1] + last_ch
        bad_verify = self.client.get(f"/api/v1/verify/{tampered_code}").json()
        self.assertFalse(bad_verify["valid"])

        # 5. Bộ lọc lịch sử đa tiêu chí (language, verdict, q)
        verdict = data["overall"]["label"]
        flt_res = self.client.get(
            "/api/v1/history",
            params={"language": "vi", "verdict": verdict, "q": "KiemThu_SlidingWindow_QR_Verify"},
            headers=self.teacher_headers,
        )
        self.assertEqual(flt_res.status_code, 200)
        matched_ids = [it["id"] for it in flt_res.json().get("history", [])]
        self.assertIn(scan_id, matched_ids)

        # Dọn bản ghi test khỏi SQL Server
        self.client.delete(f"/api/v1/history/{scan_id}", headers=self.teacher_headers)

    def test_17_regression_hybrid_pwd_sql_like_and_history_text_stats(self):
        """Kiểm thử hồi quy: bảo mật đổi mật khẩu tài khoản hybrid, escape T-SQL LIKE '[LMS/Web]' và lưu text_stats."""
        from unittest.mock import patch
        import database as db_mod

        # 1. Bảo mật tài khoản Google -> Hybrid: sau khi đặt mật khẩu lần 1, lần 2 BẮT BUỘC đúng old_password
        hybrid_email = "hybrid_sec_test@gmail.com"
        with db_mod.get_connection() as conn:
            conn.cursor().execute("DELETE FROM users WHERE email = ?;", (hybrid_email,))
            conn.commit()

        mock_g = {
            "google_id": "google-sub-hybrid-999",
            "email": hybrid_email,
            "full_name": "Hybrid Security User",
            "avatar_url": "",
        }
        with patch("auth.verify_google_id_token", return_value=mock_g):
            g_res = self.client.post("/api/v1/auth/google", json={"credential": "fake.google.token.123", "role": "student"})
            self.assertEqual(g_res.status_code, 200)
            g_token = g_res.json()["access_token"]

        # Lần 1 (provider='google'): cho phép thiết lập mật khẩu mới không cần old_password
        set_pwd = self.client.post(
            "/api/v1/auth/change-password",
            json={"old_password": None, "new_password": "FirstPassword123"},
            headers={"Authorization": f"Bearer {g_token}"},
        )
        self.assertEqual(set_pwd.status_code, 200)

        # Lần 2 (provider='hybrid'): bỏ trống hoặc sai old_password PHẢI bị chặn 400
        bad_pwd = self.client.post(
            "/api/v1/auth/change-password",
            json={"old_password": "WrongPassword", "new_password": "SecondPassword123"},
            headers={"Authorization": f"Bearer {g_token}"},
        )
        self.assertEqual(bad_pwd.status_code, 400)

        ok_pwd = self.client.post(
            "/api/v1/auth/change-password",
            json={"old_password": "FirstPassword123", "new_password": "SecondPassword123"},
            headers={"Authorization": f"Bearer {g_token}"},
        )
        self.assertEqual(ok_pwd.status_code, 200)

        # 2. Escape ký tự '[' trong T-SQL LIKE khi tìm tiêu đề "[LMS/Web] ..." & kiểm tra details.text_stats
        scan_res = self.client.post("/api/v1/detect/web", json={
            "text": "Hôm nay thời tiết rất đẹp, sinh viên chúng em đang kiểm tra độ ổn định của bộ tìm kiếm SQL Server.",
            "threshold": 0.5,
            "title": "[LMS/Web] KiemThu_Like_Escape_2026",
        }, headers=self.teacher_headers)
        self.assertEqual(scan_res.status_code, 200)
        sid = scan_res.json()["scan_id"]

        search_res = self.client.get(
            "/api/v1/history",
            params={"q": "[LMS/Web] KiemThu_Like_Escape"},
            headers=self.teacher_headers,
        )
        self.assertEqual(search_res.status_code, 200)
        ids = [it["id"] for it in search_res.json().get("history", [])]
        self.assertIn(sid, ids)

        detail_res = self.client.get(f"/api/v1/history/{sid}", headers=self.teacher_headers)
        self.assertEqual(detail_res.status_code, 200)
        self.assertIsNotNone(detail_res.json()["details"].get("text_stats"))
        self.assertIn("context_coverage", detail_res.json()["details"]["text_stats"])

        # Dọn sạch dữ liệu test khỏi SQL Server
        self.client.delete(f"/api/v1/history/{sid}", headers=self.teacher_headers)
        with db_mod.get_connection() as conn:
            conn.cursor().execute("DELETE FROM users WHERE email = ?;", (hybrid_email,))
            conn.commit()

    def test_18_ocr_upload_png_and_scanned_pdf(self):
        """Kiểm tra upload ảnh chụp (.PNG) và PDF ảnh scan lên POST /api/v1/detect/upload kích hoạt OCR tự động."""
        from PIL import Image, ImageDraw, ImageFont
        import pymupdf

        img = Image.new("RGB", (1300, 320), color="white")
        draw = ImageDraw.Draw(img)
        font_path = r"C:\Windows\Fonts\arial.ttf"
        font = ImageFont.truetype(font_path, 34) if os.path.exists(font_path) else ImageFont.load_default()
        draw.text((30, 50), "Trí tuệ nhân tạo ngày nay đóng vai trò then chốt trong công nghệ.", fill="black", font=font)
        draw.text((30, 140), "Các mô hình ngôn ngữ lớn xử lý thông tin nhanh chóng và mạch lạc.", fill="black", font=font)

        png_buf = io.BytesIO()
        img.save(png_buf, format="PNG")
        png_bytes = png_buf.getvalue()

        # 1. Upload ảnh .PNG
        res_img = self.client.post(
            "/api/v1/detect/upload",
            files={"file": ("chup_man_hinh.png", io.BytesIO(png_bytes), "image/png")},
            data={"threshold": 0.5},
        )
        self.assertEqual(res_img.status_code, 200)
        d_img = res_img.json()
        self.assertTrue(d_img["ocr_report"]["ocr_used"])
        self.assertTrue(d_img["guest_mode"])
        self.assertIsNone(d_img["scan_id"])
        self.assertEqual(d_img["overall"]["language"], "vi")
        self.assertIn("trí tuệ", d_img["extracted_text"].lower())

        # 2. Upload PDF ảnh scan thuần (chế độ Khách như Extension)
        pdf_doc = pymupdf.open()
        page = pdf_doc.new_page(width=1300, height=320)
        page.insert_image(page.rect, stream=png_bytes)
        scanned_pdf_bytes = pdf_doc.tobytes()
        pdf_doc.close()

        res_pdf = self.client.post(
            "/api/v1/detect/upload",
            files={"file": ("tieu_luan_scan.pdf", io.BytesIO(scanned_pdf_bytes), "application/pdf")},
            data={"threshold": 0.5},
        )
        self.assertEqual(res_pdf.status_code, 200)
        d_pdf = res_pdf.json()
        self.assertTrue(d_pdf["ocr_report"]["ocr_used"])
        self.assertEqual(d_pdf["ocr_report"]["ocr_pages"], 1)
        self.assertTrue(d_pdf["guest_mode"])
        self.assertIsNone(d_pdf["scan_id"])
        self.assertEqual(d_pdf["overall"]["language"], "vi")

    def test_18_forgot_password_otp_flow(self):
        """Kiểm tra toàn luồng Quên mật khẩu (OTP 6 số băm HMAC-SHA256, chống dùng lại, đặt lại mật khẩu)."""
        import database as db_mod
        from unittest.mock import patch

        test_email = "forgot_otp_test@veritext.ai"
        with db_mod.get_connection() as conn:
            conn.cursor().execute("DELETE FROM users WHERE email = ?;", (test_email,))
            conn.commit()

        try:
            # 1. Email chưa đăng ký -> 404
            nf = self.client.post("/api/v1/auth/forgot-password", json={"email": "khongtontai_999@veritext.ai"})
            self.assertEqual(nf.status_code, 404)

            # 2. Tạo tài khoản test
            reg = self.client.post("/api/v1/auth/register", json={
                "email": test_email,
                "password": "InitPassword123",
                "confirm_password": "InitPassword123",
                "full_name": "Sinh Vien Quen MK",
                "role": "student",
            })
            self.assertEqual(reg.status_code, 200)

            # 3a. Mặc định khi chưa cấu hình SMTP và không bật ALLOW_LOCAL_DEMO_OTP -> KHÔNG lộ demo_otp qua API
            with patch("auth.get_smtp_config", return_value=None), patch.dict(os.environ, {"ALLOW_LOCAL_DEMO_OTP": "0"}):
                req_hidden = self.client.post("/api/v1/auth/forgot-password", json={"email": test_email})
            self.assertEqual(req_hidden.status_code, 200)
            hidden_data = req_hidden.json()
            self.assertEqual(hidden_data["delivery_mode"], "local_console")
            self.assertNotIn("demo_otp", hidden_data)

            # 3b. Khi bật rõ ALLOW_LOCAL_DEMO_OTP=1 -> trả demo_otp phục vụ kiểm thử/demo cục bộ
            with patch("auth.get_smtp_config", return_value=None), patch.dict(os.environ, {"ALLOW_LOCAL_DEMO_OTP": "1"}):
                req_otp = self.client.post("/api/v1/auth/forgot-password", json={"email": test_email})
            self.assertEqual(req_otp.status_code, 200)
            otp_data = req_otp.json()
            self.assertEqual(otp_data["delivery_mode"], "local_demo")
            otp_code = otp_data.get("demo_otp", "")
            self.assertRegex(otp_code, r"^\d{6}$")

            # 4. Nhập sai OTP -> 400 kèm số lần thử còn lại
            wrong_otp = "000000" if otp_code != "000000" else "999999"
            bad_res = self.client.post("/api/v1/auth/reset-password", json={
                "email": test_email,
                "otp_code": wrong_otp,
                "new_password": "ResetPassword999!",
                "confirm_password": "ResetPassword999!",
            })
            self.assertEqual(bad_res.status_code, 400)
            self.assertIn("4", bad_res.json()["detail"])

            # 5. Mật khẩu xác nhận không khớp -> 400
            mismatch_res = self.client.post("/api/v1/auth/reset-password", json={
                "email": test_email,
                "otp_code": otp_code,
                "new_password": "ResetPassword999!",
                "confirm_password": "DifferentPassword!",
            })
            self.assertEqual(mismatch_res.status_code, 400)

            # 6. Nhập đúng OTP -> 200 & mật khẩu mới có hiệu lực ngay
            ok_res = self.client.post("/api/v1/auth/reset-password", json={
                "email": test_email,
                "otp_code": otp_code,
                "new_password": "ResetPassword999!",
                "confirm_password": "ResetPassword999!",
            })
            self.assertEqual(ok_res.status_code, 200)

            # Mật khẩu cũ không đăng nhập được nữa, mật khẩu mới đăng nhập thành công
            old_login = self.client.post("/api/v1/auth/login", json={"email": test_email, "password": "InitPassword123"})
            self.assertEqual(old_login.status_code, 401)
            new_login = self.client.post("/api/v1/auth/login", json={"email": test_email, "password": "ResetPassword999!"})
            self.assertEqual(new_login.status_code, 200)

            # 7. Dùng lại mã OTP đã kích hoạt -> 400 (single-use)
            reuse_res = self.client.post("/api/v1/auth/reset-password", json={
                "email": test_email,
                "otp_code": otp_code,
                "new_password": "AnotherPassword888!",
                "confirm_password": "AnotherPassword888!",
            })
            self.assertEqual(reuse_res.status_code, 400)
        finally:
            with db_mod.get_connection() as conn:
                conn.cursor().execute("DELETE FROM users WHERE email = ?;", (test_email,))
                conn.commit()

    def test_19_personalization_class_review_and_pdf_note(self):
        """Kiểm tra Đợt 1: Preferences SQL Server, Domain Whitelist, gắn Lớp học, Phê duyệt/Lời phê Giảng viên & PDF QR."""
        t_token = self.client.post("/api/v1/auth/login", json={
            "email": "giangvien@veritext.ai", "password": "123456"
        }).json()["access_token"]
        s_token = self.client.post("/api/v1/auth/login", json={
            "email": "sinhvien@veritext.ai", "password": "123456"
        }).json()["access_token"]

        t_headers = {"Authorization": f"Bearer {t_token}"}
        s_headers = {"Authorization": f"Bearer {s_token}"}

        # Lưu lại preferences gốc để khôi phục sạch sau test
        orig_prefs = self.client.get("/api/v1/auth/preferences", headers=t_headers).json()["preferences"]
        created_scan_id = None

        try:
            # 1. Cập nhật preferences cá nhân hoá (ngưỡng 40%, cỡ chữ lớn, từ điển miễn trừ, mẫu lời phê)
            upd = self.client.put("/api/v1/auth/preferences", json={
                "default_threshold": 0.40,
                "default_filter_quotes": True,
                "default_filter_references": True,
                "default_language": "vi",
                "reading_font_size": "large",
                "domain_whitelist": ["tối ưu hóa hiệu suất"],
                "quick_comment_templates": ["Đạt yêu cầu môn SE347.", "Vui lòng bổ sung dẫn chứng thực nghiệm."],
            }, headers=t_headers)
            self.assertEqual(upd.status_code, 200)
            prefs = upd.json()["preferences"]
            self.assertAlmostEqual(prefs["default_threshold"], 0.40)
            self.assertEqual(prefs["reading_font_size"], "large")
            self.assertIn("tối ưu hóa hiệu suất", prefs["domain_whitelist"])

            # 2. Quét bài gắn mã lớp SE347-K16 -> kiểm tra Domain Whitelist miễn trừ & trả về self_check_tips
            scan_res = self.client.post("/api/v1/detect/web", json={
                "text": (
                    "Nghiên cứu tập trung tối ưu hóa hiệu suất cho hệ thống cơ sở dữ liệu phân tán trong doanh nghiệp. "
                    "Không thể phủ nhận rằng giải pháp này đóng vai trò then chốt trong bối cảnh hiện nay."
                ),
                "threshold": 0.40,
                "title": "Bài tiểu luận test Đợt 1",
                "class_code": "SE347-K16",
                "filter_references": True,
            }, headers=t_headers)
            self.assertEqual(scan_res.status_code, 200)
            sd = scan_res.json()
            created_scan_id = sd["scan_id"]
            self.assertEqual(sd["class_code"], "SE347-K16")
            self.assertIn("tối ưu hóa hiệu suất", sd["xai_metrics"]["whitelisted_excluded"])
            self.assertIsInstance(sd["self_check_tips"], list)
            self.assertGreaterEqual(len(sd["self_check_tips"]), 1)

            # 3. Kiểm tra thống kê lớp học & lọc lịch sử theo class_code
            csum = self.client.get("/api/v1/classes/summary", headers=t_headers)
            self.assertEqual(csum.status_code, 200)
            self.assertIn("SE347-K16", csum.json()["classes"])

            h_cls = self.client.get("/api/v1/history?class_code=SE347-K16", headers=t_headers)
            self.assertEqual(h_cls.status_code, 200)
            self.assertTrue(any(it["id"] == created_scan_id for it in h_cls.json()["history"]))

            # 4. RBAC: Sinh viên KHÔNG được gọi PATCH /review (403)
            s_rev = self.client.patch(f"/api/v1/history/{created_scan_id}/review", json={
                "review_status": "approved",
                "teacher_note": "Tự duyệt lậu",
            }, headers=s_headers)
            self.assertEqual(s_rev.status_code, 403)

            # 5. Giảng viên lưu trạng thái duyệt & lời phê -> đồng bộ chi tiết & xuất PDF hợp lệ
            t_rev = self.client.patch(f"/api/v1/history/{created_scan_id}/review", json={
                "review_status": "revise",
                "teacher_note": "Cần viết lại đoạn 2 bằng số liệu thực nghiệm của nhóm.",
                "class_code": "SE347-K16",
            }, headers=t_headers)
            self.assertEqual(t_rev.status_code, 200)
            self.assertEqual(t_rev.json()["review"]["review_status"], "revise")

            detail = self.client.get(f"/api/v1/history/{created_scan_id}", headers=t_headers).json()
            self.assertEqual(detail["review_status"], "revise")
            self.assertIn("thực nghiệm", detail["teacher_note"])

            pdf_res = self.client.get(f"/api/v1/report/pdf/{created_scan_id}", headers=t_headers)
            self.assertEqual(pdf_res.status_code, 200)
            self.assertTrue(pdf_res.content.startswith(b"%PDF-"))
            self.assertGreater(len(pdf_res.content), 2000)

            # 6. Ghim/bỏ ghim bài quét (is_pinned)
            pin_res = self.client.patch(f"/api/v1/history/{created_scan_id}/pin", json={"is_pinned": True}, headers=t_headers)
            self.assertEqual(pin_res.status_code, 200)
            self.assertTrue(pin_res.json()["is_pinned"])
        finally:
            if created_scan_id:
                self.client.delete(f"/api/v1/history/{created_scan_id}", headers=t_headers)
            self.client.put("/api/v1/auth/preferences", json=orig_prefs, headers=t_headers)

    def test_20_section_breakdown_readability_and_compare_api(self):
        """Kiểm tra Đợt 2: Bản đồ Chương/Mục, Đọc hiểu/Trích dẫn, POST /api/v1/compare (văn bản + lịch sử + RBAC)."""
        t_token = self.client.post("/api/v1/auth/login", json={
            "email": "giangvien@veritext.ai", "password": "123456"
        }).json()["access_token"]
        s_token = self.client.post("/api/v1/auth/login", json={
            "email": "sinhvien@veritext.ai", "password": "123456"
        }).json()["access_token"]

        t_headers = {"Authorization": f"Bearer {t_token}"}
        s_headers = {"Authorization": f"Bearer {s_token}"}
        created_ids = []

        try:
            # 1. Quét bài dài nhiều chương có trích dẫn học thuật
            multi_sec_text = (
                "1. Cơ sở lý thuyết\n"
                "Trí tuệ nhân tạo đang đóng vai trò then chốt trong bối cảnh chuyển đổi số giáo dục hiện nay [1]. "
                "Không thể phủ nhận rằng các mô hình ngôn ngữ lớn (Vaswani et al., 2017) mang lại nhiều lợi ích vượt trội.\n"
                "2. Thực nghiệm\n"
                "Chiều nay nhóm mình ngồi phòng lab chạy thử 30 bài nộp thật của lớp K16 và đo thời gian xử lý từng mẫu. "
                "Kết quả thực tế (Nguyễn, 2024) cho thấy tốc độ trên GPU ổn định và không bị tràn bộ nhớ."
            )
            r1 = self.client.post("/api/v1/detect/web", json={
                "text": multi_sec_text,
                "threshold": 0.5,
                "title": "Bài tiểu luận nhiều chương Đợt 2",
            }, headers=t_headers)
            self.assertEqual(r1.status_code, 200)
            d1 = r1.json()
            created_ids.append(d1["scan_id"])

            self.assertGreaterEqual(len(d1.get("section_breakdown", [])), 2)
            read_rep = d1.get("readability_report") or {}
            self.assertGreaterEqual(read_rep.get("citation_count", 0), 3)
            self.assertIn("[1]", read_rep.get("citation_samples", []))

            # 2. Quét bản thứ 2 tự viết hoàn toàn của Giảng viên
            r2 = self.client.post("/api/v1/detect/web", json={
                "text": (
                    "Hôm qua cả nhóm họp lại ngoài thư viện để sửa toàn bộ phần lý thuyết bằng lời văn tự diễn đạt. "
                    "Mình bỏ hết các câu mở đầu khuôn mẫu và thêm bảng số liệu đo thực tế từ máy cá nhân."
                ),
                "threshold": 0.5,
                "title": "Bài sửa lần 2 Đợt 2",
            }, headers=t_headers)
            self.assertEqual(r2.status_code, 200)
            d2 = r2.json()
            created_ids.append(d2["scan_id"])

            # 3. So sánh 2 lượt quét từ Lịch sử (Giảng viên) -> 200 OK
            cmp_hist = self.client.post("/api/v1/compare", json={
                "old_scan_id": d1["scan_id"],
                "new_scan_id": d2["scan_id"],
                "threshold": 0.5,
            }, headers=t_headers)
            self.assertEqual(cmp_hist.status_code, 200)
            ch_data = cmp_hist.json()
            self.assertTrue(ch_data["success"])
            self.assertEqual(ch_data["old_meta"]["scan_id"], d1["scan_id"])
            self.assertEqual(ch_data["new_meta"]["scan_id"], d2["scan_id"])
            self.assertIsInstance(ch_data["comparison"]["diff_items"], list)

            # 4. RBAC: Sinh viên KHÔNG được so sánh bài riêng của Giảng viên -> 404
            cmp_rbac = self.client.post("/api/v1/compare", json={
                "old_scan_id": d1["scan_id"],
                "new_scan_id": d2["scan_id"],
            }, headers=s_headers)
            self.assertEqual(cmp_rbac.status_code, 404)

            # 5. So sánh 2 đoạn văn bản dán trực tiếp -> 200 OK & phản ánh mức giảm % AI
            cmp_text = self.client.post("/api/v1/compare", json={
                "old_text": (
                    "Trí tuệ nhân tạo đang đóng vai trò then chốt trong bối cảnh chuyển đổi số hiện nay. "
                    "Không thể phủ nhận rằng công nghệ này mang lại nhiều lợi ích vượt trội cho giáo dục."
                ),
                "new_text": (
                    "Sáng nay mình đi khảo sát thực tế ở lớp K16, thấy mấy bạn toàn tự ghi chép tay rồi gõ lại báo cáo. "
                    "Nhóm cũng tự viết code đo thời gian chạy trên máy laptop chứ không chép mẫu trên mạng."
                ),
                "threshold": 0.5,
            }, headers=s_headers)
            self.assertEqual(cmp_text.status_code, 200)
            ct = cmp_text.json()["comparison"]
            self.assertLess(ct["delta_ai_pct"], 0.0)
            self.assertGreaterEqual(ct["improved_count"], 1)
        finally:
            for sid in created_ids:
                self.client.delete(f"/api/v1/history/{sid}", headers=t_headers)

    def test_21_cross_student_zip_similarity_and_history_export_api(self):
        """Kiểm tra Đợt 3: Chấm .ZIP phát hiện trùng lặp chéo (>=75%), lọc ngày/ghim & Xuất Excel/CSV Lịch sử cá nhân."""
        import zipfile
        from datetime import date
        from openpyxl import load_workbook

        t_token = self.client.post("/api/v1/auth/login", json={
            "email": "giangvien@veritext.ai", "password": "123456"
        }).json()["access_token"]
        t_headers = {"Authorization": f"Bearer {t_token}"}

        copied_essay = (
            "Trí tuệ nhân tạo đang đóng vai trò then chốt trong đổi mới phương pháp giảng dạy đại học hiện nay. "
            "Hệ thống kiểm định văn bản học thuật song ngữ hỗ trợ giảng viên rà soát bài tiểu luận minh bạch và công bằng."
        )
        unique_essay = (
            "Tuần này mình thực hành cấu hình định tuyến động OSPF giữa bốn thiết bị mạng trên phòng lab tầng ba. "
            "Lúc đầu bị sai subnet mask ở cổng nối trung gian nhưng sửa xong thì ping thông suốt tất cả các phân mạng."
        )

        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w") as zf:
            zf.writestr("22110011_Nguyen_A.txt", copied_essay.encode("utf-8"))
            zf.writestr("22110012_Tran_B.txt", (copied_essay + " Xin cảm ơn.").encode("utf-8"))
            zf.writestr("22110013_Le_C.txt", unique_essay.encode("utf-8"))

        batch_id = None
        scan_ids = []
        try:
            # 1. Chấm lớp .ZIP -> phát hiện đúng 1 cặp trùng lặp chéo (>= 75%)
            res = self.client.post(
                "/api/v1/classroom/batch-scan",
                data={
                    "batch_name": "Đợt test Trùng lặp Chéo Đợt 3",
                    "class_code": "SE347-K16",
                    "threshold": "0.5",
                    "strictness_preset": "balanced",
                },
                files=[("files", ("test_sim_class.zip", io.BytesIO(zip_buf.getvalue()), "application/zip"))],
                headers=t_headers,
            )
            self.assertEqual(res.status_code, 200)
            batch = res.json()["batch"]
            batch_id = batch["id"]
            scan_ids = [s["scan_id"] for s in batch.get("submissions", [])]

            self.assertEqual(batch["class_code"], "SE347-K16")
            self.assertEqual(batch["similarity_pair_count"], 1)
            self.assertGreaterEqual(batch["similarity_pairs"][0]["similarity_pct"], 85.0)

            # 2. Xuất Excel lớp học phải có Sheet 3 Canh_Bao_Trung_Lap
            b_xlsx = self.client.get(f"/api/v1/classroom/batches/{batch_id}/export?format=xlsx", headers=t_headers)
            self.assertEqual(b_xlsx.status_code, 200)
            wb_b = load_workbook(io.BytesIO(b_xlsx.content))
            self.assertIn("Canh_Bao_Trung_Lap", wb_b.sheetnames)

            # 3. Ghim 1 bài trong đợt, lọc theo pinned_only + date_from/date_to
            first_sid = scan_ids[0]
            pin_r = self.client.patch(f"/api/v1/history/{first_sid}/pin", json={"is_pinned": True}, headers=t_headers)
            self.assertEqual(pin_r.status_code, 200)

            today_str = date.today().strftime("%Y-%m-%d")
            hist_f = self.client.get(
                f"/api/v1/history?pinned_only=true&class_code=SE347-K16&date_from={today_str}&date_to={today_str}",
                headers=t_headers,
            )
            self.assertEqual(hist_f.status_code, 200)
            self.assertTrue(any(it["id"] == first_sid and it["is_pinned"] for it in hist_f.json()["history"]))

            # 4. Xuất Excel & CSV cho Lịch sử đang lọc
            exp_xlsx = self.client.get(
                f"/api/v1/history/export?format=xlsx&pinned_only=true&class_code=SE347-K16&date_from={today_str}&date_to={today_str}",
                headers=t_headers,
            )
            self.assertEqual(exp_xlsx.status_code, 200)
            wb_h = load_workbook(io.BytesIO(exp_xlsx.content))
            self.assertIn("Nhat_Ky_Tham_Dinh", wb_h.sheetnames)
            self.assertIn("Thong_Ke_Loc", wb_h.sheetnames)

            exp_csv = self.client.get(
                f"/api/v1/history/export?format=csv&pinned_only=true&class_code=SE347-K16",
                headers=t_headers,
            )
            self.assertEqual(exp_csv.status_code, 200)
            self.assertTrue(exp_csv.content.startswith(b"\xef\xbb\xbf"))
            self.assertIn(f"#{first_sid}", exp_csv.content.decode("utf-8-sig"))
        finally:
            if batch_id:
                self.client.delete(f"/api/v1/classroom/batches/{batch_id}", headers=t_headers)
            for sid in scan_ids:
                self.client.delete(f"/api/v1/history/{sid}", headers=t_headers)

    def test_22_option2_guest_quick_check_and_auth_walls(self):
        """Kiểm tra Phương án 2: Khách chỉ kiểm tra nhanh (như Extension, không lưu DB) & bị chặn 401 ở mọi tính năng nâng cao."""
        # 1. Khách kiểm tra nhanh văn bản -> 200 OK, đủ XAI giải thích nhưng không lưu DB / không mở tính năng nâng cao
        g_scan = self.client.post("/api/v1/detect/web", json={
            "text": (
                "Trí tuệ nhân tạo đang đóng vai trò then chốt trong bối cảnh chuyển đổi số giáo dục hiện nay. "
                "Không thể phủ nhận rằng các mô hình ngôn ngữ lớn mang lại nhiều lợi ích vượt trội."
            ),
            "language": "auto",
            "threshold": 0.5,
        })
        self.assertEqual(g_scan.status_code, 200)
        gd = g_scan.json()
        self.assertEqual(gd["overall"]["language"], "vi")
        self.assertTrue(gd["guest_mode"])
        self.assertFalse(gd["saved_by_user"])
        self.assertIsNone(gd["scan_id"])
        self.assertIsNone(gd["audit_code"])
        self.assertEqual(gd["section_breakdown"], [])
        self.assertIsNone(gd["readability_report"])
        self.assertIn("explanation_bullets", gd["xai_metrics"])
        self.assertIn("reason", gd["authorship_tier"])

        # 2. Khách gọi các tính năng yêu cầu đăng nhập -> bắt buộc trả 401 Unauthorized
        self.assertEqual(self.client.get("/api/v1/history").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/history/export?format=xlsx").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/stats").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/classes/summary").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/report/pdf/1").status_code, 401)
        self.assertEqual(self.client.patch("/api/v1/history/1/pin", json={"is_pinned": True}).status_code, 401)
        self.assertEqual(
            self.client.post("/api/v1/compare", json={
                "old_text": "Đoạn văn bản thứ nhất để kiểm tra chốt chặn đăng nhập so sánh.",
                "new_text": "Đoạn văn bản thứ hai để kiểm tra chốt chặn đăng nhập so sánh.",
            }).status_code,
            401,
        )

    def test_23_text_genre_presets_sync_across_api_profile_and_assignments(self):
        """Kiểm tra danh mục 8 thể loại văn bản kiểm tra AI đồng bộ từ /presets -> /detect -> Profile/Preferences -> Đợt nộp bài."""
        # 1. GET /api/v1/presets công khai trả đủ 8 thể loại chuẩn
        p_res = self.client.get("/api/v1/presets")
        self.assertEqual(p_res.status_code, 200)
        p_data = p_res.json()
        self.assertEqual(p_data["default_preset"], "balanced")
        keys = [p["key"] for p in p_data["presets"]]
        for req_k in ("strict", "thesis", "academic_essay", "balanced", "journalism", "formal_doc", "literature", "lenient"):
            self.assertIn(req_k, keys)

        # 2. Quét văn bản với thể loại 'literature' -> threshold tự động = 0.65 và preset_used đúng nhãn Bài văn
        scan_res = self.client.post("/api/v1/detect/web", json={
            "text": "Chiều thu gió nhẹ thổi qua hàng cây ven đường, mang theo mùi hoa sữa quen thuộc gợi nhắc những ký ức êm đềm của tuổi học trò.",
            "strictness_preset": "literature",
            "language": "vi",
        })
        self.assertEqual(scan_res.status_code, 200)
        ov = scan_res.json()["overall"]
        self.assertAlmostEqual(ov["threshold_used"], 0.65)
        self.assertIn("Văn học", ov["preset_used"])

        # 3. Đồng bộ 2 chiều Profile (default_preset) <-> Preferences (default_threshold) & Đợt nộp bài
        t_token = self.client.post("/api/v1/auth/login", json={
            "email": "giangvien@veritext.ai", "password": "123456"
        }).json()["access_token"]
        t_headers = {"Authorization": f"Bearer {t_token}"}
        orig_me = self.client.get("/api/v1/auth/me", headers=t_headers).json()["user"]
        course_id = None
        try:
            upd_prof = self.client.put(
                "/api/v1/auth/profile",
                json={"default_preset": "journalism"},
                headers=t_headers,
            )
            self.assertEqual(upd_prof.status_code, 200)
            u_prof = upd_prof.json()["user"]
            self.assertEqual(u_prof["default_preset"], "journalism")
            self.assertAlmostEqual(u_prof["preferences"]["default_threshold"], 0.55)

            upd_pref = self.client.put(
                "/api/v1/auth/preferences",
                json={"default_threshold": 0.40},
                headers=t_headers,
            )
            self.assertEqual(upd_pref.status_code, 200)
            self.assertEqual(upd_pref.json()["user"]["default_preset"], "academic_essay")

            # Tạo lớp & đợt nộp bài chỉ truyền strictness_preset='literature' -> tự động suy ra threshold 0.65
            c_res = self.client.post(
                "/api/v1/courses",
                json={"course_code": "GENRE-TEST", "course_name": "Lớp Kiểm Thử Thể Loại Văn Bản"},
                headers=t_headers,
            )
            self.assertEqual(c_res.status_code, 200)
            course_id = c_res.json()["course"]["id"]

            a_res = self.client.post(
                f"/api/v1/courses/{course_id}/assignments",
                json={
                    "title": "Bài tập làm văn cảm thụ",
                    "strictness_preset": "literature",
                    "filter_quotes": True,
                    "filter_references": False,
                },
                headers=t_headers,
            )
            self.assertEqual(a_res.status_code, 200, a_res.text)
            assign = a_res.json()["assignment"]
            self.assertEqual(assign["strictness_preset"], "literature")
            self.assertAlmostEqual(assign["threshold"], 0.65)
            self.assertIn("Văn học", assign["preset_label"])

            # Cập nhật đợt nộp bài sang 'formal_doc' -> tự đồng bộ threshold 0.60
            patch_res = self.client.patch(
                f"/api/v1/assignments/{assign['id']}",
                json={"strictness_preset": "formal_doc"},
                headers=t_headers,
            )
            self.assertEqual(patch_res.status_code, 200)
            p_assign = patch_res.json()["assignment"]
            self.assertEqual(p_assign["strictness_preset"], "formal_doc")
            self.assertAlmostEqual(p_assign["threshold"], 0.60)
        finally:
            if course_id:
                self.client.delete(f"/api/v1/courses/{course_id}", headers=t_headers)
            # Khôi phục cấu hình ban đầu cho tài khoản demo
            self.client.put(
                "/api/v1/auth/profile",
                json={"default_preset": orig_me.get("default_preset") or "balanced"},
                headers=t_headers,
            )

    def test_24_google_oauth_register_auto_link_and_manual_link_unlink(self):
        """Kiểm tra trọn luồng Google OAuth 2.0: Đăng ký vai trò mới, tự liên kết email có sẵn, liên kết/hủy liên kết thủ công và chặn trùng google_id."""
        import uuid
        from unittest.mock import patch
        import database as db
        uid_tag = uuid.uuid4().hex[:8]
        pure_g_email = f"pure_google_{uid_tag}@gmail.com"
        local_email = f"local_link_{uid_tag}@veritext.test"
        manual_email = f"manual_link_{uid_tag}@veritext.test"
        cleanup_emails = [pure_g_email, local_email, manual_email]

        try:
            # 1. Đăng ký tài khoản Google mới hoàn toàn với vai trò Giảng viên
            with patch("auth.verify_google_id_token", return_value={
                "google_id": f"sub-pure-{uid_tag}",
                "email": pure_g_email,
                "full_name": "GV Google Mới",
                "avatar_url": "https://lh3.googleusercontent.com/a/gv-new",
            }):
                r1 = self.client.post("/api/v1/auth/google", json={
                    "credential": "mock.google.jwt.token.1",
                    "role": "teacher",
                })
                self.assertEqual(r1.status_code, 200, r1.text)
                u1 = r1.json()["user"]
                t1_headers = {"Authorization": f"Bearer {r1.json()['access_token']}"}
                self.assertEqual(u1["role"], "teacher")
                self.assertEqual(u1["auth_provider"], "google")
                self.assertTrue(u1["is_google_linked"])

            # Pure Google chưa đặt mật khẩu -> chặn hủy liên kết (400) để tránh tự khóa tài khoản
            unlk_block = self.client.delete("/api/v1/auth/google/link", headers=t1_headers)
            self.assertEqual(unlk_block.status_code, 400)

            # 2. Tài khoản Email/Mật khẩu có sẵn -> đăng nhập Google cùng email tự nâng cấp lên 'hybrid' và giữ đăng nhập mật khẩu
            reg_local = self.client.post("/api/v1/auth/register", json={
                "email": local_email,
                "password": "LocalPassword123!",
                "confirm_password": "LocalPassword123!",
                "full_name": "SV Local AutoLink",
                "role": "student",
            })
            self.assertEqual(reg_local.status_code, 200, reg_local.text)
            with patch("auth.verify_google_id_token", return_value={
                "google_id": f"sub-auto-{uid_tag}",
                "email": local_email,
                "full_name": "SV Local AutoLink",
                "avatar_url": "https://lh3.googleusercontent.com/a/sv-auto",
            }):
                r2 = self.client.post("/api/v1/auth/google", json={
                    "credential": "mock.google.jwt.token.2",
                    "role": "teacher",  # Giữ nguyên vai trò student cũ, chống leo thang quyền!
                })
                self.assertEqual(r2.status_code, 200, r2.text)
                u2 = r2.json()["user"]
                self.assertEqual(u2["role"], "student")
                self.assertEqual(u2["auth_provider"], "hybrid")
                self.assertTrue(u2["is_google_linked"])

            # Vẫn đăng nhập được bằng mật khẩu cũ
            pwd_ok = self.client.post("/api/v1/auth/login", json={
                "email": local_email,
                "password": "LocalPassword123!",
            })
            self.assertEqual(pwd_ok.status_code, 200)

            # 3. Tài khoản cục bộ liên kết thủ công bằng POST /api/v1/auth/google/link (kể cả khác email Google)
            reg_man = self.client.post("/api/v1/auth/register", json={
                "email": manual_email,
                "password": "ManualPassword123!",
                "confirm_password": "ManualPassword123!",
                "full_name": "SV Manual Link",
                "role": "student",
            })
            self.assertEqual(reg_man.status_code, 200, reg_man.text)
            man_headers = {"Authorization": f"Bearer {reg_man.json()['access_token']}"}

            # Chặn liên kết trùng google_id đang thuộc tài khoản khác (400)
            with patch("auth.verify_google_id_token", return_value={
                "google_id": f"sub-pure-{uid_tag}",
                "email": pure_g_email,
                "full_name": "GV Google Mới",
                "avatar_url": "",
            }):
                dup_res = self.client.post(
                    "/api/v1/auth/google/link",
                    json={"credential": "mock.google.jwt.dup"},
                    headers=man_headers,
                )
                self.assertEqual(dup_res.status_code, 400)

            # Liên kết google_id mới hợp lệ -> hybrid + is_google_linked=True
            with patch("auth.verify_google_id_token", return_value={
                "google_id": f"sub-manual-{uid_tag}",
                "email": f"personal_gmail_{uid_tag}@gmail.com",
                "full_name": "Personal Gmail",
                "avatar_url": "https://lh3.googleusercontent.com/a/manual",
            }):
                lnk_res = self.client.post(
                    "/api/v1/auth/google/link",
                    json={"credential": "mock.google.jwt.manual"},
                    headers=man_headers,
                )
                self.assertEqual(lnk_res.status_code, 200, lnk_res.text)
                u3 = lnk_res.json()["user"]
                self.assertTrue(u3["is_google_linked"])
                self.assertEqual(u3["auth_provider"], "hybrid")

            # Hủy liên kết Google hợp lệ vì tài khoản đã có mật khẩu -> trở về local
            unlk_ok = self.client.delete("/api/v1/auth/google/link", headers=man_headers)
            self.assertEqual(unlk_ok.status_code, 200, unlk_ok.text)
            u3_after = unlk_ok.json()["user"]
            self.assertFalse(u3_after["is_google_linked"])
            self.assertEqual(u3_after["auth_provider"], "local")
        finally:
            with db.get_connection() as conn:
                cur = conn.cursor()
                for em in cleanup_emails:
                    cur.execute("DELETE FROM users WHERE email = ?;", (em,))
                conn.commit()

    def test_25_lru_inference_cache_gzip_and_sql_indexes(self):
        """Kiểm tra Hạng mục 1: LRU Inference Cache bảo toàn 100% xác suất (<50ms khi quét lặp/đổi ngưỡng), Selective GZip và 25 chỉ mục SQL."""
        import database as db
        from inference_cache import clear_all_inference_caches

        clear_all_inference_caches()
        sample = (
            "Trí tuệ nhân tạo tạo sinh đang đóng vai trò then chốt trong việc đổi mới phương pháp tổng hợp tài liệu học thuật hiện nay. "
            "Bên cạnh đó, việc xây dựng quy trình thẩm định minh bạch và công bằng giúp bảo vệ chuẩn mực liêm chính khoa học bền vững."
        )
        # Lượt 1 (Miss) tại ngưỡng strict 30%
        r1 = self.client.post(
            "/api/v1/detect/web",
            json={"text": sample, "strictness_preset": "strict"},
            headers={"Accept-Encoding": "gzip"},
        )
        self.assertEqual(r1.status_code, 200)
        d1 = r1.json()
        self.assertFalse(d1["cache_hit"])

        # Lượt 2 (Hit) đổi sang ngưỡng literature 65% trên cùng văn bản -> 0.0000% lệch ai_probability, cache_hit=True
        r2 = self.client.post(
            "/api/v1/detect/web",
            json={"text": sample, "strictness_preset": "literature"},
            headers={"Accept-Encoding": "gzip"},
        )
        self.assertEqual(r2.status_code, 200)
        d2 = r2.json()
        self.assertTrue(d2["cache_hit"])
        self.assertEqual(d1["overall"]["ai_probability"], d2["overall"]["ai_probability"])
        self.assertAlmostEqual(d2["overall"]["threshold_used"], 0.65)
        self.assertLess(d2["overall"]["inference_time_ms"], 50.0)

        # Kiểm tra Selective GZip nén phản hồi JSON >= 800 bytes và /health báo thống kê cache
        self.assertEqual(r2.headers.get("content-encoding"), "gzip")
        health = self.client.get("/health").json()
        self.assertIn("inference_cache", health)
        self.assertGreaterEqual(health["inference_cache"]["total_hits"], 2)

        # Xác nhận đủ 5 chỉ mục truy vấn nóng mới trên SQL Server
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT i.name FROM sys.indexes i
                WHERE i.name IN (
                    'IX_users_google_id',
                    'IX_classroom_batches_teacher',
                    'IX_assignments_teacher_status',
                    'IX_submissions_assign_latest_status',
                    'IX_submissions_scan_id'
                );
            """)
            found_idx = {row[0] for row in cur.fetchall()}
        self.assertEqual(len(found_idx), 5)

    def test_26_short_text_code_switch_and_malformed_upload_guards_api(self):
        """Kiểm tra API Hạng mục 2: Cờ cảnh báo văn bản ngắn (< 35 từ), chú thích trộn Anh-Việt và trả 400 sạch cho tệp hỏng."""
        # 1. Văn bản ngắn 11 từ -> 200 OK kèm short_text_warning=True
        r_short = self.client.post("/api/v1/detect/web", json={
            "text": "Đoạn văn ngắn dùng để kiểm tra cảnh báo độ dài thống kê.",
        })
        self.assertEqual(r_short.status_code, 200)
        d_short = r_short.json()
        self.assertTrue(d_short["short_text_warning"])
        self.assertIn("35 từ", d_short["short_text_message"])

        # 2. Văn bản trộn Anh - Việt >= 35 từ -> trả code_switching_note rõ ràng
        r_mix = self.client.post("/api/v1/detect/web", json={
            "text": (
                "Nhóm nghiên cứu xây dựng system kiểm định dựa trên transformer architecture kết hợp statistical features "
                "để nâng cao performance của language models trên dữ liệu thực tế của sinh viên trường đại học hiện nay. "
                "Quá trình evaluation xác nhận framework đạt độ ổn định cao."
            ),
        })
        self.assertEqual(r_mix.status_code, 200)
        d_mix = r_mix.json()
        self.assertFalse(d_mix["short_text_warning"])
        self.assertIn("song ngữ", d_mix["code_switching_note"].lower())

        # 3. Upload PDF hỏng hoặc TXT UTF-16 hợp lệ
        bad_pdf = self.client.post(
            "/api/v1/detect/upload",
            files={"file": ("corrupt.pdf", b"%PDF-1.4 truncated garbage", "application/pdf")},
        )
        self.assertEqual(bad_pdf.status_code, 400)

        utf16_txt = (
            "Đây là tệp văn bản tiếng Việt lưu bằng chuẩn UTF-16 từ Notepad dùng để kiểm thử khả năng giải mã an toàn trên API."
        ).encode("utf-16")
        ok_u16 = self.client.post(
            "/api/v1/detect/upload",
            files={"file": ("utf16_note.txt", utf16_txt, "text/plain")},
        )
        self.assertEqual(ok_u16.status_code, 200, ok_u16.text)

        # 4. Đảm bảo Lịch sử quét lưu và trả đầy đủ preset_used ("Thể loại kiểm tra AI") + short_text_warning
        t_tok = self.client.post("/api/v1/auth/login", json={
            "email": "giangvien@veritext.ai", "password": "123456"
        }).json()["access_token"]
        t_hdr = {"Authorization": f"Bearer {t_tok}"}
        r_saved = self.client.post(
            "/api/v1/detect/web",
            json={
                "text": "Đoạn văn ngắn kiểm tra lưu thể loại văn học vào lịch sử.",
                "strictness_preset": "literature",
            },
            headers=t_hdr,
        )
        self.assertEqual(r_saved.status_code, 200)
        sid = r_saved.json()["scan_id"]
        try:
            detail_r = self.client.get(f"/api/v1/history/{sid}", headers=t_hdr)
            self.assertEqual(detail_r.status_code, 200)
            detail_d = detail_r.json()
            self.assertIn("Văn học", detail_d.get("preset_used", ""))
            self.assertTrue(detail_d.get("short_text_warning"))
        finally:
            self.client.delete(f"/api/v1/history/{sid}", headers=t_hdr)


if __name__ == "__main__":
    unittest.main()
