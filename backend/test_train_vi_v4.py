"""Kiểm tra vòng huấn luyện VI bằng mô hình CPU nhỏ, không tải hay ghi checkpoint thật."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd
import torch
from torch import nn

import train_vi_v4 as trainer
from train_vi_safety import assert_split_isolation


class TinyClassifier(nn.Module):
    def __init__(self, model_type):
        super().__init__()
        self.kind = model_type
        backbone = nn.Module()
        backbone.embeddings = nn.Module()
        backbone.embeddings.word_embeddings = nn.Embedding(8, 2)
        backbone.encoder = nn.Module()
        backbone.encoder.layer = nn.ModuleList([nn.Linear(2, 2), nn.Linear(2, 2)])
        setattr(self, model_type, backbone)
        self.classifier = nn.Linear(2, 1)

    def forward(self, input_ids, attention_mask):
        backbone = getattr(self, self.kind)
        x = backbone.embeddings.word_embeddings(input_ids).mean(dim=1)
        for layer in backbone.encoder.layer:
            x = layer(x)
        return self.classifier(x).squeeze(-1)


class TinyTokenizer:
    pad_token_id = 0

    def __call__(self, text, **kwargs):
        return {"input_ids": [len(text) % 8], "attention_mask": [1]}

    def save_pretrained(self, folder):
        pass


class VietnameseTrainingTests(unittest.TestCase):
    def test_restrict_layers_preserves_checkpoint_format_and_head(self):
        model = TinyClassifier("xlmr")
        keys = list(model.state_dict())
        trainer.restrict_encoder_training(model.xlmr, 1)
        self.assertEqual(list(model.state_dict()), keys)
        self.assertFalse(model.xlmr.embeddings.word_embeddings.weight.requires_grad)
        self.assertFalse(model.xlmr.encoder.layer[0].weight.requires_grad)
        self.assertTrue(model.xlmr.encoder.layer[1].weight.requires_grad)
        self.assertTrue(model.classifier.weight.requires_grad)
        for count in (0, -1, 3):
            with self.subTest(count=count), self.assertRaises(ValueError):
                trainer.restrict_encoder_training(model.xlmr, count)

    def _run(self, model_type, *, with_cf, skip_test):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        train, val, test = (root / f"{split}.csv" for split in ("train", "val", "test"))
        pd.DataFrame({"text": ["a", "bb", "ccc", "dddd"], "label": [0, 1, 0, 1]}).to_csv(train, index=False)
        frame = pd.DataFrame({"text": ["eee", "ffff"], "label": [0, 1]})
        if with_cf:
            frame["aug_type"] = "original"
            frame.loc[2] = ["ggggg", 1, "paired_human_rewrite"]
        frame.to_csv(val, index=False)
        test_data = pd.DataFrame({"text": ["hh", "iiii"]})
        if not skip_test:
            test_data["label"] = [0, 1]
        test_data.to_csv(test, index=False)

        args = [
            "train_vi_v4.py", "--model_type", model_type, "--tokenizer_name", str(root),
            "--train_file", str(train), "--val_file", str(val), "--test_file", str(test),
            "--output_dir", str(root), "--epochs", "2", "--train_last_layers", "1",
            "--batch_size", "2", "--grad_accum", "2",
        ]
        if skip_test:
            args.append("--skip_test")
        model = TinyClassifier(model_type)
        spec = trainer.MODEL_SPECS[model_type]
        with (
            patch.object(sys, "argv", args),
            patch.object(torch.cuda, "is_available", return_value=False),
            patch.object(trainer, "build_model", return_value=model),
            patch.object(trainer.AutoTokenizer, "from_pretrained", return_value=TinyTokenizer()) as tokenizer,
            patch.object(trainer, "assert_split_isolation", side_effect=lambda *a, **k: assert_split_isolation(
                *a, **k, data_dir=root
            )),
            patch.dict(spec, {"use_pyvi": False}),
            patch.object(torch, "save") as save,
            patch.object(torch, "load", return_value=model.state_dict()) as load,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            trainer.main()
        tokenizer.assert_called_once_with(str(root), local_files_only=True)
        save.assert_called()
        test_path = root / spec["test_result_name"]
        if skip_test:
            load.assert_not_called()
            self.assertFalse(test_path.exists())
        else:
            self.assertEqual(load.call_args.kwargs["map_location"], "cpu")
            self.assertEqual(json.loads(test_path.read_text(encoding="utf-8"))["test_samples"], 2)
        report = json.loads((root / test_path.name.replace("_test_", "_val_")).read_text(encoding="utf-8"))
        self.assertEqual(report["val_sha256"], trainer.sha256_file(val))
        self.assertEqual(report["train_sha256"], trainer.sha256_file(train))
        self.assertNotIn("test_samples", report)
        self.assertTrue((root / spec["temp_name"]).is_file())
        return report

    def test_anchor_uses_seen_auc_without_reading_test_labels(self):
        report = self._run("phobert", with_cf=False, skip_test=True)
        self.assertEqual(report["selection_metric"], "Seen_AUC")
        self.assertIsNone(report["val_cf_metrics"])
        self.assertEqual(report["val_cf_samples"], 0)

    def test_xlmr_uses_both_validation_subsets(self):
        report = self._run("xlmr", with_cf=True, skip_test=True)
        self.assertIn("CF_vs_Human_AUC", report["selection_metric"])
        self.assertEqual(report["val_cf_samples"], 1)

    def test_optional_test_report_is_separate(self):
        self._run("xlmr", with_cf=True, skip_test=False)


if __name__ == "__main__":
    unittest.main()
