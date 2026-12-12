"""Ràng buộc nhóm nguồn cho stacking tiếng Việt."""

import hashlib
import unittest

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

from hybrid_meta import group_calibration_folds
from train_vi_hybrid_stacking import extract_family_tags, grouped_validation_splits
from train_vi_safety import assert_split_isolation, get_counterfactual_mask, source_groups


def digest(text):
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


class SourceGroupTests(unittest.TestCase):
    def test_resolve_original_before_or_after_rewrite(self):
        raw = "Bài  Tiếng Việt"
        rows = pd.DataFrame({
            "text": ["bản viết lại", raw, "nguồn khác"],
            "aug_type": ["paired_human_rewrite", "original", "original"],
            "orig_sha256": [digest(raw), digest(raw), ""],
        })
        groups = source_groups(rows)
        self.assertEqual(groups[0], groups[1])
        self.assertNotEqual(groups[0], groups[2])
        rows.loc[1, "orig_sha256"] = digest("khác")
        with self.assertRaisesRegex(ValueError, "không khớp"):
            source_groups(rows)

    def test_rewrite_requires_source_identity(self):
        row = pd.DataFrame({"text": ["bản viết lại"], "aug_type": ["paired_human_rewrite"]})
        with self.assertRaisesRegex(ValueError, "orig_sha256"):
            source_groups(row)
        row["orig_text"] = "gốc"
        self.assertEqual(source_groups(row)[0], digest("gốc"))

    def test_detect_split_overlap_by_origin(self):
        val = pd.DataFrame({
            "text": ["văn bản mới"], "aug_type": ["paired_human_rewrite"],
            "orig_sha256": [digest("chung")],
        })
        train = val.copy()
        train["text"] = "văn bản khác"
        with self.assertRaisesRegex(ValueError, "nguồn gốc"):
            assert_split_isolation(val, None, train)

    def test_original_and_rewrites_always_share_one_fold(self):
        rows = []
        for i in range(60):
            raw = f"nguồn {i}"
            rows.append((raw, i % 2, "original", digest(raw), "seen"))
            for family in ("llama32", "gemma3_4b"):
                rows.append((f"{family} {i}", 1, "paired_human_rewrite", digest(raw), family))
        df = pd.DataFrame(rows, columns=["text", "label", "aug_type", "orig_sha256", "source"])
        y = df.label.to_numpy()
        cf = get_counterfactual_mask(df)
        tags = extract_family_tags(df, y, cf)
        groups = source_groups(df)
        splits, audit = grouped_validation_splits(y, cf, tags, groups, 5, 42)
        self.assertEqual(audit["source_groups"], 60)
        self.assertEqual(audit["stratification"], "family")
        self.assertEqual(grouped_validation_splits(y, cf, tags, groups, 5, 42)[1], audit)
        seen = []
        for (train, val), stats in zip(splits, audit["folds"]):
            self.assertEqual(stats["group_overlap"], 0)
            self.assertFalse(set(groups[train]) & set(groups[val]))
            self.assertEqual(3 * len(set(groups[val])), len(val))
            seen.extend(val)
        np.testing.assert_array_equal(sorted(seen), np.arange(len(df)))

    def test_inner_calibration_keeps_groups_with_branch_local_indices(self):
        direct = Pipeline([("clf", CalibratedClassifierCV(LogisticRegression(), cv=3))])
        groups = np.repeat(np.arange(30), 3)
        labels = np.tile([0, 1, 1], 30)
        mask = np.tile([True, False, True], 30)
        group_calibration_folds(direct, labels, groups, 42, mask)
        for train, cal in direct.named_steps["clf"].cv:
            self.assertFalse(set(groups[mask][train]) & set(groups[mask][cal]))
            self.assertEqual(len(train) + len(cal), int(mask.sum()))
        X = np.random.default_rng(42).normal(size=(len(labels), 4))
        direct.fit(X[mask], labels[mask])
        self.assertTrue(np.isfinite(direct.predict_proba(X)).all())


if __name__ == "__main__":
    unittest.main()
