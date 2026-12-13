"""Phối hợp hai bộ phân loại VI trên cùng logits thô và đặc trưng GPT-2."""
import json
from pathlib import Path

import joblib
import numpy as np

from hybrid_meta import remap_prob_to_half


class VietnameseBlend:
    """Hai bộ có nhiệt độ riêng. Hiệu chuẩn từng đoạn trước khi gộp văn bản."""

    def __init__(self, specialists, v46, plan):
        self.specialists = specialists
        self.v46 = v46
        self.plan = plan
        self.classes_ = np.array([0, 1])
        self.feature_names = v46["feature_names"] + ["specialist_" + k for k in specialists["feature_names"]]
        self.n_features_in_ = len(self.feature_names)
        self.ll_index = v46["feature_names"].index("ll_mean")

    def matrix(self, texts, chunks, zs, zs_names):
        from evaluate_full_unseen_gate import build_hybrid_feature_matrix
        matrices = []
        for meta in (self.v46, self.specialists):
            temps = meta["temperatures"]
            plm = {name: chunks[name].predictions(temp) for name, temp in temps.items()}
            X, status = build_hybrid_feature_matrix(
                lang="vi", plm_outputs=plm, zs_matrix=zs, zs_names=zs_names,
                bundle_feature_names=meta["feature_names"], human_norm_stats=meta.get("human_norm_stats"),
                lexical_transformer=meta.get("lexical_transformer"), texts=texts,
            )
            if status != "matched_feature_names" or X.shape != (len(texts), meta["pipeline"].n_features_in_):
                raise ValueError(f"Đặc trưng VI không khớp: {status}")
            matrices.append(X)
        return np.column_stack(matrices)

    def predict_proba(self, X):
        if X.ndim != 2 or X.shape[1] != self.n_features_in_ or not np.isfinite(X).all():
            raise ValueError("Sai ma trận đầu vào cho hai bộ kết hợp VI.")
        model = self.v46["pipeline"]
        special = self.specialists["pipeline"]
        n = model.n_features_in_
        base = model.base
        a, b = base.branches(base.components(X[:, :n]), base.weights)
        seen = remap_prob_to_half(a, base.thresholds[0])
        rewrite = remap_prob_to_half(b, base.thresholds[1])
        anomaly = remap_prob_to_half(model.branch.scores(X[:, :n]) @ model.weights, model.threshold)
        nested = special.branch_a_
        sa = nested.branch_a_.predict_proba(X[:, n:])[:, 1]
        sb = special.branch_b_hgb_.predict_proba(X[:, n:][:, special.branch_b_indices])[:, 1]
        other_seen = remap_prob_to_half(sa, nested.th_a)
        other_anomaly = remap_prob_to_half(sb, special.th_b)
        score = combine(self.plan, -X[:, self.ll_index], seen, rewrite, anomaly, other_seen, other_anomaly)
        return np.column_stack([1 - score, score])

    def predict(self, X):
        return (self.predict_proba(X)[:, 1] >= .5).astype(int)


def combine(plan, surprisal, seen, rewrite, anomaly, other_seen, other_anomaly):
    w = plan["seen_weight"]
    original = w * other_seen + (1 - w) * seen
    side = np.where(surprisal >= plan["median_neg_ll"], other_anomaly, anomaly)
    core = np.maximum.reduce([original, rewrite, side])
    confidence = remap_prob_to_half(np.maximum(anomaly, other_anomaly), plan["anomaly_threshold"])
    return np.where(surprisal >= plan["upper_neg_ll"], np.maximum(core, confidence), core)


def package_vi(specialists, v46, report, output):
    """Đóng gói kèm định danh hai nguồn và quy tắc quyết định đã vượt cổng."""
    from train_vi_features import file_sha256
    result = json.loads(Path(report).read_text(encoding="utf8"))
    if (not result["results"]["final_attempt"]["all_gates_passed"]
            or result["vi_model_sha256"] != [file_sha256(specialists), file_sha256(v46)]):
        raise ValueError("Chưa vượt cổng hoặc sai nguồn mô hình VI.")
    s, v = joblib.load(specialists), joblib.load(v46)
    if s["pipeline"].b_hgb_weight != 1 or s["pipeline"].th_a != .5:
        raise ValueError("Không khớp cấu trúc Specialists.")
    model = VietnameseBlend(s, v, result["selection"])
    bundle = dict(v, version="v4_vi_blend", model_name="specialists_v46", pipeline=model,
                  feature_names=model.feature_names, num_features=model.n_features_in_,
                  source_sha256=result["vi_model_sha256"])
    # Các bộ biến đổi đã nằm trong model và được gọi theo schema của từng nhánh.
    bundle.pop("lexical_transformer")
    with Path(output).open("xb") as stream:
        joblib.dump(bundle, stream, compress=3)
