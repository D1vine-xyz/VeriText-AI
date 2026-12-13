"""Kiểm thử CPU cho cổng nghiệm thu, không nạp checkpoint hoặc gọi dịch vụ ngoài."""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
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


class PipelineIntegrityTests(unittest.TestCase):
    def test_only_complete_v4_is_eligible(self):
        gates = {key: {"passed": True} for key in ("en_base", "vi_base", "toefl_zero_shot")}
        for lang in ("en", "vi"):
            for fam in ("qwen25", "phi35"):
                for scenario in ("s1_paraphrase", "s2_rewrite"):
                    gates[f"{lang}_{fam}_{scenario}"] = {"passed": True}
        self.assertEqual(len(gates), 11)
        hashes = gate.BENCHMARK_SHA256.copy()
        self.assertTrue(gate._all_gates_passed("v4_candidate", gates, hashes))
        self.assertFalse(gate._all_gates_passed("v3_baseline", gates, hashes))
        self.assertFalse(gate._all_gates_passed("v4_candidate", gates, {}))
        gates["vi_qwen25_s2_rewrite"] = {"passed": False}
        self.assertFalse(gate._all_gates_passed("v4_candidate", gates, hashes))
        del gates["vi_qwen25_s2_rewrite"]
        self.assertFalse(gate._all_gates_passed("v4_candidate", gates, hashes))

    def test_official_cli_rejects_overrides(self):
        for flags in (["--skip_zeroshot"], ["--threshold_en", "0.2"], ["--threshold_vi", "0.3"], ["--batch_size", "-1"]):
            with self.subTest(flags=flags), patch.object(sys, "argv", ["gate", *flags]), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    gate.main()
                self.assertEqual(raised.exception.code, 2)

    def test_v4_does_not_load_legacy_estimator(self):
        with tempfile.TemporaryDirectory() as tmp:
            models = Path(tmp)
            (models / "stacking_meta_learner.joblib").touch()
            with self.assertRaisesRegex(FileNotFoundError, "en_hybrid_stacking_v4"):
                gate._load_pipeline(models, "en", "v4_candidate")
            (models / "en_hybrid_stacking_v4.joblib").touch()
            with patch.object(gate.joblib, "load", return_value=Mock(n_features_in_=3)):
                with self.assertRaisesRegex(ValueError, "Hybrid v4"):
                    gate._load_pipeline(models, "en", "v4_candidate")
            with self.assertRaisesRegex(ValueError, "v3_baseline"):
                gate._load_pipeline(models, "en", "v3_baseline")

    def test_v4_requires_candidate_anchor_and_tokenizers(self):
        meta = {
            "has_phobert_v3_anchor": True,
            "temperatures": {"phobert": 1.0, "xlmr": 1.0, "phobert_v3": 1.0},
        }
        with tempfile.TemporaryDirectory() as tmp, patch.object(gate, "_parse_bundle", return_value=(Mock(), meta)):
            models = Path(tmp)
            for filename in ("phobert_best.pt", "xlmr_vi_best.pt", "phobert_v3_anchor.pt"):
                with self.assertRaisesRegex(FileNotFoundError, filename):
                    gate._load_pipeline(models, "vi", "v4_candidate")
                (models / filename).touch()
                if filename.endswith("_best.pt"):
                    tokenizer = "tokenizer_" + filename.removesuffix("_best.pt")
                    with self.assertRaisesRegex(FileNotFoundError, tokenizer):
                        gate._load_pipeline(models, "vi", "v4_candidate")
                    (models / tokenizer).mkdir()
            meta["temperatures"]["phobert"] = float("nan")
            with self.assertRaisesRegex(ValueError, "temperature"):
                gate._load_pipeline(models, "vi", "v4_candidate")

    def test_v3_vietnamese_ignores_xlmr(self):
        with tempfile.TemporaryDirectory() as tmp:
            models = Path(tmp)
            (models / "phobert_best.pt").touch()
            (models / "xlmr_vi_best.pt").touch()
            (models / "phobert_temperature.json").write_text('{"temperature": 1.0}', encoding="utf-8")
            pipe, _, temps, source = gate._load_pipeline(models, "vi", "v3_baseline")
            self.assertIsNone(pipe)
            self.assertIsNone(source)
            self.assertEqual(temps, {"phobert": 1.0})

    def test_feature_order_cannot_hide_unknown_names(self):
        outputs = {key: (np.array([0.5]), np.array([0.0])) for key in ("bert", "roberta", "longformer")}
        matrix, status = gate.build_hybrid_feature_matrix(
            "en", outputs, np.array([[1.0]]), ["curvature"], ["p_bert", "unknown_name"]
        )
        self.assertIsNone(matrix)
        self.assertIn("missing_features", status)
        with self.assertRaisesRegex(RuntimeError, "missing_module"):
            with patch.object(gate, "extract_zeroshot_features_safe", return_value=(None, None, "missing_module")):
                gate._predict_hybrid(
                    "en", ["fixture"], outputs, Mock(), {"feature_names": ["curvature"]},
                    gate.torch.device("cpu"), False, 1,
                )

    def test_lexical_matrix_requires_matching_vi_text_and_schema(self):
        from vi_lexical import LEXICAL_NAMES
        outputs = {k: (np.array([.6]), np.array([.405])) for k in ("phobert", "xlmr")}
        transformer = Mock()
        transformer.transform.return_value = np.ones((1, len(LEXICAL_NAMES)))
        names = ["p_phobert", "p_xlmr", *LEXICAL_NAMES]
        args = ("vi", outputs, None, None, names)
        matrix, status = gate.build_hybrid_feature_matrix(
            *args, lexical_transformer=transformer, texts=["Một câu."],
        )
        self.assertEqual(status, "matched_feature_names")
        self.assertEqual(matrix.shape, (1, len(names)))
        transformer.transform.assert_called_once_with(["Một câu."])
        self.assertIsNone(gate.build_hybrid_feature_matrix(*args)[0])
        with self.assertRaises(ValueError):
            gate.build_hybrid_feature_matrix(*args, lexical_transformer=transformer)
        names[-1] = "invalid"
        with self.assertRaises(ValueError):
            gate.build_hybrid_feature_matrix(*args, lexical_transformer=transformer, texts=["Một câu."])

    def test_reject_incomplete_and_nonfinite_scores(self):
        for scores in ([0.0], [np.nan, 0.9], [0.1, np.inf], [0.5, 1.5]):
            with self.subTest(scores=scores), self.assertRaises(ValueError):
                gate.compute_binary_metrics(np.array([0, 1]), np.array(scores))
        for probs in ([[0.1, 0.9]], [[0.8, 0.2], [0.4, 0.7]], [[0.1, 0.9], [np.nan, 0.9]]):
            pipe = Mock()
            pipe.predict_proba.return_value = probs
            with self.subTest(probs=probs), self.assertRaises(ValueError):
                gate._predict_binary(pipe, np.zeros((2, 5)))

    def test_failed_full_run_returns_nonzero_and_writes_strict_json(self):
        """Kiểm tra ghép báo cáo bằng xác suất hằng, không suy luận hay chọn cấu hình."""
        if not (gate.DATA_DIR / "unseen_holdout").is_dir():
            self.skipTest("Thiếu các CSV holdout giữ riêng tại máy.")

        def constant_predictions(unique_texts, **kwargs):
            return {
                "final_probs": np.full(len(unique_texts), 0.1), "individual_probs": {},
                "threshold": 0.5, "strategy": "fixture", "loaded_models": [],
                "missing_artifacts": [], "zeroshot_status": "fixture", "bundle_source": None,
                "temperatures": {}, "weights": {}, "has_xlmr": False,
            }

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "fixture.json"
            args = ["gate", "--device", "cpu", "--output_json", str(out), "--error_csv", str(out.with_suffix(".csv"))]
            with (
                patch.object(sys, "argv", args),
                patch.object(gate, "score_english_corpus", side_effect=constant_predictions),
                patch.object(gate, "score_vietnamese_corpus", side_effect=constant_predictions),
                patch.object(gate, "_release_cuda_memory"),
                patch.object(gate, "_v4_hashes", return_value={
                    "artifact_sha256": {"fixture": "a" * 64},
                    "reference_sha256": {"reference": "b" * 64},
                }) as hash_files,
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(gate.main(), 1)
                self.assertEqual(hash_files.call_count, 2)
            report = json.loads(out.read_text(encoding="utf-8"), parse_constant=self.fail)
            self.assertFalse(report["all_gates_passed"])
            self.assertEqual(len(report["gates"]), 11)
            self.assertEqual(report["benchmark_sha256"], gate.BENCHMARK_SHA256)
            self.assertIsNone(report["worst_unseen_domains"][0]["mean_prob_human"])
            vi_phi = report["unseen_holdout"]["phi35"]["vi"]
            self.assertEqual(vi_phi["total_raw_rows"], 2250)
            self.assertEqual(vi_phi["generation_quality"]["gen_failed_count"], 70)
            self.assertEqual(report["artifact_sha256"], {"fixture": "a" * 64})
            self.assertEqual(report["reference_sha256"], {"reference": "b" * 64})


class ArtifactIntegrityTests(unittest.TestCase):
    @staticmethod
    def candidate(folder):
        for name in gate.V4_FILES:
            (folder / name).write_bytes(b"fixture")
        for model in gate.V4_BACKBONES:
            directory = folder / f"tokenizer_{model}"
            directory.mkdir()
            names = ("vocab.txt", "bpe.codes") if model == "phobert" else ("tokenizer.json",)
            for name in ("tokenizer_config.json", *names):
                (directory / name).write_bytes(b"tokens\n")

    def test_model_tokenizer_and_reference_bytes_are_locked(self):
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as relocated:
            original, copy = Path(tmp), Path(relocated)
            self.candidate(original)
            self.candidate(copy)
            ref = original / "reference"
            ref.write_bytes(b"cpu model")
            with patch.object(gate, "_reference_files", return_value={"gpt2/model": ref}):
                report = gate._v4_hashes(original)
                self.assertIn("phobert_v3_anchor_temperature.json", report["artifact_sha256"])
                self.assertNotIn("bert_temperature.json", report["artifact_sha256"])
                (copy / "unrelated.log").write_bytes(b"unscored")
                gate.verify_v4_artifacts(copy, report)
                for name in ("bert_best.pt", "en_temperature.json", "vi_hybrid_stacking_v4.joblib",
                             "tokenizer_phobert/bpe.codes", "tokenizer_xlmr_vi/tokenizer.json"):
                    path = copy / name
                    before = path.read_bytes()
                    path.write_bytes(before + b"\r")
                    with self.subTest(name=name), self.assertRaisesRegex(ValueError, "artifact_sha256"):
                        gate.verify_v4_artifacts(copy, report)
                    path.write_bytes(before)
                ref.write_bytes(b"new model")
                with self.assertRaisesRegex(ValueError, "reference_sha256"):
                    gate.verify_v4_artifacts(copy, report)

    def test_reject_incomplete_manifest_and_new_tokenizer_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.candidate(folder)
            with patch.object(gate, "_reference_files", return_value={"ref": folder / "en_temperature.json"}):
                report = gate._v4_hashes(folder)
                with self.assertRaisesRegex(ValueError, "artifact_sha256"):
                    gate.verify_v4_artifacts(folder, {})
                altered = dict(report, artifact_sha256={**report["artifact_sha256"], "extra": None})
                with self.assertRaisesRegex(ValueError, "extra"):
                    gate.verify_v4_artifacts(folder, altered)
                (folder / "tokenizer_bert" / "added_tokens.json").write_bytes(b"{}")
                with self.assertRaisesRegex(ValueError, "added_tokens"):
                    gate.verify_v4_artifacts(folder, report)
                (folder / "xlmr_vi_best.pt").write_bytes(b"")
                with self.assertRaisesRegex(FileNotFoundError, "xlmr_vi_best"):
                    gate._v4_hashes(folder)

    def test_only_used_reference_files_are_hashed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for filename in ("config.json", "tokenizer.json", "model.safetensors", "pytorch_model.bin", "cache.npz"):
                (root / filename).write_bytes(b"fixture")
            with patch.object(gate, "try_to_load_from_cache", return_value=str(root / "config.json")):
                files = gate._reference_files()
            for model in gate.V4_BACKBONES.values():
                self.assertIn(f"{model}/config.json", files)
                self.assertNotIn(f"{model}/model.safetensors", files)
            for model in gate.ZeroShotFeatureExtractor.DEFAULT_LM_BY_LANG.values():
                self.assertIn(f"{model}/model.safetensors", files)
                self.assertIn(f"{model}/tokenizer.json", files)
                self.assertNotIn(f"{model}/pytorch_model.bin", files)
                self.assertNotIn(f"{model}/cache.npz", files)


if __name__ == "__main__":
    unittest.main()
