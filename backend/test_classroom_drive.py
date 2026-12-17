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


if __name__ == "__main__":
    unittest.main(verbosity=2)
