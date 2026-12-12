"""
Bộ phân loại Meta-Learner 2 nhánh tương thích hoàn toàn chuẩn scikit-learn (`DualBranchUnionClassifier`)
cho tuyến Tiếng Việt VeriText AI v4.2:
  - Nhánh A (Seen Anchor Branch): Chuyên bảo vệ độ chính xác tập gốc (`>= 98.00%`) và `FPR` cực thấp (~1.0%)
    sử dụng đầy đủ đặc trưng bao gồm `PhoBERT v3 Anchor`.
  - Nhánh B (Unseen/Counterfactual Specialist Branch): LOẠI BỎ hoàn toàn các cột `PhoBERT v3 Anchor` để
    không bị shortcut bởi dữ liệu Seen; huấn luyện cân bằng theo từng họ LLM (`Family-Balanced`) bằng
    tổ hợp phi tuyến `Calibrated HGB + Calibrated ExtraTrees` nhằm tối đa hóa độ phủ Unseen LLM (cả mượt lẫn ngoại lai).
  - Hợp nhất Union: ánh xạ tuyến tính đơn điệu từng nhánh về tâm `0.50` (`th_a -> 0.50`, `th_b -> 0.50`)
    và lấy `P_final = max(s_a, s_b)`.
"""

from typing import List, Optional, Sequence
import numpy as np
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline


def remap_prob_to_half(probs: np.ndarray, threshold: float) -> np.ndarray:
    """Ánh xạ đơn điệu bảo toàn thứ tự: 0 -> 0, threshold -> 0.50, 1 -> 1."""
    p = np.clip(np.asarray(probs, dtype=np.float64), 0.0, 1.0)
    th = float(np.clip(threshold, 1e-4, 1.0 - 1e-4))
    out = np.where(
        p <= th,
        0.5 * (p / th),
        0.5 + 0.5 * ((p - th) / (1.0 - th)),
    )
    return np.clip(out, 0.0, 1.0)


class DualBranchUnionClassifier(BaseEstimator, ClassifierMixin):
    """
    Meta-Learner 2 nhánh độc lập tương thích `.predict_proba(X)` và `joblib.dump/load`.
    """

    def __init__(
        self,
        branch_b_indices: Sequence[int],
        th_a: float = 0.75,
        th_b: float = 0.65,
        b_hgb_weight: float = 0.65,
        seed: int = 42,
    ):
        self.branch_b_indices = list(branch_b_indices)
        self.th_a = float(th_a)
        self.th_b = float(th_b)
        self.b_hgb_weight = float(b_hgb_weight)
        self.seed = int(seed)
        self.classes_ = np.array([0, 1], dtype=np.int64)
        self.n_features_in_: Optional[int] = None
        self.branch_a_: Optional[Pipeline] = None
        self.branch_b_hgb_: Optional[Pipeline] = None
        self.branch_b_et_: Optional[Pipeline] = None

    def _build_estimators(self) -> None:
        self.branch_a_ = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            (
                "clf",
                CalibratedClassifierCV(
                    estimator=HistGradientBoostingClassifier(
                        max_iter=160,
                        max_depth=3,
                        learning_rate=0.05,
                        l2_regularization=1.5,
                        min_samples_leaf=20,
                        random_state=self.seed,
                    ),
                    method="sigmoid",
                    cv=3,
                ),
            ),
        ])
        self.branch_b_hgb_ = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            (
                "clf",
                CalibratedClassifierCV(
                    estimator=HistGradientBoostingClassifier(
                        max_iter=220,
                        max_depth=4,
                        learning_rate=0.04,
                        l2_regularization=1.5,
                        min_samples_leaf=16,
                        random_state=self.seed,
                    ),
                    method="sigmoid",
                    cv=3,
                ),
            ),
        ])
        self.branch_b_et_ = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            (
                "clf",
                CalibratedClassifierCV(
                    estimator=ExtraTreesClassifier(
                        n_estimators=320,
                        max_depth=14,
                        min_samples_leaf=4,
                        max_features="sqrt",
                        random_state=self.seed,
                        n_jobs=-1,
                    ),
                    method="sigmoid",
                    cv=3,
                ),
            ),
        ])

    def fit_branches(
        self,
        X: np.ndarray,
        y: np.ndarray,
        seen_mask: np.ndarray,
        cf_mask: np.ndarray,
        cf_sample_weight: Optional[np.ndarray] = None,
    ) -> "DualBranchUnionClassifier":
        X_arr = np.asarray(X, dtype=np.float64)
        y_arr = np.asarray(y, dtype=np.int64)
        self.n_features_in_ = int(X_arr.shape[1])
        self.classes_ = np.array([0, 1], dtype=np.int64)
        self._build_estimators()

        # Nhánh A: chỉ học trên Seen (Human gốc + AI gốc)
        m_a = np.asarray(seen_mask, dtype=bool)
        assert self.branch_a_ is not None
        self.branch_a_.fit(X_arr[m_a], y_arr[m_a])

        # Nhánh B: học trên Human gốc + toàn bộ Counterfactual AI (không chứa cột phobert_v3)
        m_b = (y_arr == 0) | np.asarray(cf_mask, dtype=bool)
        X_b = X_arr[m_b][:, self.branch_b_indices]
        y_b = y_arr[m_b]
        assert self.branch_b_hgb_ is not None and self.branch_b_et_ is not None
        if cf_sample_weight is not None:
            sw_b = np.asarray(cf_sample_weight, dtype=np.float64)[m_b]
            self.branch_b_hgb_.fit(X_b, y_b, clf__sample_weight=sw_b)
            self.branch_b_et_.fit(X_b, y_b, clf__sample_weight=sw_b)
        else:
            self.branch_b_hgb_.fit(X_b, y_b)
            self.branch_b_et_.fit(X_b, y_b)
        return self

    def predict_branch_probs(self, X: np.ndarray):
        X_arr = np.asarray(X, dtype=np.float64)
        assert self.branch_a_ is not None and self.branch_b_hgb_ is not None and self.branch_b_et_ is not None
        p_a = self.branch_a_.predict_proba(X_arr)[:, 1]
        X_b = X_arr[:, self.branch_b_indices]
        p_b = (
            self.b_hgb_weight * self.branch_b_hgb_.predict_proba(X_b)[:, 1]
            + (1.0 - self.b_hgb_weight) * self.branch_b_et_.predict_proba(X_b)[:, 1]
        )
        return p_a, p_b

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        p_a, p_b = self.predict_branch_probs(X)
        s_a = remap_prob_to_half(p_a, self.th_a)
        s_b = remap_prob_to_half(p_b, self.th_b)
        p_pos = np.maximum(s_a, s_b)
        return np.column_stack([1.0 - p_pos, p_pos])

    def predict(self, X: np.ndarray) -> np.ndarray:
        return (self.predict_proba(X)[:, 1] >= 0.5).astype(np.int64)
