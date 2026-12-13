import unittest
from unittest.mock import Mock

import numpy as np

from train_vi_distribution import choose_branch
from vi_distribution import DistributionUnion


class DistributionTests(unittest.TestCase):
    def test_boundaries_and_no_change_to_old_positive(self):
        m = Mock(classes_=np.array([0, 1]), n_features_in_=1)
        m.predict_proba.return_value = np.array([[.1, .9], [.95, .05], [.8, .2]])
        branch = Mock()
        branch.scores.return_value = np.array([[.1, .3], [.7, .7], [.5, .7]])
        union = DistributionUnion(m, branch, [.5, .5], .7)
        p = union.predict_proba(np.zeros((3, 1)))
        np.testing.assert_allclose(p.sum(axis=1), 1)
        np.testing.assert_allclose(p[:2, 1], [.9, .5])
        np.testing.assert_array_equal(union.predict(np.zeros((3, 1))), [1, 1, 0])

    def test_refuse_confounded_rewrite(self):
        y = np.array([0, 0, 1, 1, 1])
        cf = np.array([0, 0, 0, 1, 1], bool)
        tags = np.array(["h", "h", "s", "x", "x"])
        base = np.array([0, 0, 1, 1, 0], bool)
        extra = np.array([[.3, .2], [.5, .6], [.9, .4], [.8, .6], [.8, .9]])
        chosen = choose_branch(base, extra, y, cf, tags)
        self.assertEqual(chosen["extra_tp_cf"], 1)
        self.assertEqual(chosen["extra_fp"], 0)
        self.assertEqual(chosen["seen_accuracy"], 1)
        extra[4] = extra[1]
        with self.assertRaises(ValueError):
            choose_branch(base, extra, y, cf, tags)
        extra[0] = np.nan
        with self.assertRaises(ValueError):
            choose_branch(base, extra, y, cf, tags)


if __name__ == "__main__":
    unittest.main()
