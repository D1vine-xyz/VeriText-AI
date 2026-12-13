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
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


def group_calibration_folds(pipeline, y, groups, seed, mask=None):
    """Chia nhóm theo nguồn trong phạm vi từng nhánh, dùng chỉ số cục bộ sau khi lọc."""
    clf = pipeline.named_steps["clf"]
    if groups is None or not isinstance(clf, CalibratedClassifierCV):
        return
    labels, keys = np.asarray(y), np.asarray(groups)
    if mask is not None:
        labels, keys = labels[mask], keys[mask]
    cv = StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=seed)
    folds = list(cv.split(labels, labels, keys))
    for train, calibration in folds:
        if set(keys[train]) & set(keys[calibration]):
            raise ValueError("Một nguồn xuất hiện ở cả phần học và hiệu chuẩn nội bộ.")
        if len(np.unique(labels[train])) < 2 or len(np.unique(labels[calibration])) < 2:
            raise ValueError("Hiệu chuẩn nội bộ cần đủ nhóm của cả hai nhãn trong từng fold.")
    clf.cv = folds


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
        groups: Optional[np.ndarray] = None,
    ) -> "DualBranchUnionClassifier":
        X_arr = np.asarray(X, dtype=np.float64)
        y_arr = np.asarray(y, dtype=np.int64)
        self.n_features_in_ = int(X_arr.shape[1])
        self.classes_ = np.array([0, 1], dtype=np.int64)
        self._build_estimators()

        # Nhánh A: chỉ học trên Seen (Human gốc + AI gốc)
        m_a = np.asarray(seen_mask, dtype=bool)
        assert self.branch_a_ is not None
        group_calibration_folds(self.branch_a_, y_arr, groups, self.seed, m_a)
        self.branch_a_.fit(X_arr[m_a], y_arr[m_a])

        # Nhánh B: học trên Human gốc + toàn bộ Counterfactual AI (không chứa cột phobert_v3)
        m_b = (y_arr == 0) | np.asarray(cf_mask, dtype=bool)
        X_b = X_arr[m_b][:, self.branch_b_indices]
        y_b = y_arr[m_b]
        assert self.branch_b_hgb_ is not None and self.branch_b_et_ is not None
        for branch in (self.branch_b_hgb_, self.branch_b_et_):
            group_calibration_folds(branch, y_arr, groups, self.seed, m_b)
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


class CleanDualBranchHybridClassifier(BaseEstimator, ClassifierMixin):
    """
    Meta-Learner 2 nhánh tối giản chống overfitting cho tuyến Tiếng Việt (VeriText AI v4.2+):
      - Nhánh A (Seen Anchor): dùng trực tiếp xác suất `PhoBERT v3 Anchor` (1 chiều, 0 tham số dư,
        bảo vệ VI Base AUC=99.87% và FPR cực thấp ~0.8%-1.2%).
      - Nhánh B (Unseen Specialist, KHÔNG dùng `PhoBERT v3`):
        + Đầu chính Dual-PLM (`LogisticRegression` L2 trên `[p_phobert, p_xlmr, logit_phobert, logit_xlmr]`).
        + Đầu phụ Zero-Shot + XAI tùy chọn (`zs_weight` nhỏ, L2 mạnh `C=0.02`, tránh lấn át tín hiệu PLM).
      - Hợp nhất Union: ánh xạ đơn điệu `(th_a -> 0.50, th_b -> 0.50)` rồi lấy `max(s_a, s_b)`
        để điểm vận hành chuẩn luôn nằm đúng `threshold = 0.50`.
    """

    def __init__(
        self,
        anchor_index: int,
        branch_b_plm_indices: Sequence[int],
        branch_b_zs_indices: Optional[Sequence[int]] = None,
        th_a: float = 0.90,
        th_b: float = 0.65,
        zs_weight: float = 0.0,
        c_plm: float = 0.5,
        c_zs: float = 0.02,
        seed: int = 42,
    ):
        self.anchor_index = int(anchor_index)
        self.branch_b_plm_indices = list(branch_b_plm_indices)
        self.branch_b_zs_indices = list(branch_b_zs_indices) if branch_b_zs_indices is not None else []
        self.th_a = float(th_a)
        self.th_b = float(th_b)
        self.zs_weight = float(zs_weight)
        self.c_plm = float(c_plm)
        self.c_zs = float(c_zs)
        self.seed = int(seed)
        self.classes_ = np.array([0, 1], dtype=np.int64)
        self.n_features_in_: Optional[int] = None
        self.plm_head_: Optional[Pipeline] = None
        self.zs_head_: Optional[Pipeline] = None

    def fit_branches(
        self,
        X: np.ndarray,
        y: np.ndarray,
        cf_mask: np.ndarray,
        cf_sample_weight: Optional[np.ndarray] = None,
    ) -> "CleanDualBranchHybridClassifier":
        X_arr = np.asarray(X, dtype=np.float64)
        y_arr = np.asarray(y, dtype=np.int64)
        self.n_features_in_ = int(X_arr.shape[1])
        self.classes_ = np.array([0, 1], dtype=np.int64)

        m_b = (y_arr == 0) | np.asarray(cf_mask, dtype=bool)
        y_b = y_arr[m_b]
        sw_b = np.asarray(cf_sample_weight, dtype=np.float64)[m_b] if cf_sample_weight is not None else None

        self.plm_head_ = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(C=self.c_plm, max_iter=2000, random_state=self.seed)),
        ])
        X_plm = X_arr[m_b][:, self.branch_b_plm_indices]
        if sw_b is not None:
            self.plm_head_.fit(X_plm, y_b, clf__sample_weight=sw_b)
        else:
            self.plm_head_.fit(X_plm, y_b)

        if self.zs_weight > 0.0 and len(self.branch_b_zs_indices) > 0:
            self.zs_head_ = Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=self.c_zs, max_iter=2000, random_state=self.seed)),
            ])
            X_zs = X_arr[m_b][:, self.branch_b_zs_indices]
            if sw_b is not None:
                self.zs_head_.fit(X_zs, y_b, clf__sample_weight=sw_b)
            else:
                self.zs_head_.fit(X_zs, y_b)
        else:
            self.zs_head_ = None
        return self

    def predict_branch_probs(self, X: np.ndarray):
        X_arr = np.asarray(X, dtype=np.float64)
        assert self.plm_head_ is not None
        p_a = np.clip(X_arr[:, self.anchor_index], 0.0, 1.0)
        p_plm = self.plm_head_.predict_proba(X_arr[:, self.branch_b_plm_indices])[:, 1]
        if self.zs_head_ is not None and self.zs_weight > 0.0:
            p_zs = self.zs_head_.predict_proba(X_arr[:, self.branch_b_zs_indices])[:, 1]
            p_b = (1.0 - self.zs_weight) * p_plm + self.zs_weight * p_zs
        else:
            p_b = p_plm
        return p_a, p_b

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        p_a, p_b = self.predict_branch_probs(X)
        s_a = remap_prob_to_half(p_a, self.th_a)
        s_b = remap_prob_to_half(p_b, self.th_b)
        p_pos = np.maximum(s_a, s_b)
        return np.column_stack([1.0 - p_pos, p_pos])

    def predict(self, X: np.ndarray) -> np.ndarray:
        return (self.predict_proba(X)[:, 1] >= 0.5).astype(np.int64)


class TriBranchSpecialistClassifier(BaseEstimator, ClassifierMixin):
    """
    Meta-Learner 3 nhánh chuyên biệt (Tri-Branch Specialist Union) cho tuyến Tiếng Việt (VeriText AI v4.2+):
      - Nhánh A (`Seen Anchor`): xác suất trực tiếp từ `PhoBERT v3 Anchor` -> bảo vệ VI Base >= 98.0% & FPR thấp.
      - Nhánh B1 (`Fluent Cross-Arch Specialist`): `LogisticRegression` L2 kết hợp `PhoBERT v4.2` (256 PyVi)
        và `XLM-RoBERTa-base` (512 SentencePiece), huấn luyện tập trung trên các họ LLM tiếng Việt mượt
        (KHÔNG dùng `PhoBERT v3`).
      - Nhánh B2 (`Zero-Shot + Anomaly Specialist`): `Calibrated HistGradientBoosting` kết hợp `PhoBERT v4.2`
        với 21 đặc trưng Zero-Shot (`NlpHUST/gpt2-vietnamese`) + XAI + 6 đặc trưng dị thường Human-Only
        (KHÔNG dùng `PhoBERT v3` và KHÔNG dùng `XLM-RoBERTa` để không bị veto trên văn bản ngoại lai).
      - Hợp nhất Union: ánh xạ đơn điệu `(th_a, th_b1, th_b2) -> 0.50` rồi lấy `max(s_a, s_b1, s_b2)`.
    """

    def __init__(
        self,
        anchor_index: int,
        branch_b1_indices: Sequence[int],
        branch_b2_indices: Sequence[int],
        branch_b1_full_indices: Optional[Sequence[int]] = None,
        th_a: float = 0.94,
        th_b1: float = 0.72,
        th_b2: float = 0.70,
        c_b1: float = 0.5,
        b1_hgb_weight: float = 0.55,
        seed: int = 42,
    ):
        self.anchor_index = int(anchor_index)
        self.branch_b1_indices = list(branch_b1_indices)
        self.branch_b2_indices = list(branch_b2_indices)
        self.branch_b1_full_indices = (
            list(branch_b1_full_indices) if branch_b1_full_indices is not None else list(branch_b1_indices)
        )
        self.th_a = float(th_a)
        self.th_b1 = float(th_b1)
        self.th_b2 = float(th_b2)
        self.c_b1 = float(c_b1)
        self.b1_hgb_weight = float(b1_hgb_weight)
        self.seed = int(seed)
        self.classes_ = np.array([0, 1], dtype=np.int64)
        self.n_features_in_: Optional[int] = None
        self.branch_b1_: Optional[Pipeline] = None
        self.branch_b1_hgb_: Optional[Pipeline] = None
        self.branch_b2_: Optional[Pipeline] = None

    def fit_branches(
        self,
        X: np.ndarray,
        y: np.ndarray,
        b1_mask: np.ndarray,
        b2_mask: np.ndarray,
        b1_sample_weight: Optional[np.ndarray] = None,
        b2_sample_weight: Optional[np.ndarray] = None,
        groups: Optional[np.ndarray] = None,
    ) -> "TriBranchSpecialistClassifier":
        X_arr = np.asarray(X, dtype=np.float64)
        y_arr = np.asarray(y, dtype=np.int64)
        self.n_features_in_ = int(X_arr.shape[1])
        self.classes_ = np.array([0, 1], dtype=np.int64)

        m1 = np.asarray(b1_mask, dtype=bool)
        sw1 = np.asarray(b1_sample_weight, dtype=np.float64)[m1] if b1_sample_weight is not None else None
        self.branch_b1_ = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(C=self.c_b1, max_iter=2000, random_state=self.seed)),
        ])
        if sw1 is not None:
            self.branch_b1_.fit(X_arr[m1][:, self.branch_b1_indices], y_arr[m1], clf__sample_weight=sw1)
        else:
            self.branch_b1_.fit(X_arr[m1][:, self.branch_b1_indices], y_arr[m1])

        if self.b1_hgb_weight > 0.0 and len(self.branch_b1_full_indices) > len(self.branch_b1_indices):
            self.branch_b1_hgb_ = Pipeline([
                ("imputer", SimpleImputer(strategy="median")),
                (
                    "clf",
                    CalibratedClassifierCV(
                        estimator=HistGradientBoostingClassifier(
                            max_iter=160,
                            max_depth=3,
                            learning_rate=0.04,
                            l2_regularization=2.0,
                            min_samples_leaf=20,
                            random_state=self.seed,
                        ),
                        method="sigmoid",
                        cv=3,
                    ),
                ),
            ])
            group_calibration_folds(self.branch_b1_hgb_, y_arr, groups, self.seed, m1)
            if sw1 is not None:
                self.branch_b1_hgb_.fit(X_arr[m1][:, self.branch_b1_full_indices], y_arr[m1], clf__sample_weight=sw1)
            else:
                self.branch_b1_hgb_.fit(X_arr[m1][:, self.branch_b1_full_indices], y_arr[m1])
        else:
            self.branch_b1_hgb_ = None

        m2 = np.asarray(b2_mask, dtype=bool)
        self.branch_b2_ = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            (
                "clf",
                CalibratedClassifierCV(
                    estimator=HistGradientBoostingClassifier(
                        max_iter=160,
                        max_depth=3,
                        learning_rate=0.04,
                        l2_regularization=2.0,
                        min_samples_leaf=20,
                        random_state=self.seed,
                    ),
                    method="sigmoid",
                    cv=3,
                ),
            ),
        ])
        group_calibration_folds(self.branch_b2_, y_arr, groups, self.seed, m2)
        if b2_sample_weight is not None:
            self.branch_b2_.fit(
                X_arr[m2][:, self.branch_b2_indices],
                y_arr[m2],
                clf__sample_weight=np.asarray(b2_sample_weight, dtype=np.float64)[m2],
            )
        else:
            self.branch_b2_.fit(X_arr[m2][:, self.branch_b2_indices], y_arr[m2])
        return self

    def predict_branch_probs(self, X: np.ndarray):
        X_arr = np.asarray(X, dtype=np.float64)
        assert self.branch_b1_ is not None and self.branch_b2_ is not None
        p_a = np.clip(X_arr[:, self.anchor_index], 0.0, 1.0)
        p_b1_lr = self.branch_b1_.predict_proba(X_arr[:, self.branch_b1_indices])[:, 1]
        if self.branch_b1_hgb_ is not None and self.b1_hgb_weight > 0.0:
            p_b1_hgb = self.branch_b1_hgb_.predict_proba(X_arr[:, self.branch_b1_full_indices])[:, 1]
            p_b1 = self.b1_hgb_weight * p_b1_hgb + (1.0 - self.b1_hgb_weight) * p_b1_lr
        else:
            p_b1 = p_b1_lr
        p_b2 = self.branch_b2_.predict_proba(X_arr[:, self.branch_b2_indices])[:, 1]
        return p_a, p_b1, p_b2

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        p_a, p_b1, p_b2 = self.predict_branch_probs(X)
        s_a = remap_prob_to_half(p_a, self.th_a)
        s_b1 = remap_prob_to_half(p_b1, self.th_b1)
        s_b2 = remap_prob_to_half(p_b2, self.th_b2)
        p_pos = np.maximum(np.maximum(s_a, s_b1), s_b2)
        return np.column_stack([1.0 - p_pos, p_pos])

    def predict(self, X: np.ndarray) -> np.ndarray:
        return (self.predict_proba(X)[:, 1] >= 0.5).astype(np.int64)


class TriBranchConsensusClassifier(TriBranchSpecialistClassifier):
    """Kết hợp điểm toàn cục với anchor và nhánh Fluent, giữ riêng nhánh B2."""

    @staticmethod
    def combine(p_a, p_b1, p_b2, p_global, *, anchor_global_weight, fluent_global_weight):
        def logit(p):
            p = np.clip(np.asarray(p, dtype=np.float64), 1e-8, 1.0 - 1e-8)
            return np.log(p / (1.0 - p))

        # Giảm các cực trị của anchor khi hai mô hình không đồng thuận.
        z = (1 - anchor_global_weight) * logit(p_a) + anchor_global_weight * logit(p_global)
        fluent = (1 - fluent_global_weight) * p_b1 + fluent_global_weight * p_global
        return 1.0 / (1.0 + np.exp(-z)), fluent, p_b2

    def attach_global(self, model, weights):
        self.global_model_ = model
        self.global_weights_ = dict(weights)

    def predict_branch_probs(self, X):
        branches = super().predict_branch_probs(X)
        p_global = self.global_model_.predict_proba(X)[:, 1]
        return self.combine(*branches, p_global, **self.global_weights_)
