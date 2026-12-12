"""Kiểm thử CPU cho cổng nghiệm thu, không nạp checkpoint hoặc gọi dịch vụ ngoài."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import evaluate_full_unseen_gate as gate


class BenchmarkIntegrityTests(unittest.TestCase):
    def test_locked_base_counts_and_relocated_csv(self):
        for key, (lang, human, ai) in gate.BASE_COUNTS.items():
            with self.subTest(key=key):
                frame = gate.load_base_dataset(gate.DATA_DIR / f"{key}.csv", lang, key)
                self.assertEqual(frame["label"].value_counts().to_dict(), {0: human, 1: ai})

        key = "toefl_dataset"
        raw = (gate.DATA_DIR / f"{key}.csv").read_text(encoding="utf-8-sig")
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "relocated.csv"
            copy.write_text(raw, encoding="utf-8-sig", newline="\r\n")
            self.assertEqual(len(gate.load_base_dataset(copy, "en", key)), 252)
            copy.write_text(raw.replace("essay_id", "other_id", 1), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                gate.load_base_dataset(copy, "en", key)

    def test_reject_partial_or_nonbinary_base(self):
        for labels in (["0", "1"], ["0"] * 126 + ["1"] * 125 + ["1.5"]):
            with patch.object(gate, "_read_benchmark_csv", return_value=pd.DataFrame({"label": labels})):
                with self.assertRaisesRegex(ValueError, "126 Human"):
                    gate.load_base_dataset(Path("fixture"), "en", "toefl_dataset")

    def test_locked_holdout_preserves_all_real_outputs(self):
        expected_flags = {
            ("en", "qwen25"): (0, 0, 0), ("en", "phi35"): (0, 0, 0),
            ("vi", "qwen25"): (1, 2, 2), ("vi", "phi35"): (45, 25, 0),
        }
        for (lang, family), (s1_flagged, s2_flagged, unchanged) in expected_flags.items():
            key = "english_v2_test" if lang == "en" else "vietnamese_v3_test"
            path = gate.DATA_DIR / "unseen_holdout" / f"{lang}_test_holdout_{family}.csv"
            with self.subTest(key=key, family=family):
                if not path.is_file():
                    self.skipTest(f"Thiếu CSV giữ riêng tại máy: {path.name}")
                base = gate.load_base_dataset(gate.DATA_DIR / f"{key}.csv", lang, key)
                parsed = gate.parse_holdout_csv(path, base, lang, family)
                self.assertEqual(len(parsed["s1_df"]), gate.BASE_COUNTS[key][2])
                self.assertEqual(len(parsed["s2_df"]), gate.BASE_COUNTS[key][1])
                quality = parsed["generation_quality"]
                self.assertEqual(quality["s1_gen_failed_count"], s1_flagged)
                self.assertEqual(quality["s2_gen_failed_count"], s2_flagged)
                self.assertEqual(quality["gen_ok_count"] + quality["gen_failed_count"], len(base))
                self.assertEqual(quality["whitespace_only_changes"], unchanged)
                self.assertTrue(quality["all_rows_included"])

    def test_reject_missing_duplicate_or_misaligned_rewrites(self):
        base = pd.DataFrame({
            "text": ["a human wrote this text", "some text from an LLM"],
            "label": [0, 1], "group": ["A", "B"], "source": ["X", "Y"],
        })
        rows = pd.DataFrame({
            "row_idx": ["0", "1"], "orig_text": base["text"], "orig_label": ["0", "1"],
            "mode": ["rewrite_human", "paraphrase_ai"], "domain": base["group"],
            "source": base["source"], "llm_model": gate.UNSEEN_MODELS["qwen25"],
            "rewritten_text": ["the human text was rewritten", "an AI text was paraphrased"],
            "gen_ok": ["True", "False"],
        })
        invalid = {
            "missing_row": rows.iloc[:1], "missing_column": rows.drop(columns="rewritten_text"),
            "duplicate_id": rows.assign(row_idx="0"), "invalid_index": rows.assign(row_idx=["-1", "1"]),
            "empty": rows.assign(rewritten_text=" "), "copy": rows.assign(rewritten_text=base["text"]),
            "duplicate_text": rows.assign(rewritten_text="the same unauthorized replacement everywhere"),
            "wrong_label": rows.assign(orig_label="0"), "wrong_source": rows.assign(source="X"),
            "wrong_scenario": rows.assign(mode="rewrite_human"), "wrong_group": rows.assign(domain="B"),
            "wrong_orig": rows.assign(orig_text="other"), "unknown_flag": rows.assign(gen_ok="maybe"),
            "wrong_model": rows.assign(llm_model=gate.UNSEEN_MODELS["phi35"]),
        }
        for case, frame in invalid.items():
            with self.subTest(case=case), patch.object(gate, "_read_benchmark_csv", return_value=frame):
                with self.assertRaises(ValueError):
                    gate.parse_holdout_csv(Path("fixture"), base, "en", "qwen25")


if __name__ == "__main__":
    unittest.main()
