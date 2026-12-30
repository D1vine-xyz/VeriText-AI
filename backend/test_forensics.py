"""
Unit Tests cho Module Pháp y Văn bản, Anti-Bypass, Bộ lọc Học thuật & XAI (text_forensics.py)
Đồ án Chuyên ngành Kỹ thuật Phần mềm (Chủ đề 6): VeriText AI
"""

import os
import sys
import unittest

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import text_forensics as tfx


class TestTextForensics(unittest.TestCase):
    def test_01_detect_zero_width_and_homoglyph_bypass(self):
        """Phát hiện ký tự tàng hình Zero-Width và Cyrillic Homoglyph giả Latin, đồng thời khôi phục văn bản sạch."""
        poisoned = (
            "Trí\u200b tuệ\u200b nhân t\u0430o (AI) đóng v\u0430i trò then chốt tr\u043eng bối c\u0430nh chuyển đổi số."
        )
        report = tfx.detect_bypass_attempts(poisoned)
        self.assertTrue(report["has_bypass_warning"])
        self.assertEqual(report["zero_width_count"], 2)
        self.assertEqual(report["homoglyph_count"], 4)
        self.assertIn(report["risk_level"], ("MEDIUM", "HIGH"))
        self.assertNotIn("\u200b", report["sanitized_text"])
        self.assertNotIn("\u0430", report["sanitized_text"])
        self.assertIn("nhân tao", report["sanitized_text"])
        self.assertIn("trong bối canh", report["sanitized_text"])
        self.assertGreaterEqual(len(report["flagged_samples"]), 2)

    def test_02_clean_text_has_no_bypass_warning(self):
        """Văn bản sạch bình thường không bị báo động nhầm Anti-Bypass."""
        clean = "Hôm nay trời mát mẻ, chúng tôi cùng nhau chuẩn bị báo cáo đồ án chuyên ngành kỹ thuật phần mềm."
        report = tfx.detect_bypass_attempts(clean)
        self.assertFalse(report["has_bypass_warning"])
        self.assertEqual(report["risk_level"], "NONE")
        self.assertEqual(report["total_anomalies"], 0)

    def test_03_academic_filters_quotes_and_references(self):
        """Bộ lọc học thuật bỏ đúng trích dẫn dài trong ngoặc kép và mục Tài liệu tham khảo cuối bài."""
        essay = (
            "Trong nghiên cứu này chúng tôi đánh giá hiệu năng của các mô hình ngôn ngữ lớn. "
            'Theo tác giả Nguyễn Văn A: "Trí tuệ nhân tạo đang tạo ra sự thay đổi mang tính cách mạng trong toàn bộ ngành giáo dục đại học hiện đại ngày nay." '
            "Kết quả thực nghiệm của nhóm cho thấy độ chính xác cải thiện rõ rệt trên tập kiểm thử độc lập.\n\n"
            "Tài liệu tham khảo:\n"
            "[1] Vaswani et al. (2017). Attention Is All You Need.\n"
            "[2] Nguyen & Nguyen (2020). PhoBERT."
        )
        res = tfx.apply_academic_filters(essay, filter_quotes=True, filter_references=True)
        self.assertTrue(res["filter_applied"])
        self.assertEqual(res["quotes_removed_count"], 1)
        self.assertTrue(res["references_stripped"])
        self.assertNotIn("Vaswani", res["filtered_text"])
        self.assertNotIn("cách mạng trong toàn bộ", res["filtered_text"])
        self.assertIn("Kết quả thực nghiệm của nhóm", res["filtered_text"])

    def test_04_linguistic_xai_vi_and_en(self):
        """Tính Burstiness, MATTR, Perplexity Proxy và bắt cụm từ văn mẫu AI song ngữ."""
        vi_ai = (
            "Trí tuệ nhân tạo đóng vai trò then chốt trong bối cảnh hiện nay. "
            "Không thể phủ nhận rằng công nghệ mang lại nhiều lợi ích vượt trội. "
            "Bên cạnh đó, hệ thống cũng đặt ra nhiều thách thức về bản quyền. "
            "Tóm lại, việc ứng dụng giải pháp kiểm định là vô cùng cấp thiết."
        )
        xai_vi = tfx.analyze_linguistic_xai(vi_ai, language="vi")
        self.assertGreaterEqual(xai_vi["ai_cliche_count"], 4)
        self.assertGreater(xai_vi["burstiness_score"], 0.0)
        self.assertGreater(xai_vi["perplexity_score"], 0.0)
        self.assertGreater(xai_vi["lexical_diversity"], 0.0)
        self.assertGreaterEqual(len(xai_vi["explanation_bullets"]), 2)

        en_ai = (
            "Furthermore, it is crucial to note that artificial intelligence plays a crucial role in modern education. "
            "In conclusion, developing multifaceted detection systems is of paramount importance."
        )
        xai_en = tfx.analyze_linguistic_xai(en_ai, language="en")
        self.assertGreaterEqual(xai_en["ai_cliche_count"], 4)

    def test_05_authorship_tier_classification(self):
        """Kiểm tra phân loại 4 mức độ can thiệp (Pure AI / Hybrid / Assisted / Human)."""
        # Hybrid: 2 câu đỏ xen kẽ 2 câu xanh
        hybrid_sents = [
            {"highlight_color": "green"},
            {"highlight_color": "red"},
            {"highlight_color": "red"},
            {"highlight_color": "green"},
        ]
        tier_hybrid = tfx.classify_authorship_tier(0.65, hybrid_sents, threshold=0.5)
        self.assertEqual(tier_hybrid["code"], "HYBRID_MIXED")

        # Pure AI
        ai_sents = [{"highlight_color": "red"}] * 4
        tier_ai = tfx.classify_authorship_tier(0.95, ai_sents, threshold=0.5)
        self.assertEqual(tier_ai["code"], "AI_PURE")

        # Pure Human
        human_sents = [{"highlight_color": "green"}] * 4
        tier_human = tfx.classify_authorship_tier(0.12, human_sents, threshold=0.5)
        self.assertEqual(tier_human["code"], "HUMAN_PURE")

    def test_06_resolve_threshold_presets(self):
        """Kiểm tra chuyển đổi đầy đủ 8 thể loại văn bản kiểm tra AI và ánh xạ ngược ngưỡng."""
        expected = {
            "strict": 0.30,
            "thesis": 0.35,
            "academic_essay": 0.40,
            "balanced": 0.50,
            "journalism": 0.55,
            "formal_doc": 0.60,
            "literature": 0.65,
            "lenient": 0.70,
        }
        presets = tfx.list_detection_presets()
        self.assertEqual(len(presets), len(expected))
        for key, exp_th in expected.items():
            th, lbl = tfx.resolve_threshold(0.5, key)
            self.assertAlmostEqual(th, exp_th)
            self.assertTrue(len(lbl) > 5)
            self.assertEqual(tfx.find_preset_by_threshold(exp_th), key)
            self.assertEqual(tfx.normalize_preset(key), key)
        # Fallback an toàn khi truyền mã lạ hoặc ngưỡng tùy chỉnh
        self.assertEqual(tfx.normalize_preset("unknown_genre"), "balanced")
        th_custom, lbl_custom = tfx.resolve_threshold(0.45, "unknown_genre")
        self.assertAlmostEqual(th_custom, 0.45)
        self.assertIn("45%", lbl_custom)

    def test_07_leading_utf8_bom_not_false_positive(self):
        """UTF-8 BOM hợp lệ ở đầu file Notepad không bị báo oan là Anti-Bypass, nhưng BOM giữa văn bản vẫn bị bắt."""
        clean_bom = "\ufeffĐây là một bài tiểu luận sạch được lưu từ Windows Notepad bằng UTF-8 BOM."
        rep_clean = tfx.detect_bypass_attempts(clean_bom)
        self.assertFalse(rep_clean["has_bypass_warning"])
        self.assertEqual(rep_clean["zero_width_count"], 0)

        mid_bom = "Đây là văn bản cố tình chèn\ufeff ký tự ẩn ở giữa câu."
        rep_mid = tfx.detect_bypass_attempts(mid_bom)
        self.assertTrue(rep_mid["has_bypass_warning"])
        self.assertEqual(rep_mid["zero_width_count"], 1)

    def test_08_smart_sentence_split_preserves_numbered_headings(self):
        """Bộ tách câu XAI tách chính xác theo xuống dòng mà vẫn giữ nguyên tiền tố đánh số tiêu đề mục."""
        text = "1. Mở đầu\nHôm qua trời nắng nhẹ. Cả nhóm đi bộ dọc công viên.\n2. Kết luận\nBài làm hoàn toàn tự nhiên."
        sents = tfx.split_sentences_smart(text)
        self.assertEqual(sents[0], "1. Mở đầu")
        self.assertEqual(sents[1], "Hôm qua trời nắng nhẹ.")
        self.assertEqual(sents[3], "2. Kết luận")
        self.assertEqual(len(sents), 5)

    def test_09_domain_whitelist_and_student_coach(self):
        """Từ điển thuật ngữ miễn trừ (Domain Whitelist) loại đúng cụm chuyên ngành khỏi AI Clichés & sinh gợi ý Sinh viên."""
        vi_text = (
            "Nghiên cứu tập trung tối ưu hóa hiệu suất của thuật toán lập lịch trong hệ thống phân tán. "
            "Không thể phủ nhận rằng giải pháp này mang lại nhiều lợi ích vượt trội trong thực tế."
        )
        raw_xai = tfx.analyze_linguistic_xai(vi_text, language="vi")
        raw_phrases = {c["phrase"] for c in raw_xai["ai_cliches"]}
        self.assertIn("tối ưu hóa hiệu suất", raw_phrases)
        self.assertIn("không thể phủ nhận", raw_phrases)

        wl_xai = tfx.analyze_linguistic_xai(
            vi_text,
            language="vi",
            domain_whitelist=["tối ưu hóa hiệu suất"],
        )
        wl_phrases = {c["phrase"] for c in wl_xai["ai_cliches"]}
        self.assertNotIn("tối ưu hóa hiệu suất", wl_phrases)
        self.assertIn("không thể phủ nhận", wl_phrases)
        self.assertIn("tối ưu hóa hiệu suất", wl_xai["whitelisted_excluded"])

        tips = tfx.build_student_self_check_tips(
            overall_ai_prob=0.82,
            xai_metrics=wl_xai,
            sentences=[{"sentence_index": 1, "highlight_color": "red", "ai_probability": 0.88}],
            threshold=0.5,
        )
        self.assertGreaterEqual(len(tips), 1)
        self.assertTrue(any("Câu #1" in t["detail"] for t in tips))

    def test_10_section_breakdown_readability_and_version_diff(self):
        """Kiểm tra Đợt 2: Bản đồ AI theo Chương/Mục, Thống kê Đọc hiểu/Trích dẫn & So sánh 2 phiên bản."""
        # 1. Section Breakdown
        sents = [
            {"sentence": "1. Cơ sở lý thuyết", "ai_probability": 0.05, "highlight_color": "green", "word_count": 4},
            {"sentence": "Trí tuệ nhân tạo đóng vai trò then chốt trong bối cảnh chuyển đổi số hiện nay.", "ai_probability": 0.94, "highlight_color": "red", "word_count": 16},
            {"sentence": "2. Thực nghiệm", "ai_probability": 0.05, "highlight_color": "green", "word_count": 3},
            {"sentence": "Nhóm mình chạy thử 30 lần trên RTX 3050 và ghi lại độ trễ từng đợt.", "ai_probability": 0.08, "highlight_color": "green", "word_count": 16},
        ]
        sections = tfx.analyze_section_breakdown(sents, threshold=0.5)
        self.assertEqual(len(sections), 2)
        self.assertEqual(sections[0]["risk_level"], "high")
        self.assertGreater(sections[0]["ai_probability"], 0.9)
        self.assertEqual(sections[1]["risk_level"], "safe")
        self.assertLess(sections[1]["ai_probability"], 0.2)

        # 2. Readability & Citations
        essay = (
            "Mô hình Transformer [1] do Vaswani et al. (2017) đề xuất đã thay đổi hoàn toàn xử lý ngôn ngữ tự nhiên. "
            "Tại Việt Nam, các nghiên cứu gần đây (Nguyễn, 2023) cũng chứng minh hiệu quả vượt trội của PhoBERT [2, 3]."
        )
        read_rep = tfx.analyze_readability_and_citations(essay, sents, threshold=0.5)
        self.assertGreaterEqual(read_rep["citation_count"], 4)
        self.assertIn("[1]", read_rep["citation_samples"])
        self.assertEqual(read_rep["high_risk_sentence_count"], 1)
        self.assertTrue(read_rep["reading_time_label"])

        # 3. Version Diff & AI Reduction Tracker
        old_sents = [
            {"sentence": "Trí tuệ nhân tạo đóng vai trò then chốt.", "ai_probability": 0.92, "highlight_color": "red"},
            {"sentence": "Câu này vẫn giữ nguyên để kiểm tra.", "ai_probability": 0.85, "highlight_color": "red"},
        ]
        new_sents = [
            {"sentence": "Nhóm tự khảo sát 40 bạn sinh viên và thấy kết quả khác rõ.", "ai_probability": 0.12, "highlight_color": "green"},
            {"sentence": "Câu này vẫn giữ nguyên để kiểm tra.", "ai_probability": 0.85, "highlight_color": "red"},
        ]
        diff = tfx.compare_document_versions(
            old_sentences=old_sents,
            new_sentences=new_sents,
            old_ai_prob=0.88,
            new_ai_prob=0.45,
            old_word_count=16,
            new_word_count=22,
            threshold=0.5,
        )
        self.assertLess(diff["delta_ai_pct"], -40.0)
        self.assertEqual(diff["summary_tone"], "improved")
        self.assertEqual(diff["improved_count"], 1)
        self.assertEqual(diff["remaining_risk_count"], 1)
        self.assertEqual(diff["word_delta"], 6)

    def test_11_short_text_and_bilingual_code_switching_context(self):
        """Kiểm tra Hạng mục 2: Cảnh báo văn bản ngắn (< 35 từ) và phát hiện trộn song ngữ Anh - Việt."""
        # 1. Văn bản ngắn 12 từ -> bật short_text_warning
        short_xai = tfx.analyze_linguistic_xai(
            "Hôm nay em nộp bài báo cáo thực tập tốt nghiệp đúng hạn.",
            language="vi",
        )
        self.assertTrue(short_xai["short_text_warning"])
        self.assertIn("35 từ", short_xai["short_text_message"])

        # 2. Văn bản đủ dài (>= 35 từ) và pha trộn rõ thuật ngữ tiếng Anh + mạch câu tiếng Việt -> bật code_switching_note
        mixed_text = (
            "Trong hệ thống này nhóm triển khai architecture hiện đại với transformer models và contextual features "
            "để tối ưu performance cho bài toán language detection trên dữ liệu học thuật của trường đại học. "
            "Kết quả evaluation cho thấy framework hoạt động rất ổn định với training data đa miền."
        )
        mixed_xai = tfx.analyze_linguistic_xai(mixed_text, language="vi")
        self.assertFalse(mixed_xai["short_text_warning"])
        self.assertTrue(mixed_xai["statistical_context"]["is_code_switched"])
        self.assertIn("song ngữ", mixed_xai["code_switching_note"].lower())


if __name__ == "__main__":
    unittest.main()
