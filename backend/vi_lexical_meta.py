"""Bộ kết hợp VI có thêm điểm SVM và nhịp câu. Không cần thông tin nguồn khi dự đoán."""
import numpy as np
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier

from hybrid_meta import remap_prob_to_half
from vi_lexical import LEXICAL_NAMES


def append_lexical_features(matrix, names, texts, transformer):
    if names[-len(LEXICAL_NAMES):] != LEXICAL_NAMES:
        raise ValueError("Sai thứ tự đặc trưng từ vựng VI.")
    lexical = transformer.transform(texts)
    if (lexical.shape != (len(matrix), len(LEXICAL_NAMES))
            or matrix.shape[1] + lexical.shape[1] != len(names)
            or not np.isfinite(lexical).all()):
        raise ValueError("Số dòng, cột hoặc giá trị đặc trưng từ vựng không hợp lệ.")
    return np.column_stack([matrix, lexical])


class LexicalUnion:
    """Nhánh gốc có anchor, các nhánh viết lại dùng PhoBERT v4 và XLM-R."""

    def __init__(self, feature_names, seeds):
        self.n_features_in_ = len(feature_names)
        self.classes_ = np.array([0, 1])
        self.seeds = tuple(seeds)
        # Đặt đúng thứ tự logits như khi thử nghiệm. Xác suất PLM cùng thông tin
        # với logit nên không đưa cả hai bản vào cây quyết định.
        exclude = {"p_phobert", "p_xlmr", "logit_phobert_v3"}
        shared = [i for i, name in enumerate(feature_names) if name not in exclude]
        self.indices = {
            "seen": [feature_names.index("logit_phobert_v3"), *shared],
            "all_rewrites": shared, "fluent": shared, "diverse": shared,
        }

    def fit(self, X, y, masks):
        self.models = {}
        for name, cols in self.indices.items():
            rows = masks[name]
            if len(np.unique(y[rows])) != 2:
                raise ValueError(f"Thiếu nhãn trong nhánh {name}.")
            features, labels = X[rows][:, cols], y[rows]
            self.models[name] = []
            for seed in self.seeds:
                hgb = HistGradientBoostingClassifier(
                    max_iter=125, learning_rate=0.06, max_depth=3,
                    min_samples_leaf=18, l2_regularization=1.5, random_state=seed,
                )
                et = ExtraTreesClassifier(
                    n_estimators=200, max_depth=12, min_samples_leaf=3, n_jobs=2,
                    random_state=seed,
                )
                for model in (hgb, et):
                    model.fit(features, labels)
                    if isinstance(model, ExtraTreesClassifier):
                        model.n_jobs = 1
                    self.models[name].append(model)
        return self

    def components(self, X):
        if X.ndim != 2 or X.shape[1] != self.n_features_in_ or not np.isfinite(X).all():
            raise ValueError("Sai ma trận dự đoán VI.")
        out = {}
        for name, cols in self.indices.items():
            values = X[:, cols]
            out[name] = np.mean([m.predict_proba(values)[:, 1] for m in self.models[name]], axis=0)
        return out

    @staticmethod
    def branches(outputs, weights):
        mix = sum(w * outputs[k] for w, k in zip(weights, ("all_rewrites", "fluent", "diverse")))
        return outputs["seen"], mix

    def predict_proba(self, X):
        a, b = self.branches(self.components(X), self.weights)
        ta, tb = self.thresholds
        pos = np.maximum(remap_prob_to_half(a, ta), remap_prob_to_half(b, tb))
        return np.column_stack([1 - pos, pos])

    def predict(self, X):
        return (self.predict_proba(X)[:, 1] >= 0.5).astype(int)
