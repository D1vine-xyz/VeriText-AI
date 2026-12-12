"""Kiểm tra cache, hiệu chuẩn theo fold và đặc trưng VI trên CPU."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
import torch
from transformers import BatchEncoding

import evaluate_full_unseen_gate as gate
import train_vi_hybrid_stacking as stacking
from train_vi_features import ChunkLogits, feature_manifest, load_features, save_features
from zero_shot_features import ZeroShotFeatureExtractor


class FeatureCacheTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = self.root / "features.npz"
        self.inputs = {"val_csv": self.root / "val.csv", "phobert": self.root / "model.bin"}
        self.tokenizer = self.root / "tokenizer"
        self.tokenizer.mkdir()
        for path in (*self.inputs.values(), self.tokenizer / "vocab.txt"):
            path.write_bytes(b"AB")
        self.manifest = self.make_manifest()
        self.plm = {"val": {"phobert": ChunkLogits(
            np.array([1.0, 2.0, 3.0]), np.array([0, 1, 3]), np.array([1, 3, 2]),
        )}}
        self.zs = {"val": {"vi": np.array([[1.0], [2.0]])}}
        save_features(self.cache, self.manifest, self.plm, self.zs)

    def make_manifest(self):
        return feature_manifest(self.inputs, {"phobert": self.tokenizer}, {"val": 2}, ["phobert"], ["x"], False, True)

    def test_round_trip_and_reject_same_size_changes(self):
        plm, zs = load_features(self.cache, self.manifest)
        np.testing.assert_array_equal(plm["val"]["phobert"].logits, [1.0, 2.0, 3.0])
        np.testing.assert_array_equal(zs["val"]["vi"], self.zs["val"]["vi"])
        for path in (*self.inputs.values(), self.tokenizer / "vocab.txt"):
            with self.subTest(path=path):
                path.write_bytes(b"BA")
                self.assertIsNone(load_features(self.cache, self.make_manifest()))
                path.write_bytes(b"AB")
        for update in ({"zs_names": ["y"]}, {"fp16": False}, {"split_sizes": {"val": 2, "test": 2}}):
            self.assertIsNone(load_features(self.cache, {**self.manifest, **update}))

    def test_bad_shape_nan_and_legacy_cache_are_rejected(self):
        with np.load(self.cache, allow_pickle=False) as archive:
            valid = dict(archive)
        for fields in ({"val_phobert_offsets": np.array([0, 1, 1])}, {"val_vi_zs": [[1.0], [np.nan]]},
                       {"val_phobert_logits": [1.0, np.inf, 2.0]}, {"val_vi_zs": np.zeros((3, 1))}):
            np.savez(self.cache, **{**valid, **fields})
            self.assertIsNone(load_features(self.cache, self.manifest))
        np.savez(self.cache, val_logit_phobert=np.array([0.2, 0.3]), zs_feature_names=np.array(["x"], dtype=object))
        self.assertIsNone(load_features(self.cache, self.manifest))

    def test_temperature_ignores_labels_outside_fold(self):
        chunks = ChunkLogits(np.array([-3.0, 3.0, 1.0, -1.0]), np.arange(5), np.ones(4, dtype=int))
        indices = np.array([0, 1])
        fit = stacking.fit_temperature_from_logits
        self.assertEqual(fit(chunks, [0, 1, 0, 1], indices), fit(chunks, [0, 1, 1, 0], indices))

    def test_cached_stacking_cli_uses_validation_only(self):
        val = self.inputs["val_csv"]
        labels = np.arange(48) % 2
        pd.DataFrame({"text": [f"bài {i}" for i in range(len(labels))], "label": labels}).to_csv(val, index=False)
        args = [
            "train_vi_hybrid_stacking.py", "--val_file", str(val), "--models_dir", str(self.root),
            "--output_dir", str(self.root), "--feature_cache", str(self.cache),
            "--phobert_ckpt", str(self.inputs["phobert"]), "--xlmr_ckpt", str(self.inputs["phobert"]),
            "--skip_test", "--no_fp16", "--refit_temperature", "--n_splits", "3",
        ]
        names = ZeroShotFeatureExtractor.FEATURE_NAMES
        logits = ChunkLogits(2.0 * labels - 1, np.arange(49), np.ones(48, dtype=int))
        features = np.random.default_rng(42).normal(size=(len(labels), len(names)))

        def candidates(**kwargs):
            return {"lr": (Pipeline([("clf", LogisticRegression())]), True)}

        with (
            patch.object(sys, "argv", args),
            patch.object(torch.cuda, "is_available", return_value=False) as cuda,
            patch.object(stacking, "extract_plm_logits_sequential", return_value={"val": logits}) as plm,
            patch.object(stacking, "extract_zero_shot_sequential", return_value=({"val": features}, names)) as zs,
            patch.object(stacking, "build_candidate_pipelines", side_effect=candidates),
            patch.object(stacking, "assert_split_isolation"),
            patch.object(stacking.joblib, "dump"),
            redirect_stdout(StringIO()),
        ):
            stacking.main()
            args.append("--cache_only")
            cuda.side_effect = AssertionError("Không được khởi tạo CUDA khi chỉ đọc cache.")
            stacking.main()
            self.assertEqual(plm.call_count, 2)
            self.assertEqual(zs.call_count, 1)
            report = json.loads((self.root / "vi_hybrid_stacking_report.json").read_text(encoding="utf-8"))
            self.assertIsNone(report["test_comparison"])
            self.assertEqual(report["feature_manifest"]["split_sizes"], {"val": len(labels)})
            self.assertEqual(len(report["grouped_cv"]["folds"]), 3)
            for fold in report["grouped_cv"]["folds"]:
                self.assertEqual(set(fold["temperatures"]), {"phobert", "xlmr"})
            self.inputs["phobert"].write_bytes(b"BA")
            with self.assertRaisesRegex(ValueError, "Cache"):
                stacking.main()


class FakeTokenizer:
    def encode(self, text, **kwargs):
        return list(range(len(text.split()) * 2))

    def __call__(self, texts, **kwargs):
        ids = torch.tensor([[int(t.split()[0]), len(t.split())] for t in texts])
        return BatchEncoding({"input_ids": ids, "attention_mask": torch.ones_like(ids)})


class FakeClassifier(torch.nn.Module):
    def forward(self, input_ids, attention_mask):
        return input_ids[:, 0].float() / 30 - 2.0


class ChunkAgreementTests(unittest.TestCase):
    def test_multichunk_and_extremes_match_gate_after_temperature_refit(self):
        texts = ["900", "-900", " ".join(map(str, range(220))), " ".join(map(str, range(75, 310)))]
        model, tokenizer = FakeClassifier(), FakeTokenizer()
        common = dict(device=torch.device("cpu"), use_fp16=False, max_length=64, batch_size=2,
                      chunk_words=46, overlap_words=6, max_chunks=12)
        with (
            patch.object(stacking, "_load_tokenizer_safe", return_value=tokenizer),
            patch.object(stacking, "build_model", return_value=model),
            patch.object(stacking, "release_gpu_memory"),
            patch.object(torch, "load", return_value={}),
            redirect_stdout(StringIO()),
        ):
            chunks = stacking.extract_plm_logits_sequential(
                "xlmr", __file__, "mock", "mock", {"val": texts}, use_pyvi=False, **common,
            )["val"]
            self.assertGreater(len(chunks.logits), len(texts))
            for temp in (0.5, 1.0, 1.73, 4.0):
                expected = gate.run_single_model_on_texts(model, tokenizer, texts, temperature=temp, **common)
                np.testing.assert_allclose(chunks.predictions(temp), expected, rtol=1e-7, atol=1e-7)


if __name__ == "__main__":
    unittest.main()
