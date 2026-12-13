"""Suy luận v4 dùng chung tokenizer, cách gộp đoạn và lớp kết hợp với bộ kiểm định."""
from contextlib import contextmanager
import json
from pathlib import Path
import threading

import numpy as np
import torch
from threadpoolctl import threadpool_limits

import evaluate_full_unseen_gate as gate
from hybrid_meta import remap_prob_to_half
from zero_shot_features import ZeroShotFeatureExtractor


# Giới hạn cả yêu cầu đồng thời và nhiều đối tượng detector trong cùng tiến trình.
_DEVICE_LOCK = threading.RLock()
_SPECS = {
    # kiến trúc, tên tệp, tokenizer, token tối đa, số từ, chồng lấp, số đoạn tối đa
    "bert": ("bert", "bert_best.pt", "bert", 512, 680, 80, 12),
    "roberta": ("roberta", "roberta_best.pt", "roberta", 512, 680, 80, 12),
    "longformer": ("longformer", "longformer_best.pt", "longformer", 1024, 680, 80, 12),
    "phobert": ("phobert", "phobert_best.pt", "phobert", 256, 175, 30, 24),
    "phobert_v3": ("phobert", "phobert_v3_anchor.pt", "phobert", 256, 175, 30, 24),
    "xlmr": ("xlmr", "xlmr_vi_best.pt", "xlmr_vi", 512, 320, 45, 16),
}


class HybridRuntime:
    def __init__(self, folder, device, fp16):
        self.device, self.fp16 = device, fp16
        path = Path(folder)
        self.pipelines = {k: gate._load_pipeline(path, k, "v4_candidate") for k in ("en", "vi")}
        self.models, self.tokenizers, self.extractors = {}, {}, {}
        cpu = torch.device("cpu")
        for lang, (_, meta, temperatures, _) in self.pipelines.items():
            for name in temperatures:
                kind, file, tokenizer, *_ = _SPECS[name]
                if tokenizer not in self.tokenizers:
                    self.tokenizers[tokenizer] = gate._load_tokenizer_safe(
                        path, "tokenizer_" + tokenizer, gate.V4_BACKBONES[tokenizer], "v4_candidate",
                    )
                self.models[name] = gate._load_standard_plm(kind, path / file, cpu, fp16).requires_grad_(False)
            extractor = ZeroShotFeatureExtractor(lang=lang, device=cpu, use_fp16=False)
            extractor.model.requires_grad_(False)
            if fp16:
                extractor.model.half()
            extractor.device = device
            extractor.use_fp16 = fp16
            self.extractors[lang] = extractor
        self.weights = self.pipelines["en"][1].get("plm_only_weights") or json.loads(
            (path / "ensemble_weights.json").read_text(encoding="utf8")
        )["weights"]
        total = sum(self.weights.values())
        self.weights = {k: float(w / total) for k, w in self.weights.items()}

    @contextmanager
    def _resident(self, model):
        if self.device.type == "cpu":
            yield model
            return
        try:
            yield model.to(self.device)
        finally:
            model.to("cpu")
            if self.device.type == "cuda":
                torch.cuda.empty_cache()

    def _zeros(self, lang, texts):
        extractor = self.extractors[lang]
        with self._resident(extractor.model):
            rows = extractor.extract_batch(texts, batch_size=1 if self.device.type == "cuda" else 4)
        return np.asarray(rows, dtype=np.float64), list(extractor.FEATURE_NAMES)

    @torch.inference_mode()
    def score(self, texts, lang):
        pipe, meta, temperatures, _ = self.pipelines[lang]
        outputs, parts, stats = {}, {}, {}
        with _DEVICE_LOCK:
            for name, temp in temperatures.items():
                kind, _, tokenizer, length, words, overlap, limit = _SPECS[name]
                capture = {}
                with self._resident(self.models[name]) as model:
                    outputs[name] = gate.run_single_model_on_texts(
                        model, self.tokenizers[tokenizer], texts, self.device, self.fp16, length,
                        2 if length >= 512 else 4, temp, use_token_type_ids=name == "bert",
                        use_global_attention=name == "longformer", chunk_words=words, overlap_words=overlap,
                        max_chunks=limit, segment_pyvi=kind == "phobert", capture=capture,
                    )
                parts[name] = capture["parts"]
                stats[name] = capture["token_count"]
            features = self._zeros(lang, texts)
            with threadpool_limits(limits=1, user_api="openmp"):
                scores = gate._predict_hybrid(
                    lang, texts, outputs, pipe, meta, self.device, self.fp16, 1,
                    chunks=parts, features=features,
                )
        # Đưa ngưỡng đã kiểm định về mốc mặc định 0.5 của API và giữ nguyên thứ tự điểm.
        scores = remap_prob_to_half(scores, meta["optimal_threshold"])
        return scores, outputs, parts, stats

    def describe(self, text, lang):
        scores, outputs, parts, counts = self.score([text], lang)
        vi = lang == "vi"
        primary = "phobert" if vi else "longformer"
        ref = parts[primary]
        temp = self.pipelines[lang][2][primary]
        q = 1 / (1 + np.exp(-np.clip(ref.logits / temp, -30, 30)))
        mean, peak = float(np.average(q, weights=ref.weights)), float(q.max())
        cnt = len(q)
        words = len(text.split())
        unit = "đoạn" if vi else "chunks"
        coverage = "Full context" if cnt == 1 else f"Sliding-Window ({cnt} {unit})"
        info = dict(word_count=words, char_count=len(text), token_count=counts[primary],
                    chunk_count=cnt, context_coverage=coverage)
        probs = {key: float(value[0][0]) for key, value in outputs.items()}
        weights = self.pipelines["vi"][1]["plm_weights"] if vi else self.weights
        individual = {
            k: dict(probability=round(p, 4), weight=round(weights.get(k, 0.), 4),
                    weight_pct=f"{weights.get(k, 0.) * 100:.1f}%")
            for k, p in probs.items()
        }
        if vi:
            individual["phobert"].update(mean_chunk_probability=round(mean, 4),
                                         peak_chunk_probability=round(peak, 4), chunk_count=cnt,
                                         model_name="PhoBERT v4.4")
            # Các khóa cũ dùng làm tên cột tại giao diện VI.
            for key, source, display in (("bert", mean, "Mean Chunks"), ("roberta", peak, "Peak Hotspot"),
                                         ("longformer", probs["phobert"], "PhoBERT")):
                individual[key] = dict(probability=round(source, 4), weight=0., weight_pct=display)
        weighted = sum(probs[k] * w for k, w in weights.items())
        breakdown = dict(
            ensemble_weighted={"probability": round(weighted, 4), "is_champion": False},
            ensemble_simple={"probability": round(float(np.mean(list(probs.values()))), 4)},
            ensemble_stacking={"probability": round(float(scores[0]), 4), "is_champion": True},
            text_stats=info.copy(), individual_models=individual,
        )
        if vi:
            breakdown["chunk_analysis"] = dict(chunk_count=cnt, mean_probability=round(mean, 4),
                                                peak_probability=round(peak, 4))
        return float(scores[0]), info, breakdown
