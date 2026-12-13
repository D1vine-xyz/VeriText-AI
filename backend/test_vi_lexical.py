import unittest
from io import BytesIO

import joblib
import numpy as np
import pandas as pd

from vi_lexical import LEXICAL_NAMES, VietnameseLexicalFeatures


def train_examples():
    examples = [
        ("Bản tin đầu ngày của người viết.", 0, "original"),
        ("Bản tin tối từ người viết.", 0, "original"),
        ("Nội dung trả lời đầu ngày!", 1, "original"),
        ("Nội dung trả lời lúc tối.", 1, "original"),
        ("Bản tin được viết lại.", 1, "human_to_ai_rewrite_fluent8b"),
        ("Tóm lược bản tin lúc tối.", 1, "paired_human_rewrite"),
        ("Một bản tin được viết lại.", 1, "human_to_ai_rewrite_gemma3_4b"),
    ]
    return pd.DataFrame(examples, columns=["text", "label", "aug_type"])


class LexicalTests(unittest.TestCase):
    def test_batch_and_reload(self):
        feature = VietnameseLexicalFeatures().fit_train(train_examples())
        texts = ["Một bài viết mới.", "", "…!?", "1.237 chữ\nCâu hai.", "TỰA ĐỀ"]
        current = feature.transform(texts)
        self.assertEqual(current.shape, (len(texts), len(LEXICAL_NAMES)))
        self.assertEqual(len(set(LEXICAL_NAMES)), len(LEXICAL_NAMES))
        self.assertTrue(np.isfinite(current).all())
        self.assertEqual(feature.transform([]).shape, (0, len(LEXICAL_NAMES)))
        self.assertNotIn("TỰA", feature.vectorizer_.vocabulary_)
        buffer = BytesIO()
        joblib.dump(feature, buffer)
        buffer.seek(0)
        restored = joblib.load(buffer)
        np.testing.assert_allclose(current, np.vstack([restored.transform([t]) for t in texts]))

    def test_reject_excluded_family_or_missing_branch(self):
        for generator in ("Qwen2.5", "microsoft/Phi-3.5", "sail/Sailor2-8B"):
            with self.subTest(generator=generator), self.assertRaises(ValueError):
                VietnameseLexicalFeatures().fit_train(train_examples().assign(aug_model=generator))
        with self.assertRaises(ValueError):
            VietnameseLexicalFeatures().fit_train(train_examples().drop(index=4))


if __name__ == "__main__":
    unittest.main()
