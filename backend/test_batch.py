"""
Unit Tests cho Module Chấm Bài Cả Lớp (.ZIP / Multi-file) & Xuất Excel/CSV (batch_processor.py)
"""

import io
import os
import sys
import unittest
import zipfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import batch_processor as bp


class TestBatchProcessor(unittest.TestCase):
    def test_01_safe_zip_extraction_and_zip_slip_guard(self):
        """Giải nén ZIP hợp lệ, chặn đường dẫn Zip Slip và bỏ qua rác __MACOSX / file quá ngắn."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("22110001_Nguyen_Van_A.txt", "Đây là một bài tiểu luận hợp lệ có nhiều hơn năm từ để kiểm tra.".encode("utf-8"))
            zf.writestr("__MACOSX/._hidden.txt", b"junk macos file with many words here ignored")
            zf.writestr("../../evil_path.txt", b"Attempted path traversal attack should be ignored safely")
            zf.writestr("short.txt", b"Too short")
            zf.writestr("image.png", b"\x89PNG\r\n")

        valid_docs, skipped = bp.extract_files_from_uploads([("class_batch.zip", buf.getvalue())])
        self.assertEqual(len(valid_docs), 1)
        self.assertEqual(valid_docs[0]["filename"], "22110001_Nguyen_Van_A.txt")
        self.assertEqual(valid_docs[0]["student_label"], "22110001 Nguyen Van A")
        self.assertGreaterEqual(len(skipped), 1)

    def test_02_excel_and_csv_export_generation(self):
        """Sinh file .XLSX hợp lệ (2 sheet) và .CSV chuẩn UTF-8 BOM không lỗi font."""
        sample_batch = {
            "id": 7,
            "batch_name": "K16 - Kiểm thử phần mềm",
            "teacher_name": "TS. Hoàng Văn Thầy",
            "created_at": "2026-11-26 00:15:00",
            "total_files": 2,
            "high_risk_count": 1,
            "moderate_risk_count": 0,
            "safe_count": 1,
            "bypass_count": 1,
            "avg_ai_probability": 0.55,
            "submissions": [
                {
                    "scan_id": 101,
                    "title": "sv1.txt",
                    "student_label": "22110001 Nguyen Van A",
                    "language": "vi",
                    "verdict": "AI-generated",
                    "ai_probability": 0.94,
                    "word_count": 150,
                    "burstiness_score": 22.5,
                    "perplexity_score": 31.0,
                    "has_bypass_warning": True,
                    "authorship_tier": "AI_PURE",
                    "risk_level": "high",
                    "inference_time_ms": 145.2,
                },
                {
                    "scan_id": 102,
                    "title": "sv2.txt",
                    "student_label": "22110002 Tran Thi B",
                    "language": "en",
                    "verdict": "Human-written",
                    "ai_probability": 0.16,
                    "word_count": 180,
                    "burstiness_score": 71.0,
                    "perplexity_score": 78.5,
                    "has_bypass_warning": False,
                    "authorship_tier": "HUMAN_PURE",
                    "risk_level": "safe",
                    "inference_time_ms": 210.4,
                },
            ],
        }

        xlsx_bytes = bp.generate_batch_excel_bytes(sample_batch)
        self.assertTrue(xlsx_bytes[:2] == b"PK")  # Chuẩn nén ZIP của định dạng .xlsx
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        self.assertIn("Bang_Diem_Kiem_Dinh", wb.sheetnames)
        self.assertIn("Tong_Quan_Lop_Hoc", wb.sheetnames)
        ws = wb["Bang_Diem_Kiem_Dinh"]
        self.assertEqual(ws["B5"].value, "22110001 Nguyen Van A")
        self.assertEqual(ws["H5"].value, "CÓ (Lách luật)")

        csv_bytes = bp.generate_batch_csv_bytes(sample_batch)
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))  # UTF-8 BOM
        csv_text = csv_bytes.decode("utf-8-sig")
        self.assertIn("22110001 Nguyen Van A", csv_text)
        self.assertRegex(csv_text, r"VT-000101-[A-F0-9]{8}")

    def test_03_docx_tables_utf8_bom_and_demo_zip(self):
        """Kiểm tra đọc bảng trong .DOCX, xử lý .TXT UTF-8 BOM, phân rủi ro theo ngưỡng và giải nén file Demo ZIP thật."""
        import docx
        from file_parser import extract_text_from_file

        # 1. File .TXT có UTF-8 BOM không giữ ký tự \ufeff ở đầu
        bom_txt = "\ufeffBài tiểu luận kiểm thử định dạng Windows Notepad hợp lệ.".encode("utf-8")
        txt_out, ext = extract_text_from_file("notepad_bom.txt", bom_txt)
        self.assertEqual(ext, "txt")
        self.assertFalse(txt_out.startswith("\ufeff"))

        # 1b. Kiểm tra bóc tách nhãn sinh viên từ thư mục Moodle/LMS ZIP
        moodle_lbl = bp.parse_student_label("22110001_NguyenVanA_88421_assignsubmission_file_/bai_nop.docx")
        self.assertIn("22110001 NguyenVanA", moodle_lbl)
        self.assertIn("bai nop", moodle_lbl)

        # 2. File .DOCX chỉ có nội dung trong bảng (Table) vẫn phải trích xuất được
        doc = docx.Document()
        tbl = doc.add_table(rows=1, cols=2)
        tbl.cell(0, 0).text = "Sinh viên: Nguyễn Văn A"
        tbl.cell(0, 1).text = "Nội dung bài làm nằm hoàn toàn trong bảng biểu học thuật."
        docx_buf = io.BytesIO()
        doc.save(docx_buf)
        docx_text, ext2 = extract_text_from_file("table_essay.docx", docx_buf.getvalue())
        self.assertEqual(ext2, "docx")
        self.assertIn("bảng biểu học thuật", docx_text)

        # 3. Phân rủi ro nhất quán theo ngưỡng strict (30%)
        self.assertEqual(bp.classify_risk_level(0.38, False, threshold=0.30), "moderate")
        self.assertEqual(bp.classify_risk_level(0.25, False, threshold=0.30), "safe")
        self.assertEqual(bp.classify_risk_level(0.20, True, threshold=0.50), "high")

        # 4. Giải nén thử bộ dữ liệu Demo vấn đáp thật (docs/demo_samples/Lop_K16_TieuLuan_Demo.zip)
        demo_zip_path = os.path.abspath(os.path.join(BASE_DIR, "..", "docs", "demo_samples", "Lop_K16_TieuLuan_Demo.zip"))
        if os.path.exists(demo_zip_path):
            with open(demo_zip_path, "rb") as f:
                valid_docs, _ = bp.extract_files_from_uploads([("Lop_K16_TieuLuan_Demo.zip", f.read())])
            self.assertGreaterEqual(len(valid_docs), 5)

    def test_04_ocr_image_and_scanned_pdf_extraction(self):
        """Kiểm tra trích xuất OCR ngoại tuyến từ ảnh (.PNG) và PDF ảnh scan (không có lớp text)."""
        from PIL import Image, ImageDraw, ImageFont
        import pymupdf
        from file_parser import extract_text_with_meta

        img = Image.new("RGB", (1300, 320), color="white")
        draw = ImageDraw.Draw(img)
        font_path = r"C:\Windows\Fonts\arial.ttf"
        font = ImageFont.truetype(font_path, 34) if os.path.exists(font_path) else ImageFont.load_default()
        draw.text((30, 50), "Trí tuệ nhân tạo đóng vai trò then chốt trong giáo dục đại học.", fill="black", font=font)
        draw.text((30, 140), "Artificial intelligence transforms academic research and software testing.", fill="black", font=font)

        png_buf = io.BytesIO()
        img.save(png_buf, format="PNG")
        png_bytes = png_buf.getvalue()

        # 1. Test OCR trực tiếp từ ảnh .PNG
        img_meta = extract_text_with_meta("anh_chup_bai_lam.png", png_bytes)
        self.assertTrue(img_meta["ocr_used"])
        self.assertEqual(img_meta["extension"], "png")
        self.assertIn("giáo dục", img_meta["text"].lower())
        self.assertIn("artificial intelligence", img_meta["text"].lower())

        # 2. Tạo PDF ảnh scan thuần (chỉ chèn raster image, không có lớp text)
        pdf_doc = pymupdf.open()
        page = pdf_doc.new_page(width=1300, height=320)
        page.insert_image(page.rect, stream=png_bytes)
        scanned_pdf_bytes = pdf_doc.tobytes()
        pdf_doc.close()

        pdf_meta = extract_text_with_meta("bai_nop_scan.pdf", scanned_pdf_bytes)
        self.assertTrue(pdf_meta["ocr_used"])
        self.assertEqual(pdf_meta["extension"], "pdf")
        self.assertEqual(pdf_meta["ocr_pages"], 1)
        self.assertIn("artificial intelligence", pdf_meta["text"].lower())

    def test_05_cross_student_similarity_and_history_export(self):
        """Kiểm tra Đợt 3: Tương đồng chéo nội bộ lớp học (TF-IDF Cosine), Sheet 3 Excel & Xuất Lịch sử Excel/CSV."""
        docs = [
            {
                "scan_id": 201,
                "filename": "22110001_svA.txt",
                "student_label": "22110001 Nguyen Van A",
                "text": (
                    "Trí tuệ nhân tạo đang thay đổi mạnh mẽ phương pháp giảng dạy và học tập trong các trường đại học hiện nay. "
                    "Hệ thống kiểm định văn bản song ngữ giúp giảng viên đánh giá khách quan tính trung thực học thuật của bài tiểu luận."
                ),
            },
            {
                "scan_id": 202,
                "filename": "22110002_svB.txt",
                "student_label": "22110002 Tran Van B",
                "text": (
                    "Trí tuệ nhân tạo đang thay đổi mạnh mẽ phương pháp giảng dạy và học tập trong các trường đại học hiện nay. "
                    "Hệ thống kiểm định văn bản song ngữ giúp giảng viên đánh giá khách quan tính trung thực học thuật của bài tiểu luận sinh viên."
                ),
            },
            {
                "scan_id": 203,
                "filename": "22110003_svC.txt",
                "student_label": "22110003 Le Thi C",
                "text": (
                    "Hôm qua mình đi thư viện tìm tài liệu về mạng máy tính và giao thức định tuyến OSPF cho bài thực hành tuần này. "
                    "Việc cấu hình router trên Cisco Packet Tracer mất gần hai tiếng nhưng chạy thông mạng ngay từ lần đầu."
                ),
            },
        ]
        pairs = bp.detect_cross_student_similarity(docs, threshold=0.75)
        self.assertEqual(len(pairs), 1)
        self.assertGreaterEqual(pairs[0]["similarity_pct"], 85.0)
        self.assertEqual(pairs[0]["scan_id_a"], 201)
        self.assertEqual(pairs[0]["scan_id_b"], 202)

        # Kiểm tra Sheet 3 Cảnh báo Trùng lặp Chéo trong Excel lớp học
        batch_xlsx = bp.generate_batch_excel_bytes({
            "id": 9,
            "batch_name": "K16 - Kiểm tra trùng lặp",
            "teacher_name": "TS. Hoàng Văn Thầy",
            "created_at": "2026-12-04 00:10:00",
            "total_files": 3,
            "high_risk_count": 2,
            "moderate_risk_count": 0,
            "safe_count": 1,
            "bypass_count": 0,
            "avg_ai_probability": 0.65,
            "similarity_pairs": pairs,
            "submissions": [],
        })
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(batch_xlsx))
        self.assertIn("Canh_Bao_Trung_Lap", wb.sheetnames)
        ws3 = wb["Canh_Bao_Trung_Lap"]
        self.assertEqual(ws3["B5"].value, "22110001 Nguyen Van A")
        self.assertEqual(ws3["C5"].value, "22110002 Tran Van B")

        # Kiểm tra Xuất Excel & CSV cho Lịch sử cá nhân (chống Formula Injection)
        sample_hist = [
            {
                "id": 301,
                "timestamp": "2026-12-04 00:10:00",
                "title": "=CMD|' /C calc'!A0",
                "class_code": "SE347-K16",
                "author_name": "TS. Hoàng Văn Thầy",
                "language": "vi",
                "word_count": 120,
                "verdict": "AI-generated",
                "ai_probability": 0.91,
                "review_status": "revise",
                "teacher_note": "Cần viết lại đoạn 1",
                "has_bypass_warning": False,
                "is_pinned": True,
            }
        ]
        h_xlsx = bp.generate_history_excel_bytes(sample_hist, user_label="TS. Hoàng Văn Thầy", filter_summary="Lớp=SE347-K16")
        wb_h = load_workbook(io.BytesIO(h_xlsx))
        self.assertIn("Nhat_Ky_Tham_Dinh", wb_h.sheetnames)
        self.assertIn("Thong_Ke_Loc", wb_h.sheetnames)
        self.assertTrue(str(wb_h["Nhat_Ky_Tham_Dinh"]["E5"].value).startswith("'="))

        h_csv = bp.generate_history_csv_bytes(sample_hist)
        self.assertTrue(h_csv.startswith(b"\xef\xbb\xbf"))
        self.assertIn("SE347-K16", h_csv.decode("utf-8-sig"))

    def test_06_excel_ctrl_char_sanitization_and_zip_resilience(self):
        """Kiểm tra chống lỗi IllegalCharacterError (ký tự điều khiển) trên cả 3 bộ xuất Excel & chịu lỗi ZIP."""
        from openpyxl import load_workbook

        # 1. Ký tự điều khiển \x0b (Word Shift+Enter) và \x0c (PDF form feed) không làm sập openpyxl
        dirty_hist = [{
            "id": 401,
            "timestamp": "2026-12-20 10:00:00",
            "title": "Bài tập\x0bChương 1\x0cTest",
            "class_code": "=CLASS\x07",
            "author_name": "Nguyễn\x00Văn A",
            "language": "vi",
            "word_count": 88,
            "verdict": "Human-written",
            "ai_probability": 0.12,
            "review_status": "approved",
            "teacher_note": "Tốt\x0bnhưng cần căn lề\x1f",
            "has_bypass_warning": False,
            "is_pinned": False,
        }]
        xlsx_bytes = bp.generate_history_excel_bytes(dirty_hist, user_label="=GV\x0bTest", filter_summary="q=\x0cabc")
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        self.assertIn("Nhat_Ky_Tham_Dinh", wb.sheetnames)
        self.assertNotIn("\x0b", str(wb["Nhat_Ky_Tham_Dinh"]["E5"].value))

        # 2. PDF None-safety (details=None / numeric=None không làm sập pdf_report)
        from pdf_report import generate_pdf_report
        pdf_bytes = generate_pdf_report({
            "id": 999,
            "title": "Biên bản test biên",
            "language": "vi",
            "word_count": None,
            "char_count": None,
            "ai_probability": None,
            "details": None,
        })
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

        # 3. Domain Whitelist so khớp theo ranh giới từ (không miễn trừ nhầm "AI" bên trong chữ "vai")
        import text_forensics as tfx
        xai_res = tfx.analyze_linguistic_xai(
            "Trí tuệ nhân tạo đóng vai trò then chốt trong bối cảnh hiện nay. "
            "Giải pháp này đóng vai trò then chốt với ngành phần mềm.",
            language="vi",
            domain_whitelist=["AI"],
        )
        self.assertNotIn("đóng vai trò then chốt", xai_res.get("whitelisted_excluded", []))
        self.assertGreaterEqual(xai_res.get("ai_cliche_count", 0), 2)

    def test_07_multi_encoding_txt_header_docx_corrupt_guards_and_long_vi_zip_names(self):
        """Kiểm tra Hạng mục 2: TXT UTF-16/CP1258, DOCX chỉ có Header/Bảng, chặn PDF/DOCX hỏng (ValueError) và tên tệp tiếng Việt siêu dài trong ZIP."""
        import docx
        import unicodedata
        from file_parser import extract_text_with_meta

        # 1. TXT lưu bằng UTF-16 LE (Windows Notepad Unicode) & UTF-16 BE
        vi_sample = "Báo cáo thực nghiệm kiểm định văn bản tiếng Việt lưu định dạng Unicode UTF-16 chuẩn xác."
        res_u16le = extract_text_with_meta("note_utf16le.txt", vi_sample.encode("utf-16"))
        self.assertEqual(res_u16le["text"], vi_sample)
        res_u16be = extract_text_with_meta("note_utf16be.txt", b"\xfe\xff" + vi_sample.encode("utf-16-be"))
        self.assertEqual(res_u16be["text"], vi_sample)

        # 2. DOCX chỉ có nội dung trong Header (thân bài rỗng)
        d_buf = io.BytesIO()
        doc = docx.Document()
        doc.sections[0].header.paragraphs[0].text = "Biểu mẫu hành chính chỉ đặt tiêu đề và nội dung ở phần đầu trang Word."
        doc.save(d_buf)
        res_hdr = extract_text_with_meta("header_only.docx", d_buf.getvalue())
        self.assertIn("Biểu mẫu hành chính", res_hdr["text"])

        # 3. Tệp rỗng 0 byte, DOCX hỏng và PDF hỏng đều ném ValueError sạch (không crash 500)
        with self.assertRaises(ValueError):
            extract_text_with_meta("empty.txt", b"")
        with self.assertRaises(ValueError):
            extract_text_with_meta("broken.docx", b"not-a-valid-zip-docx")
        with self.assertRaises(ValueError):
            extract_text_with_meta("broken.pdf", b"%PDF-1.4 corrupted binary stream")

        # 4. Tên tệp tiếng Việt tổ hợp NFD siêu dài (> 240 ký tự) trong gói .ZIP được chuẩn hóa NFC & cắt an toàn <= 200 ký tự giữ đuôi .txt
        long_vi_nfd = unicodedata.normalize(
            "NFD",
            "2380601838_Phạm_Nguyễn_Hải_Quân_" + ("Tiểu_Luận_Kiểm_Định_Văn_Bản_AI_" * 9) + ".txt",
        )
        z_buf = io.BytesIO()
        with zipfile.ZipFile(z_buf, "w") as zf:
            zf.writestr(long_vi_nfd, vi_sample.encode("utf-8"))
        valid_docs, skipped = bp.extract_files_from_uploads([("lop_unicode.zip", z_buf.getvalue())])
        self.assertEqual(len(valid_docs), 1)
        self.assertEqual(len(skipped), 0)
        self.assertLessEqual(len(valid_docs[0]["filename"]), 200)
        self.assertTrue(valid_docs[0]["filename"].endswith(".txt"))
        self.assertEqual(valid_docs[0]["filename"], unicodedata.normalize("NFC", valid_docs[0]["filename"]))



if __name__ == "__main__":
    unittest.main()
