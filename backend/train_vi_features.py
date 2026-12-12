"""Cache đặc trưng VI có kiểm tra nguồn, lưu logits thô để hiệu chuẩn lại theo fold."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from zipfile import BadZipFile

import numpy as np


def file_sha256(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def feature_manifest(files, tokenizers, split_sizes, model_names, zs_names, cross_lm, fp16):
    """Ràng buộc cache với đúng CSV theo thứ tự, trọng số, tokenizer và schema trích xuất."""
    hashes = {key: file_sha256(path) for key, path in files.items()}
    for name, folder in tokenizers.items():
        root = Path(folder)
        for path in root.rglob("*"):
            if path.is_file():
                hashes[f"{name}/{path.relative_to(root).as_posix()}"] = file_sha256(path)
    return {
        "schema": 2,
        "sha256": hashes,
        "split_sizes": split_sizes,
        "models": list(model_names),
        "zs_names": list(zs_names),
        "cross_lm": bool(cross_lm),
        "fp16": bool(fp16),
    }


@dataclass
class ChunkLogits:
    logits: np.ndarray
    offsets: np.ndarray
    weights: np.ndarray

    def validate(self, n_docs):
        if (self.logits.ndim != 1 or self.logits.dtype.kind != "f"
                or self.weights.shape != self.logits.shape or self.weights.dtype.kind not in "iu"
                or self.offsets.shape != (n_docs + 1,) or self.offsets.dtype.kind != "i"
                or self.offsets[0] != 0 or self.offsets[-1] != len(self.logits)
                or np.any(np.diff(self.offsets) <= 0) or np.any(self.weights <= 0)
                or not np.isfinite(self.logits).all()):
            raise ValueError("Logits, độ dài hoặc trọng số đoạn không hợp lệ.")

    def predictions(self, temperature):
        """Áp dụng nhiệt độ trước khi gộp đoạn như run_single_model_on_texts."""
        if not np.isfinite(temperature) or temperature < 0.2:
            raise ValueError("Nhiệt độ không hợp lệ.")
        scaled = self.logits.astype(np.float32, copy=False) / float(temperature)
        probs = (1.0 / (1.0 + np.exp(-np.clip(scaled, -30.0, 30.0)))).astype(np.float64)
        starts = self.offsets[:-1]
        sizes = np.diff(self.offsets)
        totals = np.add.reduceat(self.weights, starts)
        mean = np.add.reduceat(probs * (self.weights / np.repeat(totals, sizes)), starts)
        peak = np.maximum.reduceat(probs, starts)
        combine = (sizes > 1) & (peak >= 0.80) & (mean >= 0.22)
        mean[combine] = 0.65 * mean[combine] + 0.35 * peak[combine]
        p = np.clip(mean, 1e-6, 1.0 - 1e-6)
        logits = np.log(p / (1.0 - p))
        single = sizes == 1
        logits[single] = np.clip(scaled[starts[single]].astype(np.float64), -13.8155, 13.8155)
        return mean, logits


def validate_features(manifest, plm, zero_shot):
    for split, count in manifest["split_sizes"].items():
        for model in manifest["models"]:
            plm[split][model].validate(count)
        for lang in (("vi", "en") if manifest["cross_lm"] else ("vi",)):
            values = zero_shot[split][lang]
            if (values.shape != (count, len(manifest["zs_names"])) or values.dtype.kind != "f"
                    or not np.isfinite(values).all()):
                raise ValueError(f"Đặc trưng Zero-Shot {split}/{lang} không hợp lệ.")


def save_features(path, manifest, plm, zero_shot):
    validate_features(manifest, plm, zero_shot)
    path = Path(path)
    if path.suffix.lower() != ".npz":
        raise ValueError("--feature_cache phải là tệp .npz")
    arrays = {"manifest": np.asarray(json.dumps(manifest, sort_keys=True))}
    for split in manifest["split_sizes"]:
        for model in manifest["models"]:
            for key, value in vars(plm[split][model]).items():
                arrays[f"{split}_{model}_{key}"] = value
        for lang, values in zero_shot[split].items():
            arrays[f"{split}_{lang}_zs"] = values
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **arrays)


def load_features(path, manifest):
    """Cache cũ, sai nguồn hoặc hỏng phải trích xuất lại. Không đọc pickle từ NPZ."""
    try:
        with np.load(path, allow_pickle=False) as arrays:
            if json.loads(arrays["manifest"].item()) != manifest:
                return None
            plm, zero_shot = {}, {}
            for split in manifest["split_sizes"]:
                plm[split] = {
                    model: ChunkLogits(*(arrays[f"{split}_{model}_{key}"] for key in ("logits", "offsets", "weights")))
                    for model in manifest["models"]
                }
                zero_shot[split] = {
                    lang: arrays[f"{split}_{lang}_zs"]
                    for lang in (("vi", "en") if manifest["cross_lm"] else ("vi",))
                }
            validate_features(manifest, plm, zero_shot)
            return plm, zero_shot
    except (BadZipFile, OSError, ValueError, TypeError, KeyError, EOFError):
        return None
