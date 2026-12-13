"""Kiểm tra ghép đặc trưng và mô hình VI chỉ nhận văn bản ở bước dự đoán."""
import unittest
import numpy as np

from vi_lexical import LEXICAL_NAMES
from vi_lexical_meta import append_lexical_features, LexicalUnion


class FakeLexical:
    def transform(self, texts):
        return np.ones((len(texts), len(LEXICAL_NAMES)))


class LexicalUnionTests(unittest.TestCase):
    def test_features_order_length_and_values(self):
        X = np.ones((3, 2))
        names = ["a", "b", *LEXICAL_NAMES]
        out = append_lexical_features(X, names, ["x"] * 3, FakeLexical())
        self.assertEqual(out.shape, (3, len(names)))
        with self.assertRaises(ValueError):
            append_lexical_features(X, names, ["x"], FakeLexical())
        with self.assertRaises(ValueError):
            append_lexical_features(X, names[::-1], ["x"] * 3, FakeLexical())

    def test_branches_and_wrong_matrix(self):
        m = LexicalUnion(["logit_phobert_v3", "logit_xlmr", "logit_phobert"], [42])
        self.assertIn(0, m.indices["seen"])
        for name in ("all_rewrites", "diverse", "fluent"):
            self.assertNotIn(0, m.indices[name])
        with self.assertRaises(ValueError):
            m.components(np.zeros((3, 2)))
        val = [np.array(z) for z in ([.7, .1], [.1, .7], [.4, .9], [.25, .8])]
        m.components = lambda X: dict(zip(("seen", "all_rewrites", "fluent", "diverse"), val))
        m.weights = (.5, .25, .25)
        m.thresholds = (.6, .75)
        p = m.predict_proba(None)
        np.testing.assert_allclose(p.sum(axis=1), 1)
        np.testing.assert_array_equal(m.predict(None), [1, 1])
        m.thresholds = (.8, .8)
        np.testing.assert_array_equal(m.predict(None), [0, 0])


if __name__ == "__main__":
    unittest.main()
