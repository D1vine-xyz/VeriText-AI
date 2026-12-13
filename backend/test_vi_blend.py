"""Kiểm tra tái lập điểm nhánh VI, không cần tải trọng số."""
import unittest

import numpy as np
import torch
from transformers import BatchEncoding

import evaluate_full_unseen_gate as gate
from vi_blend import combine


class BlendTests(unittest.TestCase):
    def test_boundaries(self):
        plan = dict(seen_weight=.25, median_neg_ll=2.7, upper_neg_ll=3.5, anomaly_threshold=.47)
        scores = combine(plan, np.array([1., 2.7, 3.5, 3.8, 2.]),
                         np.array([.1, .1, .1, .1, .4]), np.array([.1, .1, .1, .9, .1]),
                         np.array([.6, .8, .1, .1, .1]), np.array([.1, .1, .1, .1, .8]),
                         np.array([.1, .6, .47, .1, .1]))
        np.testing.assert_allclose(scores, [.6, .6, .5, .9, .5])

    def test_capture_replays_other_temperature_after_sort_and_chunking(self):
        class Tokenizer:
            def encode(self, text, **kwargs):
                return list(range(len(text.split()) * 3))

            def __call__(self, texts, **kwargs):
                ids = torch.tensor([[0, len(t), 2] for t in texts])
                return BatchEncoding(dict(input_ids=ids, attention_mask=torch.ones_like(ids)))

        def model(input_ids, **kwargs):
            return input_ids[:, 1].float() / 12. - 1.

        paragraph = " ".join("word" + str(i) for i in range(200))
        args = dict(model=model, tokenizer=Tokenizer(), texts=["short", paragraph, "x"],
                    device=torch.device("cpu"), use_fp16=False, max_length=256,
                    batch_size=2, chunk_words=175, overlap_words=30)
        capture = {}
        gate.run_single_model_on_texts(**args, temperature=1., capture=capture)
        self.assertGreater(len(capture["parts"].logits), len(args["texts"]))
        replay = capture["parts"].predictions(1.17)
        direct = gate.run_single_model_on_texts(**args, temperature=1.17)
        np.testing.assert_allclose(replay, direct, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
