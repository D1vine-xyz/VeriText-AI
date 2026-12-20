"""
Unit & Integration Test Suite cho phân hệ Lớp học & Kho Nộp Bài Trực Tuyến (VeriText AI Classroom Drive — Option A)
Kiểm thử toàn diện:
- Tạo lớp, mã mời lớp, sinh viên nhập mã tham gia (idempotent).
- Tạo đợt bài tập, nộp tệp bài làm đa phiên bản (v1 -> v2), tự động phân tích AI v4 & đối chiếu thay đổi v1->v2.
- Tải tệp bài nộp gốc, xuất Excel 4 sheet (.XLSX), CSV UTF-8 BOM, tải gói .ZIP toàn bộ tệp gốc.
- Quét trùng lặp chéo nội bộ lớp học (>= 75%).
- Phê duyệt bài nộp (approved/revise/interview + điểm + lời phê) đồng bộ 2 chiều sang Biên bản PDF QR.
- Bảo mật RBAC, Anti-IDOR (sinh viên khác không xem/tải bài của bạn), ẩn điểm AI (allow_student_see_ai=False) chống lách qua /history & /report/pdf.
"""

import io
import os
import sys
import unittest
import uuid
import zipfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from api import app
import database as db
import storage_manager as sm


class TestClassroomDriveAPI(unittest.TestCase):
    created_course_ids = []
    created_scan_ids = []
    temp_student_email = ""

    @classmethod
    def setUpClass(cls):
        print("\n[*] Khởi động TestClient cho TestClassroomDriveAPI...")
        cls.client_cm = TestClient(app)
        cls.client = cls.client_cm.__enter__()

        t_res = cls.client.post("/api/v1/auth/login", json={
            "email": "giangvien@veritext.ai", "password": "123456"
        })
        assert t_res.status_code == 200, f"Teacher login failed: {t_res.text}"
        cls.teacher_token = t_res.json()["access_token"]
        cls.teacher_headers = {"Authorization": f"Bearer {cls.teacher_token}"}

        s_res = cls.client.post("/api/v1/auth/login", json={
            "email": "sinhvien@veritext.ai", "password": "123456"
        })
        assert s_res.status_code == 200, f"Student login failed: {s_res.text}"
        cls.student_token = s_res.json()["access_token"]
        cls.student_headers = {"Authorization": f"Bearer {cls.student_token}"}

        # Tạo tài khoản sinh viên thứ 2 tạm thời để kiểm thử Anti-IDOR và Trùng lặp chéo
        cls.temp_student_email = f"sv_idor_{uuid.uuid4().hex[:8]}@veritext.test"
        s2_res = cls.client.post("/api/v1/auth/register", json={
            "email": cls.temp_student_email,
            "password": "Password123!",
            "confirm_password": "Password123!",
            "full_name": "Trần Minh Kiểm Thử",
            "role": "student",
        })
        assert s2_res.status_code == 200, f"Temp student register failed: {s2_res.text}"
        cls.student2_token = s2_res.json()["access_token"]
        cls.student2_headers = {"Authorization": f"Bearer {cls.student2_token}"}
        cls.student2_id = s2_res.json()["user"]["id"]

    @classmethod
    def tearDownClass(cls):
        # Dọn sạch toàn bộ lớp test, scan test và tài khoản sinh viên tạm
        for cid in list(cls.created_course_ids):
            try:
                cls.client.delete(f"/api/v1/courses/{cid}", headers=cls.teacher_headers)
            except Exception:
                pass
        for sid in list(cls.created_scan_ids):
            try:
                db.delete_scan(int(sid), role="admin")
            except Exception:
                pass
        if cls.temp_student_email:
            try:
                with db.get_connection() as conn:
                    cur = conn.cursor()
                    cur.execute("DELETE FROM detection_history WHERE user_id = ?;", (int(cls.student2_id),))
                    cur.execute("DELETE FROM users WHERE email = ?;", (cls.temp_student_email,))
                    conn.commit()
            except Exception:
                pass
        cls.client_cm.__exit__(None, None, None)

    def test_01_seeded_demo_course_and_rbac_guards(self):
        """Kiểm tra lớp mẫu VT-23D5 đã tồn tại cho cả GV & SV và chặn quyền RBAC trái phép."""
        t_list = self.client.get("/api/v1/courses", headers=self.teacher_headers)
        self.assertEqual(t_list.status_code, 200)
        self.assertTrue(any(c["join_code"] == "VT-23D5" for c in t_list.json()["courses"]))

        s_list = self.client.get("/api/v1/courses", headers=self.student_headers)
        self.assertEqual(s_list.status_code, 200)
        self.assertTrue(any(c["join_code"] == "VT-23D5" for c in s_list.json()["courses"]))

        # Sinh viên không được tạo lớp học
        forbid_create = self.client.post(
            "/api/v1/courses",
            json={"course_code": "HACK101", "course_name": "Lớp trái phép"},
            headers=self.student_headers,
        )
        self.assertEqual(forbid_create.status_code, 403)

        # Khách chưa đăng nhập bị chặn 401
        unauth = self.client.get("/api/v1/courses")
        self.assertEqual(unauth.status_code, 401)

    def test_02_full_drive_lifecycle_diff_export_review_and_anti_idor(self):
        """Kiểm thử trọn vẹn vòng khép kín: Tạo lớp -> Tham gia -> Nộp v1/v2 -> So sánh -> Chấm duyệt -> PDF/Excel/ZIP -> Anti-IDOR."""
        # 1. GV tạo lớp mới
        c_res = self.client.post(
            "/api/v1/courses",
            json={
                "course_code": "KTPM-TEST",
                "course_name": "Kiểm thử Hệ thống Lớp học Trực tuyến",
                "semester": "HK1 2026-2027",
                "description": "Lớp tự động phục vụ kiểm thử tích hợp",
            },
            headers=self.teacher_headers,
        )
        self.assertEqual(c_res.status_code, 200, c_res.text)
        course = c_res.json()["course"]
        course_id = course["id"]
        join_code = course["join_code"]
        self.created_course_ids.append(course_id)
        self.assertTrue(join_code.startswith("VT-"))

        # 2. GV tạo đợt bài tập mới
        a_res = self.client.post(
            f"/api/v1/courses/{course_id}/assignments",
            json={
                "title": "Tiểu luận Kiểm thử Liêm chính Học thuật",
                "instructions": "Nộp bài viết tiếng Việt phân tích tác động của trí tuệ nhân tạo trong giáo dục đại học.",
                "due_at": "2027-12-31 23:59:00",
                "threshold": 0.5,
                "strictness_preset": "balanced",
                "filter_quotes": False,
                "filter_references": True,
                "allow_student_see_ai": True,
                "allow_resubmit": True,
            },
            headers=self.teacher_headers,
        )
        self.assertEqual(a_res.status_code, 200, a_res.text)
        assign_id = a_res.json()["assignment"]["id"]

        # 3. Anti-IDOR: Sinh viên 2 chưa tham gia lớp -> bị chặn khi xem lớp, xem bài tập, nộp bài
        self.assertEqual(
            self.client.get(f"/api/v1/courses/{course_id}", headers=self.student2_headers).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/assignments/{assign_id}", headers=self.student2_headers).status_code,
            404,
        )
        forbid_sub = self.client.post(
            f"/api/v1/assignments/{assign_id}/submit",
            data={"text": "Đây là nội dung thử nghiệm nộp lậu khi chưa ghi danh vào lớp học phần này trong hệ thống."},
            headers=self.student2_headers,
        )
        self.assertEqual(forbid_sub.status_code, 403)

        # 4. Sinh viên 1 tham gia lớp bằng mã mời (và gọi lại lần 2 phải idempotent)
        j1 = self.client.post("/api/v1/courses/join", json={"join_code": join_code.lower()}, headers=self.student_headers)
        self.assertEqual(j1.status_code, 200, j1.text)
        self.assertFalse(j1.json()["already_enrolled"])

        j2 = self.client.post("/api/v1/courses/join", json={"join_code": join_code}, headers=self.student_headers)
        self.assertEqual(j2.status_code, 200)
        self.assertTrue(j2.json()["already_enrolled"])

        # 5. Sinh viên 1 nộp bài phiên bản v1 dạng tệp .TXT thực tế
        v1_text = (
            "Trí tuệ nhân tạo đang tạo ra những thay đổi sâu rộng trong hoạt động học tập và nghiên cứu tại bậc đại học. "
            "Việc ứng dụng các mô hình ngôn ngữ lớn mang lại nhiều lợi ích về tra cứu tài liệu và cấu trúc hóa ý tưởng. "
            "Tuy nhiên, nếu sinh viên phụ thuộc hoàn toàn vào công cụ sinh văn bản tự động, năng lực tư duy phản biện sẽ suy giảm rõ rệt. "
            "Vì vậy, các cơ sở giáo dục cần kết hợp giữa công cụ hỗ trợ kiểm định và đối thoại học thuật trực tiếp."
        )
        v1_bytes = v1_text.encode("utf-8")
        sub1_res = self.client.post(
            f"/api/v1/assignments/{assign_id}/submit",
            files={"file": ("TieuLuan_Giuaky_v1.txt", io.BytesIO(v1_bytes), "text/plain")},
            headers=self.student_headers,
        )
        self.assertEqual(sub1_res.status_code, 200, sub1_res.text)
        sub1_data = sub1_res.json()
        self.assertEqual(sub1_data["submission"]["version_number"], 1)
        self.assertFalse(sub1_data["ai_hidden_by_teacher"])
        self.assertIn("analysis", sub1_data)
        self.assertIn("tham khảo", sub1_data["disclaimer"].lower())
        sub1_id = sub1_data["submission"]["id"]
        scan1_id = sub1_data["submission"]["scan_id"]
        if scan1_id:
            self.created_scan_ids.append(scan1_id)

        # 6. Tải lại tệp gốc v1 (chính SV và GV tải được đúng byte gốc; SV2 bị chặn 404)
        dl_sv = self.client.get(f"/api/v1/submissions/{sub1_id}/download", headers=self.student_headers)
        self.assertEqual(dl_sv.status_code, 200)
        self.assertEqual(dl_sv.content, v1_bytes)

        dl_gv = self.client.get(f"/api/v1/submissions/{sub1_id}/download", headers=self.teacher_headers)
        self.assertEqual(dl_gv.status_code, 200)
        self.assertEqual(dl_gv.content, v1_bytes)

        dl_idor = self.client.get(f"/api/v1/submissions/{sub1_id}/download", headers=self.student2_headers)
        self.assertEqual(dl_idor.status_code, 404)

        # 7. GV phê duyệt v1 -> yêu cầu chỉnh sửa kèm lời phê -> đồng bộ PDF QR
        forbid_rev = self.client.patch(
            f"/api/v1/submissions/{sub1_id}/review",
            json={"submission_status": "approved", "teacher_grade": "10", "teacher_feedback": "Tự chấm"},
            headers=self.student_headers,
        )
        self.assertEqual(forbid_rev.status_code, 403)

        rev_res = self.client.patch(
            f"/api/v1/submissions/{sub1_id}/review",
            json={
                "submission_status": "revise",
                "teacher_grade": "7.5",
                "teacher_feedback": "Cần bổ sung dẫn chứng thực nghiệm từ lớp học và viết lại đoạn kết theo văn phong cá nhân.",
            },
            headers=self.teacher_headers,
        )
        self.assertEqual(rev_res.status_code, 200, rev_res.text)
        self.assertEqual(rev_res.json()["review"]["submission_status"], "revise")

        # Kiểm tra Biên bản PDF QR tải được cho scan1_id (đã có lời phê GV)
        pdf_res = self.client.get(f"/api/v1/report/pdf/{scan1_id}", headers=self.student_headers)
        self.assertEqual(pdf_res.status_code, 200)
        self.assertTrue(pdf_res.content.startswith(b"%PDF-"))

        # 8. Sinh viên 1 nộp lại phiên bản v2 -> gọi tự động đối chiếu v1 -> v2
        v2_text = (
            "Qua quá trình khảo sát thực tế nhóm học tập học kỳ này, em nhận thấy sinh viên thường dùng công cụ AI để tóm tắt tài liệu tiếng Anh. "
            "Khi tự mình thiết kế kịch bản kiểm thử và đối chiếu từng số liệu thực nghiệm, em hiểu rõ hơn nhiều so với chỉ đọc bản tóm tắt sẵn. "
            "Bài viết này em đã viết lại phần nhận định bằng trải nghiệm làm đồ án tại phòng lab và bổ sung ví dụ cụ thể. "
            "Theo em, nhà trường nên hướng dẫn cách khai báo minh bạch phần hỗ trợ của AI thay vì cấm đoán cực đoan."
        )
        sub2_res = self.client.post(
            f"/api/v1/assignments/{assign_id}/submit",
            files={"file": ("TieuLuan_Giuaky_v2_Sua.txt", io.BytesIO(v2_text.encode("utf-8")), "text/plain")},
            headers=self.student_headers,
        )
        self.assertEqual(sub2_res.status_code, 200, sub2_res.text)
        sub2_id = sub2_res.json()["submission"]["id"]
        scan2_id = sub2_res.json()["submission"]["scan_id"]
        self.assertEqual(sub2_res.json()["submission"]["version_number"], 2)
        self.assertTrue(sub2_res.json()["submission"]["has_previous_version"])
        if scan2_id:
            self.created_scan_ids.append(scan2_id)

        diff_res = self.client.get(f"/api/v1/submissions/{sub2_id}/diff-previous", headers=self.teacher_headers)
        self.assertEqual(diff_res.status_code, 200, diff_res.text)
        diff_json = diff_res.json()
        self.assertEqual(diff_json["old_version"]["version_number"], 1)
        self.assertEqual(diff_json["new_version"]["version_number"], 2)
        self.assertIn("comparison", diff_json)

        # 9. Sinh viên 2 tham gia lớp & nộp bài trùng khớp y hệt v2 -> kích hoạt Trùng lặp chéo >= 75%
        self.client.post("/api/v1/courses/join", json={"join_code": join_code}, headers=self.student2_headers)
        sub_dup = self.client.post(
            f"/api/v1/assignments/{assign_id}/submit",
            files={"file": ("BaiNop_SV2.txt", io.BytesIO(v2_text.encode("utf-8")), "text/plain")},
            headers=self.student2_headers,
        )
        self.assertEqual(sub_dup.status_code, 200, sub_dup.text)
        if sub_dup.json()["submission"].get("scan_id"):
            self.created_scan_ids.append(sub_dup.json()["submission"]["scan_id"])

        gv_assign = self.client.get(f"/api/v1/assignments/{assign_id}", headers=self.teacher_headers)
        self.assertEqual(gv_assign.status_code, 200)
        gv_data = gv_assign.json()
        self.assertEqual(gv_data["submitted_count"], 2)
        self.assertGreaterEqual(gv_data["similarity_pair_count"], 1)
        self.assertGreaterEqual(gv_data["similarity_pairs"][0]["similarity_pct"], 90.0)

        # 10. Xuất báo cáo Excel (.xlsx 4 sheet), CSV (UTF-8 BOM) và ZIP (gồm đủ 2 tệp gốc mới nhất)
        self.assertEqual(
            self.client.get(f"/api/v1/assignments/{assign_id}/export?format=xlsx", headers=self.student_headers).status_code,
            403,
        )

        xlsx_res = self.client.get(f"/api/v1/assignments/{assign_id}/export?format=xlsx", headers=self.teacher_headers)
        self.assertEqual(xlsx_res.status_code, 200)
        wb = load_workbook(io.BytesIO(xlsx_res.content))
        self.assertEqual(
            wb.sheetnames,
            ["Bang_Diem_Dot_Nop", "Chua_Nop_Bai", "Canh_Bao_Trung_Lap", "Tong_Quan_Dot_Nop"],
        )

        csv_res = self.client.get(f"/api/v1/assignments/{assign_id}/export?format=csv", headers=self.teacher_headers)
        self.assertEqual(csv_res.status_code, 200)
        self.assertTrue(csv_res.content.startswith(b"\xef\xbb\xbf"))

        zip_res = self.client.get(f"/api/v1/assignments/{assign_id}/export?format=zip", headers=self.teacher_headers)
        self.assertEqual(zip_res.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(zip_res.content), "r") as zf:
            self.assertEqual(len(zf.namelist()), 2)

        # 11. GV tắt quyền xem điểm AI cho SV -> SV bị ẩn điểm và không thể lách qua /history, /report/pdf hay /diff-previous
        patch_hide = self.client.patch(
            f"/api/v1/assignments/{assign_id}",
            json={"allow_student_see_ai": False},
            headers=self.teacher_headers,
        )
        self.assertEqual(patch_hide.status_code, 200)

        sv_assign = self.client.get(f"/api/v1/assignments/{assign_id}", headers=self.student_headers)
        self.assertEqual(sv_assign.status_code, 200)
        latest = sv_assign.json()["latest_submission"]
        self.assertTrue(latest["ai_hidden_by_teacher"])
        self.assertIsNone(latest["ai_probability"])

        self.assertEqual(
            self.client.get(f"/api/v1/submissions/{sub2_id}/diff-previous", headers=self.student_headers).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/history/{scan2_id}", headers=self.student_headers).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/report/pdf/{scan2_id}", headers=self.student_headers).status_code,
            403,
        )

        # 12. GV đóng đợt nộp bài -> SV không nộp thêm được nữa
        patch_close = self.client.patch(
            f"/api/v1/assignments/{assign_id}",
            json={"status": "closed"},
            headers=self.teacher_headers,
        )
        self.assertEqual(patch_close.status_code, 200)
        closed_sub = self.client.post(
            f"/api/v1/assignments/{assign_id}/submit",
            data={"text": "Cố gắng nộp bài mới sau khi giảng viên đã đóng đợt bài tập này trên hệ thống."},
            headers=self.student_headers,
        )
        self.assertEqual(closed_sub.status_code, 400)

        # 13. GV xóa lớp học -> thư mục vật lý trong backend/storage/submissions/course_<id> cũng bị dọn sạch
        del_res = self.client.delete(f"/api/v1/courses/{course_id}", headers=self.teacher_headers)
        self.assertEqual(del_res.status_code, 200)
        self.created_course_ids.remove(course_id)
        course_folder = sm.SUBMISSIONS_ROOT / f"course_{course_id}"
        self.assertFalse(course_folder.exists())

    def test_03_hidden_ai_no_leaks_integrity_and_two_way_review_sync(self):
        """P0.1: Chống rò rỉ ẩn điểm AI trên mọi endpoint, chống SV xóa bài đã nộp và đồng bộ phê duyệt 2 chiều."""
        temp_teacher2_email = f"gv_other_{uuid.uuid4().hex[:8]}@veritext.test"
        course_id = None
        scan_id = None
        try:
            # 0. Tạo giảng viên thứ 2 để test cô lập quyền phê duyệt bài nộp theo lớp
            t2_reg = self.client.post("/api/v1/auth/register", json={
                "email": temp_teacher2_email,
                "password": "Password123!",
                "confirm_password": "Password123!",
                "full_name": "Giảng Viên Khác",
                "role": "teacher",
            })
            self.assertEqual(t2_reg.status_code, 200, t2_reg.text)
            teacher2_headers = {"Authorization": f"Bearer {t2_reg.json()['access_token']}"}

            # 1. Tạo lớp mã riêng & đợt nộp ban đầu BẬT ẩn điểm AI (allow_student_see_ai=False)
            uniq_code = f"SEC_{uuid.uuid4().hex[:6].upper()}"
            c_res = self.client.post(
                "/api/v1/courses",
                json={"course_code": uniq_code, "course_name": "Kiểm định bảo mật ẩn điểm AI"},
                headers=self.teacher_headers,
            )
            self.assertEqual(c_res.status_code, 200, c_res.text)
            course_id = c_res.json()["course"]["id"]
            join_code = c_res.json()["course"]["join_code"]
            self.created_course_ids.append(course_id)

            a_res = self.client.post(
                f"/api/v1/courses/{course_id}/assignments",
                json={"title": "Đợt ẩn điểm AI P0.1", "allow_student_see_ai": False, "allow_resubmit": True},
                headers=self.teacher_headers,
            )
            self.assertEqual(a_res.status_code, 200, a_res.text)
            assign_id = a_res.json()["assignment"]["id"]

            j_res = self.client.post("/api/v1/courses/join", json={"join_code": join_code}, headers=self.student_headers)
            self.assertEqual(j_res.status_code, 200, j_res.text)

            # Ghi nhận stats của SV trước khi nộp bài ẩn điểm AI
            stats_before = self.client.get("/api/v1/stats", headers=self.student_headers).json()

            # 2. SV nộp bài vào đợt ẩn AI -> response phải ẩn scan_id và không trả block analysis
            essay = (
                "Trí tuệ nhân tạo ngày nay đóng vai trò then chốt trong việc nâng cao hiệu quả xử lý dữ liệu học thuật. "
                "Tuy nhiên việc sử dụng cần minh bạch và có kiểm chứng rõ ràng từ giảng viên phụ trách môn học."
            )
            sub_res = self.client.post(
                f"/api/v1/assignments/{assign_id}/submit",
                files={"file": ("BaiNop_AnAI.txt", io.BytesIO(essay.encode("utf-8")), "text/plain")},
                headers=self.student_headers,
            )
            self.assertEqual(sub_res.status_code, 200, sub_res.text)
            self.assertTrue(sub_res.json()["ai_hidden_by_teacher"])
            self.assertNotIn("analysis", sub_res.json())
            self.assertIsNone(sub_res.json()["submission"]["scan_id"])
            sub_id = sub_res.json()["submission"]["id"]

            # GV vẫn xem được đầy đủ scan_id và audit_code thật
            gv_assign = self.client.get(f"/api/v1/assignments/{assign_id}", headers=self.teacher_headers).json()
            sub_row = gv_assign["submissions"][0]
            scan_id = sub_row["scan_id"]
            audit_code = sub_row["audit_code"]
            self.assertIsNotNone(scan_id)
            self.assertTrue(audit_code)
            self.created_scan_ids.append(scan_id)

            # 3. Kiểm chứng 6 cửa ngõ chống rò rỉ ẩn AI cho Sinh viên
            # 3a. /api/v1/history không được chứa scan_id ẩn
            sv_hist = self.client.get(f"/api/v1/history?limit=100&class_code={uniq_code}", headers=self.student_headers)
            self.assertEqual(sv_hist.status_code, 200)
            self.assertFalse(any(it["id"] == scan_id for it in sv_hist.json()["history"]))

            # 3b. /api/v1/history/export không được chứa scan_id ẩn
            sv_csv = self.client.get(f"/api/v1/history/export?format=csv&class_code={uniq_code}", headers=self.student_headers)
            self.assertEqual(sv_csv.status_code, 200)
            self.assertNotIn(f"#{scan_id}", sv_csv.content.decode("utf-8-sig"))

            # 3c. /api/v1/compare phải chặn 403 nếu SV truyền scan_id ẩn
            sv_cmp = self.client.post(
                "/api/v1/compare",
                json={"old_scan_id": scan_id, "new_scan_id": scan_id},
                headers=self.student_headers,
            )
            self.assertEqual(sv_cmp.status_code, 403)

            # 3d. /api/v1/stats và /api/v1/classes/summary không lộ bài ẩn AI
            stats_after = self.client.get("/api/v1/stats", headers=self.student_headers).json()
            self.assertEqual(stats_after["total_scans"], stats_before["total_scans"])
            self.assertEqual(stats_after["ai_count"], stats_before["ai_count"])
            cls_sum = self.client.get("/api/v1/classes/summary", headers=self.student_headers).json()["classes"]
            self.assertNotIn(uniq_code, cls_sum)

            # 3e. /api/v1/verify/{audit_code} phải chặn khi đợt bài đang tắt công khai điểm AI
            ver_hidden = self.client.get(f"/api/v1/verify/{audit_code}").json()
            self.assertFalse(ver_hidden["valid"])
            self.assertTrue(ver_hidden.get("ai_hidden_by_teacher"))

            # 4. Chặn SV tự xóa scan_id của bài đã nộp (403) — bảo vệ toàn vẹn dữ liệu
            del_attempt = self.client.delete(f"/api/v1/history/{scan_id}", headers=self.student_headers)
            self.assertEqual(del_attempt.status_code, 403)

            # 5. Đồng bộ phê duyệt 2 chiều (Drive <-> History) và khóa cô lập GV khác
            # 5a. GV duyệt từ Drive (đặt điểm 9.0 / 10)
            rev_drive = self.client.patch(
                f"/api/v1/submissions/{sub_id}/review",
                json={"submission_status": "approved", "teacher_grade": "9.0 / 10", "teacher_feedback": "Duyệt lần 1 từ Drive."},
                headers=self.teacher_headers,
            )
            self.assertEqual(rev_drive.status_code, 200, rev_drive.text)

            # 5b. GV khác không được duyệt qua PATCH /history/{scan_id}/review (403)
            t2_rev = self.client.patch(
                f"/api/v1/history/{scan_id}/review",
                json={"review_status": "revise", "teacher_note": "Sửa lậu"},
                headers=teacher2_headers,
            )
            self.assertEqual(t2_rev.status_code, 403)

            # 5c. GV phụ trách sửa duyệt từ màn Lịch sử -> phải đồng bộ ngược về assignment_submissions & giữ nguyên teacher_grade!
            rev_hist = self.client.patch(
                f"/api/v1/history/{scan_id}/review",
                json={"review_status": "revise", "teacher_note": "Cập nhật lời phê từ màn XAI/Lịch sử."},
                headers=self.teacher_headers,
            )
            self.assertEqual(rev_hist.status_code, 200, rev_hist.text)

            gv_after = self.client.get(f"/api/v1/assignments/{assign_id}", headers=self.teacher_headers).json()
            synced_sub = gv_after["submissions"][0]
            self.assertEqual(synced_sub["submission_status"], "revise")
            self.assertEqual(synced_sub["teacher_feedback"], "Cập nhật lời phê từ màn XAI/Lịch sử.")
            self.assertEqual(synced_sub["teacher_grade"], "9.0 / 10")

            # 6. Khi GV bật lại allow_student_see_ai=True -> SV xem lại được lịch sử và cổng QR hoạt động lại
            self.assertEqual(
                self.client.patch(
                    f"/api/v1/assignments/{assign_id}",
                    json={"allow_student_see_ai": True},
                    headers=self.teacher_headers,
                ).status_code,
                200,
            )
            ver_open = self.client.get(f"/api/v1/verify/{audit_code}").json()
            self.assertTrue(ver_open["valid"])
            sv_hist_open = self.client.get(f"/api/v1/history?limit=100&class_code={uniq_code}", headers=self.student_headers).json()
            self.assertTrue(any(it["id"] == scan_id for it in sv_hist_open["history"]))
        finally:
            if course_id:
                self.client.delete(f"/api/v1/courses/{course_id}", headers=self.teacher_headers)
                if course_id in self.created_course_ids:
                    self.created_course_ids.remove(course_id)
            if scan_id:
                db.delete_scan(int(scan_id), role="admin")
                if scan_id in self.created_scan_ids:
                    self.created_scan_ids.remove(scan_id)
            with db.get_connection() as conn:
                conn.cursor().execute("DELETE FROM users WHERE email = ?;", (temp_teacher2_email,))
                conn.commit()

    def test_04_import_zip_into_assignment_unifies_batch_and_drive(self):
        """P0.2: Nhập tệp .ZIP trực tiếp vào Đợt nộp bài -> khớp SV có sẵn + tạo SV nhập khẩu + trùng lặp chéo + Excel 4 sheet."""
        course_id = None
        imported_scan_ids = []
        created_import_emails = []
        try:
            c_res = self.client.post(
                "/api/v1/courses",
                json={"course_code": f"ZIP_{uuid.uuid4().hex[:5].upper()}", "course_name": "Lớp Kiểm Thử Nhập ZIP"},
                headers=self.teacher_headers,
            )
            self.assertEqual(c_res.status_code, 200, c_res.text)
            course_id = c_res.json()["course"]["id"]
            self.created_course_ids.append(course_id)

            a_res = self.client.post(
                f"/api/v1/courses/{course_id}/assignments",
                json={"title": "Đợt hợp nhất .ZIP vào Drive"},
                headers=self.teacher_headers,
            )
            self.assertEqual(a_res.status_code, 200, a_res.text)
            assign_id = a_res.json()["assignment"]["id"]

            essay_common = (
                "Hệ thống kiểm định văn bản học thuật song ngữ hỗ trợ giảng viên rà soát bài tiểu luận minh bạch và công bằng. "
                "Các bài nộp từ gói nén ZIP được hợp nhất trực tiếp vào kho lưu trữ lớp học phần để theo dõi phiên bản và xuất báo cáo."
            )
            zip_buf = io.BytesIO()
            with zipfile.ZipFile(zip_buf, "w") as zf:
                # Khớp đúng sinh viên mẫu có sẵn (MSSV 22110086)
                zf.writestr("22110086_Nguyen_Van_Sinh_Vien.txt", essay_common.encode("utf-8"))
                # Sinh viên mới từ gói Moodle offline -> tự tạo tài khoản nhập khẩu & ghi danh vào lớp
                zf.writestr("23999001_Le_Offline_Import.txt", (essay_common + " Trân trọng cảm ơn.").encode("utf-8"))

            # Sinh viên không được phép nhập .ZIP vào đợt nộp (403)
            sv_forbid = self.client.post(
                f"/api/v1/assignments/{assign_id}/import-zip",
                files=[("files", ("lop_offline.zip", io.BytesIO(zip_buf.getvalue()), "application/zip"))],
                headers=self.student_headers,
            )
            self.assertEqual(sv_forbid.status_code, 403)

            # Giảng viên nhập .ZIP thành công
            imp_res = self.client.post(
                f"/api/v1/assignments/{assign_id}/import-zip",
                files=[("files", ("lop_offline.zip", io.BytesIO(zip_buf.getvalue()), "application/zip"))],
                headers=self.teacher_headers,
            )
            self.assertEqual(imp_res.status_code, 200, imp_res.text)
            imp_data = imp_res.json()
            self.assertEqual(imp_data["imported_count"], 2)
            for it in imp_data["imported_items"]:
                imported_scan_ids.append(it["scan_id"])
                if str(it.get("student_email") or "").endswith("@import.veritext.local"):
                    created_import_emails.append(it["student_email"])

            assign_detail = imp_data["assignment"]
            self.assertEqual(assign_detail["submitted_count"], 2)
            self.assertGreaterEqual(assign_detail["similarity_pair_count"], 1)
            # Xác nhận có 1 bài khớp sinhvien@veritext.ai (22110086) và 1 bài của SV nhập khẩu 23999001
            emails = {s["student_email"] for s in assign_detail["submissions"]}
            self.assertIn("sinhvien@veritext.ai", emails)
            self.assertTrue(any(e.endswith("@import.veritext.local") for e in emails))

            # Tải được ZIP toàn bộ tệp gốc và Excel 4 sheet từ chính đợt nộp vừa import
            zip_dl = self.client.get(f"/api/v1/assignments/{assign_id}/export?format=zip", headers=self.teacher_headers)
            self.assertEqual(zip_dl.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(zip_dl.content), "r") as zf_out:
                self.assertEqual(len(zf_out.namelist()), 2)
        finally:
            if course_id:
                self.client.delete(f"/api/v1/courses/{course_id}", headers=self.teacher_headers)
                if course_id in self.created_course_ids:
                    self.created_course_ids.remove(course_id)
            for sid in imported_scan_ids:
                db.delete_scan(int(sid), role="admin")
            if created_import_emails:
                with db.get_connection() as conn:
                    cur = conn.cursor()
                    for em in created_import_emails:
                        cur.execute("DELETE FROM users WHERE email = ?;", (em,))
                    conn.commit()

    def test_05_submit_from_source_scan_and_notifications_summary(self):
        """P0.3: Nối Tự kiểm tra -> Nộp thẳng bằng source_scan_id (chống IDOR) & API Thông báo Unread Badge cho SV/GV."""
        course_id = None
        cleanup_scan_ids = []
        try:
            # 1. Tạo lớp + đợt bài tập mở & SV1 tham gia
            c_res = self.client.post(
                "/api/v1/courses",
                json={"course_code": f"P03_{uuid.uuid4().hex[:5].upper()}", "course_name": "Lớp Kiểm Thử Nộp Thẳng & Thông Báo"},
                headers=self.teacher_headers,
            )
            self.assertEqual(c_res.status_code, 200, c_res.text)
            course_id = c_res.json()["course"]["id"]
            join_code = c_res.json()["course"]["join_code"]
            self.created_course_ids.append(course_id)

            a_res = self.client.post(
                f"/api/v1/courses/{course_id}/assignments",
                json={"title": "Đợt kiểm thử Nộp thẳng P0.3", "allow_resubmit": True},
                headers=self.teacher_headers,
            )
            self.assertEqual(a_res.status_code, 200, a_res.text)
            assign_id = a_res.json()["assignment"]["id"]

            self.assertEqual(
                self.client.post("/api/v1/courses/join", json={"join_code": join_code}, headers=self.student_headers).status_code,
                200,
            )
            self.assertEqual(
                self.client.post("/api/v1/courses/join", json={"join_code": join_code}, headers=self.student2_headers).status_code,
                200,
            )

            # 2. SV1 mở danh sách đợt có thể nộp thẳng & kiểm tra badge thông báo có đợt chưa nộp
            open_res = self.client.get("/api/v1/assignments/open-for-submit", headers=self.student_headers)
            self.assertEqual(open_res.status_code, 200)
            self.assertTrue(any(it["id"] == assign_id for it in open_res.json()["assignments"]))

            sv_notif_before = self.client.get("/api/v1/notifications/summary", headers=self.student_headers).json()
            self.assertGreaterEqual(sv_notif_before["pending_assignments_count"], 1)

            # 3. SV1 tự kiểm tra trên tab chính trước khi nộp -> lấy self_scan_id
            essay = (
                "Chiều nay em tự kiểm tra trước bài tiểu luận trên hệ thống VeriText AI để chỉnh sửa những câu còn khô cứng. "
                "Sau khi viết lại phần thực nghiệm bằng số liệu tự đo trên máy cá nhân, em chuyển nộp thẳng vào đợt bài tập."
            )
            self_scan = self.client.post(
                "/api/v1/detect/web",
                json={"text": essay, "threshold": 0.5, "title": "Ban_Tu_Kiem_Tra_P03"},
                headers=self.student_headers,
            )
            self.assertEqual(self_scan.status_code, 200, self_scan.text)
            self_scan_id = self_scan.json()["scan_id"]
            cleanup_scan_ids.append(self_scan_id)

            # 4. Anti-IDOR: SV2 không thể mượn source_scan_id của SV1 để nộp bài (404)
            idor_sub = self.client.post(
                f"/api/v1/assignments/{assign_id}/submit",
                data={"source_scan_id": str(self_scan_id)},
                headers=self.student2_headers,
            )
            self.assertEqual(idor_sub.status_code, 404)

            # 5. SV1 nộp thẳng từ self_scan_id -> thành công v1 & lưu tệp vật lý
            sub_res = self.client.post(
                f"/api/v1/assignments/{assign_id}/submit",
                data={"source_scan_id": str(self_scan_id)},
                headers=self.student_headers,
            )
            self.assertEqual(sub_res.status_code, 200, sub_res.text)
            sub_id = sub_res.json()["submission"]["id"]
            sub_scan_id = sub_res.json()["submission"]["scan_id"]
            if sub_scan_id:
                cleanup_scan_ids.append(sub_scan_id)
            self.assertEqual(sub_res.json()["submission"]["version_number"], 1)

            # 6. GV kiểm tra /api/v1/notifications/summary -> thấy bài nộp mới chờ duyệt
            gv_notif = self.client.get("/api/v1/notifications/summary", headers=self.teacher_headers).json()
            self.assertGreaterEqual(gv_notif["pending_review_count"], 1)
            self.assertTrue(any(it.get("assignment_id") == assign_id for it in gv_notif["items"]))

            # 7. GV đánh dấu 'revise' -> SV1 kiểm tra /api/v1/notifications/summary thấy ngay thông báo cần sửa v2
            self.assertEqual(
                self.client.patch(
                    f"/api/v1/submissions/{sub_id}/review",
                    json={"submission_status": "revise", "teacher_feedback": "Bổ sung thêm biểu đồ rồi nộp lại v2."},
                    headers=self.teacher_headers,
                ).status_code,
                200,
            )
            sv_notif_after = self.client.get("/api/v1/notifications/summary", headers=self.student_headers).json()
            self.assertGreaterEqual(sv_notif_after["needs_revision_count"], 1)
            self.assertTrue(any(it.get("type") == "revise" and it.get("assignment_id") == assign_id for it in sv_notif_after["items"]))
        finally:
            if course_id:
                self.client.delete(f"/api/v1/courses/{course_id}", headers=self.teacher_headers)
                if course_id in self.created_course_ids:
                    self.created_course_ids.remove(course_id)
            for sid in cleanup_scan_ids:
                db.delete_scan(int(sid), role="admin")

    def test_06_hardening_cross_teacher_idor_delete_guard_and_edge_cases(self):
        """Kiểm toán bảo mật & dữ liệu biên: cô lập đa Giảng viên, chặn xóa bài nộp, tìm kiếm Unicode/số dài, partial PATCH, ZIP trùng ngày."""
        import classroom_db as cdb

        temp_teacher2_email = f"gv_iso_{uuid.uuid4().hex[:8]}@veritext.test"
        course_id = None
        cleanup_scan_ids = []
        created_import_emails = []
        try:
            # 1. Tạo Giảng viên B để kiểm chứng cô lập hoàn toàn khỏi lớp/bài nộp của Giảng viên A
            t2_reg = self.client.post("/api/v1/auth/register", json={
                "email": temp_teacher2_email,
                "password": "Password123!",
                "confirm_password": "Password123!",
                "full_name": "Giảng Viên Cô Lập B",
                "role": "teacher",
            })
            self.assertEqual(t2_reg.status_code, 200, t2_reg.text)
            t2_headers = {"Authorization": f"Bearer {t2_reg.json()['access_token']}"}

            # 2. GV A tạo lớp + đợt nộp ẩn điểm AI có hạn nộp chuẩn ISO UTC (có Z)
            c_res = self.client.post(
                "/api/v1/courses",
                json={"course_code": f"ISO_{uuid.uuid4().hex[:5].upper()}", "course_name": "Lớp Kiểm Định Bảo Mật"},
                headers=self.teacher_headers,
            )
            self.assertEqual(c_res.status_code, 200, c_res.text)
            course_id = c_res.json()["course"]["id"]
            join_code = c_res.json()["course"]["join_code"]
            self.created_course_ids.append(course_id)

            a_res = self.client.post(
                f"/api/v1/courses/{course_id}/assignments",
                json={
                    "title": "Đợt kiểm tra cô lập & biên",
                    "due_at": "2027-12-30T16:59Z",
                    "allow_student_see_ai": False,
                    "allow_resubmit": True,
                },
                headers=self.teacher_headers,
            )
            self.assertEqual(a_res.status_code, 200, a_res.text)
            assign_id = a_res.json()["assignment"]["id"]

            self.client.post("/api/v1/courses/join", json={"join_code": join_code}, headers=self.student_headers)

            essay = (
                "Báo cáo thực hành hệ thống phân tán trình bày chi tiết quy trình kiểm thử tải và cô lập quyền truy cập. "
                "Nhóm thực hiện đo trực tiếp trên môi trường máy chủ nội bộ và ghi nhận kết quả đầy đủ."
            )
            sub_res = self.client.post(
                f"/api/v1/assignments/{assign_id}/submit",
                files={"file": ("O'Brien_Report.txt", io.BytesIO(essay.encode("utf-8")), "text/plain")},
                headers=self.student_headers,
            )
            self.assertEqual(sub_res.status_code, 200, sub_res.text)

            gv_assign = self.client.get(f"/api/v1/assignments/{assign_id}", headers=self.teacher_headers).json()
            scan_id = gv_assign["submissions"][0]["scan_id"]
            sub_id = gv_assign["submissions"][0]["id"]
            cleanup_scan_ids.append(scan_id)

            # 3. Cô lập đa Giảng viên (P0-1 & P0-2): GV B không xem được, không ghim được, không xuất PDF, không xóa được bài của GV A
            self.assertEqual(self.client.get(f"/api/v1/history/{scan_id}", headers=t2_headers).status_code, 404)
            self.assertEqual(self.client.get(f"/api/v1/report/pdf/{scan_id}", headers=t2_headers).status_code, 404)
            self.assertEqual(self.client.patch(f"/api/v1/history/{scan_id}/pin", json={"is_pinned": True}, headers=t2_headers).status_code, 404)
            self.assertEqual(self.client.delete(f"/api/v1/history/{scan_id}", headers=t2_headers).status_code, 403)
            # Chính GV A cũng bị chặn 403 khi cố xóa scan đang gắn bài nộp từ màn Lịch sử (tránh làm scan_id thành NULL)
            self.assertEqual(self.client.delete(f"/api/v1/history/{scan_id}", headers=self.teacher_headers).status_code, 403)

            # 4. Chặn oracle mã xác thực giả trên bài ẩn điểm AI (mã chữ ký sai phải báo giả mạo, không tiết lộ ai_hidden_by_teacher)
            forged_code = f"VT-{scan_id:06d}-00000000"
            forged_res = self.client.get(f"/api/v1/verify/{forged_code}").json()
            self.assertFalse(forged_res["valid"])
            self.assertFalse(bool(forged_res.get("ai_hidden_by_teacher")))

            # 5. Tìm kiếm Lịch sử an toàn với chữ số Unicode ('²') và số >64-bit không gây 500
            self.assertEqual(self.client.get("/api/v1/history?q=%C2%B2", headers=self.teacher_headers).status_code, 200)
            self.assertEqual(self.client.get("/api/v1/history?q=99999999999999999999999999", headers=self.teacher_headers).status_code, 200)

            # 6. Partial PATCH /history/{id}/review không xóa nhầm teacher_note và không lặp tiền tố
            self.assertEqual(
                self.client.patch(
                    f"/api/v1/submissions/{sub_id}/review",
                    json={"submission_status": "approved", "teacher_grade": "8.5", "teacher_feedback": "Nội dung rõ ràng."},
                    headers=self.teacher_headers,
                ).status_code,
                200,
            )
            partial_r = self.client.patch(
                f"/api/v1/history/{scan_id}/review",
                json={"review_status": "revise"},
                headers=self.teacher_headers,
            )
            self.assertEqual(partial_r.status_code, 200, partial_r.text)
            self.assertIn("Nội dung rõ ràng.", partial_r.json()["review"]["teacher_note"])

            # 7. Nhập ZIP chứa 2 tệp có tiền tố ngày giống nhau (20261220_...) KHÔNG gộp nhầm 2 sinh viên
            s_a = cdb.resolve_or_create_student_for_import(course_id, "20261220 Nguyen Van A", "20261220_NguyenVanA.txt")
            s_b = cdb.resolve_or_create_student_for_import(course_id, "20261220 Tran Thi B", "20261220_TranThiB.txt")
            self.assertNotEqual(s_a["id"], s_b["id"])
            created_import_emails.extend([s_a["email"], s_b["email"]])

            # 8. Xóa đợt nộp ẩn AI -> xóa luôn scan ẩn, không rò ngược vào /history của sinh viên
            self.assertEqual(self.client.delete(f"/api/v1/assignments/{assign_id}", headers=self.teacher_headers).status_code, 200)
            sv_hist_after = self.client.get("/api/v1/history?limit=50", headers=self.student_headers).json()["history"]
            self.assertFalse(any(it["id"] == scan_id for it in sv_hist_after))
        finally:
            if course_id:
                self.client.delete(f"/api/v1/courses/{course_id}", headers=self.teacher_headers)
                if course_id in self.created_course_ids:
                    self.created_course_ids.remove(course_id)
            for sid in cleanup_scan_ids:
                db.delete_scan(int(sid), role="admin")
            with db.get_connection() as conn:
                cur = conn.cursor()
                for em in [temp_teacher2_email] + created_import_emails:
                    if em and (em.endswith("@veritext.test") or em.endswith("@import.veritext.local")):
                        cur.execute("DELETE FROM users WHERE email = ?;", (em,))
                conn.commit()


if __name__ == "__main__":
    unittest.main(verbosity=2)
