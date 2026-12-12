"""Kiểm tra việc tiếp tục sinh dữ liệu mà không cần nạp Gemma hoặc CUDA."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

import gen_local_vi_gemma3_4b as gen


class GemmaResumeTests(unittest.TestCase):
    def test_quota_and_sources(self):
        self.assertEqual(len(gen.TRAIN_QUOTAS), 7)
        self.assertEqual(gen.TRAIN_QUOTAS.keys(), gen.VAL_QUOTAS.keys())
        used = set(pd.read_csv(gen.DATA_DIR / "vietnamese_v3_test.csv").text)
        total = 0
        for split, quotas, seed in (("train", gen.TRAIN_QUOTAS, gen.SEED),
                                    ("val", gen.VAL_QUOTAS, gen.SEED + 500)):
            data = pd.read_csv(gen.DATA_DIR / f"vietnamese_v3_{split}.csv")
            selected = gen.select_by_quotas(data, quotas, seed)
            self.assertEqual(selected.genre.value_counts().to_dict(), quotas)
            self.assertTrue(selected.label.eq(0).all())
            self.assertTrue(selected.text.is_unique)
            self.assertTrue(used.isdisjoint(selected.text))
            used.update(selected.text)
            total += len(selected)
        self.assertEqual(total, 1400)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "ckpt.csv"
        self.task = dict(split="train", genre="Sach_TriThuc", orig_text="Văn bản ban đầu",
                         valid=False, style_idx=1, style_name="formal_knowledge")
        self.text = "Một nhóm sinh viên đã tìm hiểu cách bảo tồn di sản văn hóa trong các thư viện địa phương."
        self.done = dict(self.task, valid=True, gen_text=self.text, style_idx=4,
                         style_name="scholarly_plain")

    def test_restore_preserves_style_and_rejects_wrong_source(self):
        gen.save_progress([self.done], self.path)
        for field in ("split", "orig_text", "genre"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                gen.restore_progress([{**self.task, field: "other"}], self.path, set())
        self.assertEqual(gen.restore_progress([self.task], self.path, set()), 1)
        for field, value in self.done.items():
            self.assertEqual(self.task[field], value)

    def test_reject_invalid_empty_and_test_text(self):
        for row, hashes in [(dict(self.done, valid="False"), set()),
                            (dict(self.done, gen_text=""), set()),
                            (self.done, {gen.sha256_norm(self.text)})]:
            pd.DataFrame([row]).to_csv(self.path, index=False)
            self.assertEqual(gen.restore_progress([self.task], self.path, hashes), 0)
            self.assertFalse(self.task["valid"])

    def test_interrupted_save_preserves_last_checkpoint(self):
        gen.save_progress([self.done], self.path)
        before = self.path.read_bytes()
        with patch.object(gen.os, "replace", side_effect=OSError), self.assertRaises(OSError):
            gen.save_progress([dict(self.done, gen_text="Một kết quả khác")], self.path)
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
