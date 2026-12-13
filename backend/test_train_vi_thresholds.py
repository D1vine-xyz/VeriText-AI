"""Kiểm tra chọn ngưỡng VI bằng điểm validation giả lập."""

import itertools
import json
import unittest
from io import BytesIO

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression

from hybrid_meta import TriBranchConsensusClassifier, TriBranchSpecialistClassifier, remap_prob_to_half
from train_vi_thresholds import oof_rank, optimize_oof_thresholds


class ValidationThresholdTests(unittest.TestCase):
    def test_optional_seen_priority_preserves_failure_status(self):
        y = [0] * 50 + [1] * 51
        cf = [False] * 100 + [True]
        scores = [0.6] * 3 + [0.1] * 47 + [0.9] * 50 + [0.5]
        args = ([scores], y, cf, ["seen"] * 100 + ["cf"], 0.08, 0.98)
        self.assertFalse(optimize_oof_thresholds(*args)["satisfies_seen_acc"])
        stats = optimize_oof_thresholds(*args, prioritize_seen=True)
        self.assertTrue(stats["satisfies_seen_acc"])
        self.assertFalse(stats["satisfies_family_recall"])
        self.assertFalse(stats["all_constraints_passed"])

    def test_each_branch_can_use_zero_fpr_at_arbitrary_threshold(self):
        y = np.array([0, 0, 1, 1, 1])
        cf = np.array([0, 0, 0, 1, 1], dtype=bool)
        tags = ["human", "human", "seen", "x", "y"]
        branches = [
            [0.995, 0.991, 0.996, 0.01, 0.01],
            [0.23, 0.22, 0.01, 0.240, 0.01],
            [0.005, 0.004, 0.001, 0.001, 0.006],
        ]
        stats = optimize_oof_thresholds(branches, y, cf, tags, 0.0, 0.98)
        self.assertTrue(stats["all_constraints_passed"])
        self.assertEqual(stats["branch_fpr"], [0.0] * 3)
        self.assertEqual(stats["per_family_cf_recall"], {"x": 1.0, "y": 1.0})
        scores = np.maximum.reduce([remap_prob_to_half(p, t) for p, t in zip(branches, stats["branch_thresholds"])])
        np.testing.assert_array_equal(scores >= stats["threshold"], y)
        json.dumps(stats, allow_nan=False)

    def test_ties_and_union_agree_with_brute_force(self):
        rng = np.random.default_rng(42)
        y = np.repeat([0, 1], [8, 15])
        cf = np.arange(len(y)) >= 13
        tags = np.repeat(["seen", "a", "b"], [13, 5, 5])
        for count in [1, 2, 3]:
            branches = rng.integers(1, 10, (count, len(y))) / 10.0
            stats = optimize_oof_thresholds(branches, y, cf, tags, 0.25, 0.8)
            best = None
            for cuts in itertools.product(np.arange(1, 11) / 10.0, repeat=count):
                pred = (branches >= np.array(cuts)[:, None]).any(axis=0)
                fp = int(pred[:8].sum())
                if fp > 2:
                    continue
                tp = int(pred[8:13].sum())
                acc = (8 - fp + tp) / 13
                recalls = [pred[tags == tag].mean() for tag in ("a", "b")]
                minimum = min(recalls)
                score = 0.45 * minimum + 0.30 * np.mean(recalls) + 0.25 * 2 * tp / (5 + tp + fp)
                gap = max(0, 0.8 - acc) / 0.2 + max(0, 0.84 - minimum) / 0.16
                key = (acc >= 0.8 and minimum >= 0.84, -gap, score, minimum, acc, -fp / 8)
                best = key if best is None else max(best, key)
            with self.subTest(branches=count):
                np.testing.assert_allclose(
                    [stats["all_constraints_passed"], -stats["constraint_shortfall"], stats["composite_score"],
                     stats["min_family_cf_recall"], stats["seen_accuracy"], -stats["seen_fpr"]], best,
                )

    def test_low_fpr_does_not_excuse_seen_or_family_failure(self):
        y = [0, 0, 1, 1, 1, 1]
        cf = [0, 0, 0, 0, 1, 1]
        tags = ["human", "human", "seen", "seen", "a", "b"]
        passed, seen_miss, family_miss = [
            optimize_oof_thresholds([p], y, cf, tags, 0.032, 0.98)
            for p in ([0.1, 0.2, 0.9, 0.8, 0.7, 0.5],
                      [0.1, 0.2, 0.2, 0.8, 0.7, 0.5],
                      [0.1, 0.2, 0.9, 0.8, 0.7, 0.2])
        ]
        self.assertFalse(seen_miss["satisfies_seen_acc"])
        self.assertFalse(family_miss["satisfies_family_recall"])
        for stats in [seen_miss, family_miss]:
            self.assertTrue(stats["satisfies_fpr"])
            self.assertFalse(stats["all_constraints_passed"])
            self.assertEqual(stats["feasible_combinations"], 0)
            self.assertGreater(oof_rank(passed, 0.5), oof_rank(stats, 1.0))

    def test_boundary_and_missing_family_information(self):
        y = [0, 1] + [1] * 25
        cf = [0, 0] + [1] * 25
        tags = ["human", "seen"] + ["cf_a"] * 25
        p = [0.2, 0.9] + [0.8] * 21 + [0.2] * 4
        self.assertTrue(optimize_oof_thresholds([p], y, cf, tags, 0, 1)["all_constraints_passed"])
        for mask, families in [(cf, None), ([0] * len(y), tags)]:
            self.assertFalse(optimize_oof_thresholds([p], y, mask, families, 0, 0.5)["all_constraints_passed"])

    def test_unavoidable_false_positive_is_reported_as_failure(self):
        p = [1.0, 0.4, 1.0, 1.0]
        stats = optimize_oof_thresholds([p, p], [0, 0, 1, 1], [0, 0, 0, 1], ["h", "h", "s", "c"], 0.1, 0.5)
        self.assertFalse(stats["satisfies_fpr"])
        self.assertFalse(stats["all_constraints_passed"])
        self.assertEqual(stats["seen_fpr"], 0.5)

    def test_malformed_scores_rejected(self):
        for p in [[0.1], [np.nan, 0.3], [np.inf, 0.8], [-0.1, 0.9], [0.1, 1.1]]:
            with self.subTest(scores=p), self.assertRaises(ValueError):
                optimize_oof_thresholds([p], [0, 1], [0, 0], None, 0.032, 0.98)


class TriBranchConsensusTests(unittest.TestCase):
    weights = {"anchor_global_weight": 0.10, "fluent_global_weight": 0.50}

    def test_extreme_logits_and_independent_accented_branch(self):
        anchor = np.array([0.0, 0.5, 1.0])
        fluent = np.array([0.5, 0.4, 0.3])
        accented = np.array([0.7, 0.2, 0.6])
        combined = TriBranchConsensusClassifier.combine(
            anchor, fluent, accented, np.array([1.0, 0.5, 0.0]), **self.weights
        )
        self.assertTrue(np.isfinite(combined).all())
        self.assertTrue(0 < combined[0][0] < 0.5 < combined[0][2] < 1)
        self.assertEqual(combined[0][1], 0.5)
        np.testing.assert_allclose(combined[1], [0.75, 0.45, 0.15])
        np.testing.assert_array_equal(combined[2], accented)

    def test_serialized_pipeline_reproduces_oof_rule(self):
        rng = np.random.default_rng(42)
        X = rng.random((64, 5))
        y = np.arange(len(X)) % 2
        model = TriBranchConsensusClassifier(
            anchor_index=0, branch_b1_indices=[1, 2], branch_b2_indices=[3, 4],
            th_a=0.81, th_b1=0.48, th_b2=0.62,
        )
        model.branch_b1_ = LogisticRegression().fit(X[:, 1:3], y)
        model.branch_b2_ = LogisticRegression().fit(X[:, 3:5], y)
        global_model = LogisticRegression().fit(X, y)
        raw = TriBranchSpecialistClassifier.predict_branch_probs(model, X)
        combined = model.combine(*raw, global_model.predict_proba(X)[:, 1], **self.weights)
        thresholds = [model.th_a, model.th_b1, model.th_b2]
        expected = np.maximum.reduce([remap_prob_to_half(p, t) for p, t in zip(combined, thresholds)])

        model.attach_global(global_model, self.weights)
        buf = BytesIO()
        joblib.dump(model, buf)
        buf.seek(0)
        restored = joblib.load(buf)
        np.testing.assert_allclose(restored.predict_proba(X)[:, 1], expected)
        np.testing.assert_array_equal(restored.predict(X), expected >= 0.5)


if __name__ == "__main__":
    unittest.main()
