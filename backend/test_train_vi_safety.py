"""Kiểm tra tách tập VI độc lập với CUDA và checkpoint."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from train_vi_safety import (
    assert_no_holdout_leakage,
    assert_split_isolation,
    forbidden_holdout_mask,
    get_counterfactual_mask,
)


class VietnameseSplitTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.val = pd.DataFrame({"text": ["Café  Hà Nội", "Bài viết khác"], "label": [0, 1]})

    def test_all_metadata_including_source_ancestry(self):
        sources = [
            "cf_Qwen3_8b", "microsoft/Phi-mini", "cf_phi35", "Phi_4",
            "cf_gemma3|Lit-AI (Sailor2-8B)", "Ｓａｉｌｏｒ２", "cf_llama32",
        ]
        for column in ("source", "llm_model", "generator_id", "orig_source"):
            with self.subTest(column=column):
                df = pd.DataFrame({column: sources}, index=range(10, 17))
                df["text"] = "Nội dung thảo luận Qwen và Phi-3"
                self.assertEqual(forbidden_holdout_mask(df).tolist(), [True] * 6 + [False])
                with self.assertRaisesRegex(ValueError, "Qwen/Sailor2/Phi"):
                    assert_no_holdout_leakage(df, "VAL")

    def test_empty_or_duplicate_text(self):
        for invalid in ["", None, "   \n", "CAFE\u0301 hà\tNội"]:
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "rỗng hoặc trùng"):
                frame = self.val.copy()
                frame.loc[1, "text"] = invalid
                assert_split_isolation(frame, None, data_dir=self.data)

    def test_train_and_validation_must_be_disjoint(self):
        train = pd.DataFrame({"text": ["café Hà Nội"]})
        with self.assertRaisesRegex(ValueError, "TRAIN và VAL"):
            assert_split_isolation(self.val, None, train=train, data_dir=self.data)

    def test_original_test_remains_protected_when_overriding_test_path(self):
        pd.DataFrame({"text": ["Bài VIẾT khác"]}).to_csv(self.data / "vietnamese_v3_test.csv", index=False)
        with self.assertRaisesRegex(ValueError, "vietnamese_v3_test"):
            assert_split_isolation(self.val, str(self.data / "other.csv"), data_dir=self.data)

    def test_holdout_rewrites_protected_even_if_source_was_stripped(self):
        root = self.data / "unseen_holdout"
        root.mkdir()
        path = root / "vi_test_holdout_phi35.csv"
        pd.DataFrame({"orig_text": ["Gốc"], "rewritten_text": ["Bài viết khác"]}).to_csv(path, index=False)
        with self.assertRaisesRegex(ValueError, "rewritten_text"):
            assert_split_isolation(self.val, None, data_dir=self.data)

    def test_original_paired_human_stays_seen(self):
        frame = pd.DataFrame({"aug_type": ["original", "original_paired_human", "paired_human_rewrite"]})
        self.assertEqual(get_counterfactual_mask(frame).tolist(), [False, False, True])
        assert_split_isolation(self.val, None, data_dir=self.data)

    def test_family_tags_follow_generator_only(self):
        from train_vi_hybrid_stacking import extract_family_tags

        df = pd.DataFrame({
            "source": ["cf_llama32_paraphrase|Lit-AI (Gemma-3-12B)"],
            "label": [1], "aug_type": ["ai_paraphrase"],
        })
        tags = extract_family_tags(df, df["label"].to_numpy(), get_counterfactual_mask(df))
        self.assertEqual(tags.tolist(), ["llama32"])


if __name__ == "__main__":
    unittest.main()
