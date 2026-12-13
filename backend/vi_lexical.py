"""Đặc trưng VI từ văn bản thuần. Từ điển và các SVM chỉ học trên Train."""
from collections import Counter
import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC

from train_vi_safety import assert_no_holdout_leakage, get_counterfactual_mask


_MARKS = ('”’“‘', '"', ',', '-', '.…', '()', '!?', ':;', '\n', '%', '$', '/*', '–—')
_PATTERNS = (
    r' ,', r' \.', r'\d[/.-]\d', r'\w,\s*[A-Z]', r'[.,]\w', r'\w-\w',
    r'[.?!] [A-Z]', r'\s{2,}', r'\b\d{4}\b', r'\b\w+\d\w*\b',
)
STYLE_NAMES = (
    "words", "chars_per_word", "capital_start", "closed_end", "period_end",
    "sentences", "sentence_mean", "sentence_std", "sentence_max", "sentence_min",
    "lower_unique", "unique", "capital_log", "title", "decimal", "uppercase",
    "ascii", "unique_pairs", "repeated_pairs", "frequent_pairs", "digits",
    "single_letter", "long_words",
    *(f"mark_{i}" for i in range(len(_MARKS))),
    *(f"pattern_{i}" for i in range(len(_PATTERNS))),
)
LEXICAL_NAMES = [f"vi_svm_{n}" for n in ("seen", "fluent", "rewrite", "diverse")]
LEXICAL_NAMES += [f"vi_style_{n}" for n in STYLE_NAMES]


def style_features(text):
    t = text.strip()
    counts = Counter(t)
    words = re.findall(r'\w+', t)
    lower = [word.lower() for word in words]
    n = max(1, len(words))
    pairs = Counter(zip(lower, lower[1:]))
    lengths = [len(s.split()) for s in re.split(r'[.?!\n…]+', t) if s.strip()] or [0]
    return [
        len(words), len(t) / n, t[:1].isupper(), bool(t) and t[-1] in '.?!"”’…',
        t[-1:] == '.', len(lengths), np.mean(lengths), np.std(lengths),
        max(lengths), min(lengths), len(set(lower)) / n, len(set(words)) / n,
        np.log1p(sum(c.isupper() for c in t)) / np.log1p(n),
        sum(w.istitle() for w in words) / n, sum(w.isdecimal() for w in words) / n,
        sum(w.isupper() for w in words) / n, sum(w.isascii() for w in words) / n,
        len(pairs) / n, sum(pairs.values()) - len(pairs),
        sum(k >= 3 for k in pairs.values()) / n, sum(c.isdigit() for c in t) / n,
        sum(len(w) == 1 for w in words) / n, sum(len(w) >= 5 for w in words) / n,
        *(sum(counts[ch] for ch in seq) / n for seq in _MARKS),
        *(len(re.findall(pt, t)) / n for pt in _PATTERNS),
    ]


class VietnameseLexicalFeatures:
    """Bốn điểm phân cách tuyến tính và thống kê hình thức, không cần GPU."""

    def fit_train(self, train):
        assert_no_holdout_leakage(train, "TRAIN")
        cf = get_counterfactual_mask(train)
        human = train["label"].to_numpy() == 0
        rewrite = train["aug_type"].str.contains("rewrite", na=False).to_numpy() & cf
        fluent = train["aug_type"].eq("human_to_ai_rewrite_fluent8b").to_numpy()
        gemma = train["aug_type"].eq("human_to_ai_rewrite_gemma3_4b").to_numpy()
        if (cf & human).any() or not human.any():
            raise ValueError("Tập Train cần văn bản người viết gốc và bản đối chứng nhãn AI.")
        self.vectorizer_ = TfidfVectorizer(
            lowercase=False, binary=True, dtype=np.float32, ngram_range=(1, 2),
            token_pattern=r'\w+|[^\w\s]', min_df=2,
        )
        matrix = self.vectorizer_.fit_transform(train["text"].str.strip())
        self.heads_ = []
        for positives in (~cf & ~human, fluent, rewrite, rewrite & ~(fluent | gemma)):
            if not positives.any():
                raise ValueError("Thiếu nhóm Train cho SVM tiếng Việt.")
            rows = human | positives
            head = LinearSVC(C=4, dual=True, tol=0.001, class_weight="balanced", random_state=42)
            self.heads_.append(head.fit(matrix[rows], positives[rows].astype(int)))
        return self

    def transform(self, texts):
        if not len(texts):
            return np.empty((0, len(LEXICAL_NAMES)))
        clean = [t.strip() for t in texts]
        matrix = self.vectorizer_.transform(clean)
        scores = [head.decision_function(matrix) for head in self.heads_]
        style = np.asarray([style_features(t) for t in clean], dtype=np.float64)
        out = np.column_stack([*scores, style])
        if out.shape != (len(clean), len(LEXICAL_NAMES)) or not np.isfinite(out).all():
            raise ValueError("Đặc trưng từ vựng tiếng Việt không hợp lệ.")
        return out
