"""Nhánh bổ sung dựa trên PhoBERT và các thống kê GPT-2 tiếng Việt."""
import numpy as np
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier

from hybrid_meta import remap_prob_to_half
from zero_shot_features import (
    ZeroShotFeatureExtractor, compute_human_normality_features, fit_human_normality_stats,
)


class DistributionBranch:
    """Không dùng điểm anchor hoặc điểm SVM trong nhánh dị thường."""

    def __init__(self, names, seeds):
        self.seeds = seeds
        self.zs_names = list(ZeroShotFeatureExtractor.FEATURE_NAMES)
        self.zs = [names.index(k) for k in self.zs_names]
        self.pho = [names.index(k) for k in ("logit_phobert", "p_phobert")]

    def features(self, X):
        z = X[:, self.zs]
        norm = compute_human_normality_features(z, self.zs_names, self.stats)
        return np.column_stack([z, norm, X[:, self.pho]])

    def fit(self, X, y, weights):
        if len(np.unique(y)) < 2:
            raise ValueError("Nhánh dị thường cần đủ hai nhãn.")
        self.stats = fit_human_normality_stats(X[y == 0][:, self.zs], self.zs_names)
        data = self.features(X)
        self.trees, self.boosted = [], []
        for seed in self.seeds:
            et = ExtraTreesClassifier(n_estimators=240, max_depth=14, min_samples_leaf=3,
                                      random_state=seed, n_jobs=2)
            hgb = HistGradientBoostingClassifier(max_iter=160, max_depth=3, l2_regularization=1.5,
                                                 min_samples_leaf=15, learning_rate=.05, random_state=seed)
            self.trees.append(et.fit(data, y, sample_weight=weights))
            et.n_jobs = 1
            self.boosted.append(hgb.fit(data, y, sample_weight=weights))
        return self

    def scores(self, X):
        data = self.features(X)
        return np.column_stack([
            np.mean([m.predict_proba(data)[:, 1] for m in models], axis=0)
            for models in (self.trees, self.boosted)
        ])


class DistributionUnion:
    def __init__(self, base, branch, weights, threshold):
        self.base = base
        self.branch = branch
        self.weights = weights
        self.threshold = threshold
        self.classes_ = base.classes_
        self.n_features_in_ = base.n_features_in_

    def predict_proba(self, X):
        core = self.base.predict_proba(X)[:, 1]
        extra = self.branch.scores(X) @ self.weights
        score = np.maximum(core, remap_prob_to_half(extra, self.threshold))
        return np.column_stack([1 - score, score])

    def predict(self, X):
        return (self.predict_proba(X)[:, 1] >= .5).astype(int)
