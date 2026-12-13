"""Chọn ngưỡng trên dự đoán ngoài fold của Validation VI."""

import numpy as np


MIN_FAMILY_RECALL = 0.84


def _thresholds(scores, human, max_fp, union):
    """Giữ một ngưỡng cho mỗi tập Human báo nhầm, kể cả trường hợp không báo nhầm."""
    rejected = np.unique(np.sort(scores[human])[::-1][:max_fp + 1])
    # Với cùng FP, ngưỡng thấp nhất tách khỏi Human tiếp theo giữ tối đa các mẫu AI.
    # Lấy trung điểm tới quan sát kế tiếp để không phụ thuộc làm tròn tại điểm biên.
    observations = np.unique(scores)
    upper = np.append(observations, 1.0)[np.searchsorted(observations, rejected, side="right")]
    thresholds = np.maximum((rejected + upper) / 2, np.nextafter(rejected, 1.0))
    # remap_prob_to_half kẹp ngưỡng mỗi nhánh vào chính khoảng này.
    lower, higher = (1e-4, 1.0 - 1e-4) if union else (np.nextafter(0.0, 1.0), np.nextafter(1.0, 0.0))
    return np.unique(np.clip(thresholds, lower, higher))


def _shortfall(acc, weakest, min_seen_acc):
    """Nếu chưa đạt, so mức vượt ngân sách lỗi của từng mục tiêu, giữ FPR là ràng buộc cứng."""
    return (
        np.maximum(0.0, min_seen_acc - acc) / max(1.0 - min_seen_acc, 1e-12)
        + np.maximum(0.0, MIN_FAMILY_RECALL - weakest) / (1.0 - MIN_FAMILY_RECALL)
    )


def oof_rank(stats, auc):
    return (
        stats["satisfies_fpr"], stats["all_constraints_passed"], -stats["constraint_shortfall"],
        stats["composite_score"], stats["min_family_cf_recall"], stats["seen_accuracy"],
        auc, -stats["seen_fpr"],
    )


def optimize_oof_thresholds(branches, labels, cf_mask, family_tags, max_fpr, min_seen_acc,
                            *, prioritize_seen=False):
    """Tối ưu một điểm hoặc hợp tối đa ba nhánh, không sử dụng dữ liệu ngoài Validation."""
    y = np.asarray(labels)
    cf = np.asarray(cf_mask, dtype=bool)
    tags = np.asarray(family_tags) if family_tags is not None else np.full(len(y), "cf")
    scores = [np.asarray(x, dtype=np.float64) for x in branches]
    if (not 1 <= len(scores) <= 3 or y.ndim != 1 or cf.shape != y.shape or tags.shape != y.shape
            or not np.isin(y, [0, 1]).all() or not 0 <= max_fpr < 1 or not 0 <= min_seen_acc <= 1):
        raise ValueError("Nhãn, số nhánh hoặc ràng buộc Validation không hợp lệ.")
    if any(p.shape != y.shape or not np.all((p >= 0) & (p <= 1)) for p in scores):
        raise ValueError("Điểm ngoài fold thiếu hoặc không nằm trong khoảng [0, 1].")
    human, ai, rewrite = (~cf & (y == 0)), (~cf & (y == 1)), (cf & (y == 1))
    n_human, n_ai = int(human.sum()), int(ai.sum())
    if not n_human or not n_ai:
        raise ValueError("Validation gốc cần cả Human và AI.")
    families = sorted(set(tags[rewrite]))
    # 29 / 100 == 0.29 nhưng 100 * 0.29 có thể nhỏ hơn 29 do số thực.
    max_fp = int(np.floor(np.nextafter(n_human * max_fpr, np.inf)))
    grids = [_thresholds(p, human, max_fp, len(scores) > 1) for p in scores]
    # Chặn tăng bộ nhớ bậc ba nếu chạy trên bộ validation lớn hơn nhiều.
    if len(grids) == 3:
        grids = [g[np.linspace(0, len(g) - 1, min(len(g), 80), dtype=int)] for g in grids]

    # Một mẫu âm tính khi tất cả nhánh đều dưới ngưỡng. Histogram tích lũy cho
    # phép đếm đồng thời mọi tổ hợp, không cần ma trận (số mẫu x số tổ hợp).
    shape = tuple(len(g) + 1 for g in grids)
    bins = np.ravel_multi_index(
        [np.searchsorted(g, p, side="right") for g, p in zip(grids, scores)], shape
    )

    def positives(mask):
        hist = np.bincount(bins[mask], minlength=int(np.prod(shape))).reshape(shape)
        for axis in range(len(shape)):
            hist = hist.cumsum(axis=axis)
        return mask.sum() - hist[(slice(None, -1),) * len(shape)]

    fp, tp = positives(human), positives(ai)
    fpr = fp / n_human
    accuracy = (n_human - fp + tp) / (n_human + n_ai)
    f1 = 2 * tp / (n_ai + tp + fp)
    family_recalls = {}
    for family in families:
        mask = rewrite & (tags == family)
        family_recalls[str(family)] = positives(mask) / mask.sum()
    if families:
        weakest = np.minimum.reduce(list(family_recalls.values()))
        average = np.mean(list(family_recalls.values()), axis=0)
    else:
        weakest = average = tp / n_ai
    objective = 0.45 * weakest + 0.30 * average + 0.25 * f1
    shortfall = _shortfall(accuracy, weakest, min_seen_acc)
    ok_fpr = fpr <= max_fpr
    ok_acc = accuracy >= min_seen_acc
    ok_family = (weakest >= MIN_FAMILY_RECALL) & bool(families) & (family_tags is not None)
    passed = ok_fpr & ok_acc & ok_family
    # Khi không có nghiệm, vẫn xuất điểm tốt nhất kèm FAIL và các ràng buộc bị trượt.
    candidates = ok_fpr if ok_fpr.any() else fp == fp.min()
    # Giữ ngưỡng chính xác gốc nếu có nghiệm. Trạng thái PASS vẫn cần đủ cả ba điều kiện.
    if prioritize_seen and (candidates & ok_acc).any():
        candidates = candidates & ok_acc
    for priority in (passed, -shortfall, objective, weakest, accuracy, -fpr):
        candidates = candidates & (priority == priority[candidates].max())
    ix = np.unravel_index(np.argmax(candidates), candidates.shape)
    thresholds = [float(g[i]) for g, i in zip(grids, ix)]
    prediction = np.logical_or.reduce([p >= th for p, th in zip(scores, thresholds)])
    cf_tp = int(prediction[rewrite].sum())
    cf_recall = float(cf_tp / rewrite.sum()) if rewrite.any() else float(tp[ix] / n_ai)
    cf_f1 = 2 * cf_tp / max(1, int(rewrite.sum() + prediction[cf].sum()))
    return {
        "threshold": thresholds[0] if len(scores) == 1 else 0.5,
        "branch_thresholds": thresholds,
        "branch_fpr": [float((p[human] >= th).mean()) for p, th in zip(scores, thresholds)],
        "combinations": int(passed.size),
        "feasible_combinations": int(passed.sum()),
        "satisfies_fpr": bool(ok_fpr[ix]),
        "satisfies_seen_acc": bool(ok_acc[ix]),
        "satisfies_family_recall": bool(ok_family[ix]),
        "all_constraints_passed": bool(passed[ix]),
        "constraint_shortfall": float(shortfall[ix]),
        "seen_fpr": float(fpr[ix]),
        "seen_accuracy": float(accuracy[ix]),
        "seen_f1": float(f1[ix]),
        "seen_ai_recall": float(tp[ix] / n_ai),
        "cf_recall": cf_recall,
        "min_family_cf_recall": float(weakest[ix]),
        "mean_family_cf_recall": float(average[ix]),
        "per_family_cf_recall": {k: float(v[ix]) for k, v in family_recalls.items()},
        "cf_f1": float(cf_f1 if cf.any() else f1[ix]),
        "cf_accuracy": float((prediction[cf] == y[cf]).mean() if cf.any() else accuracy[ix]),
        "composite_score": float(objective[ix]),
    }
