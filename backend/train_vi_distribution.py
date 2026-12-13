"""Thêm nhánh phát hiện bản viết lại bất thường vào ứng viên VI v4.5 đã huấn luyện."""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from train_vi_features import file_sha256, load_features
from train_vi_hybrid_stacking import compute_family_balanced_weights
from train_vi_lexical import (
    ROOT, SEEDS, NAMES, BASE, ZS, get_counterfactual_mask, source_groups, extract_family_tags,
    grouped_validation_splits, build_vi_hybrid_features,
    assert_split_isolation, LexicalUnion,
)
from vi_distribution import DistributionBranch, DistributionUnion


def choose_branch(base, extra, y, cf, tags):
    """Chỉ nhận ngưỡng giúp phát hiện thêm bản viết lại và giữ giới hạn lỗi trên dữ liệu gốc."""
    h, original = (y == 0), (~cf & (y == 1))
    if base.shape != y.shape or not np.isfinite(extra).all():
        raise ValueError("Điểm ngoài fold bị thiếu.")
    rows = []
    for et in (1., .75, .5, .25, 0.):
        weights = [et, 1. - et]
        scores = extra @ weights
        levels = np.unique(scores)
        for p in np.unique(np.sort(scores[h & ~base])[::-1][:10]):
            i = np.searchsorted(levels, p, side="right")
            if i == len(levels):
                continue
            th = float((p + levels[i]) * .5)
            if not 1e-4 <= th <= .9999:
                continue
            pred = base | (scores >= th)
            if pred[h].mean() > .032 or (pred[~cf] == y[~cf]).mean() < .98:
                continue
            gains = pred & ~base
            if not gains[cf].any():
                continue
            per_family = {str(k): float(pred[tags == k].mean()) for k in np.unique(tags[cf])}
            rows.append({
                "weights": weights, "threshold": th, "extra_fp": int(gains[h].sum()),
                "extra_tp_seen": int(gains[original].sum()), "extra_tp_cf": int(gains[cf].sum()),
                "seen_accuracy": float((pred[~cf] == y[~cf]).mean()), "seen_fpr": float(pred[h].mean()),
                "cf_recall": float(pred[cf].mean()), "per_family_cf_recall": per_family,
                "min_family_cf_recall": min(per_family.values()),
            })
    if not rows:
        raise ValueError("Không tìm được nhánh bổ sung đáp ứng điều kiện trên validation.")
    return max(rows, key=lambda s: (s["min_family_cf_recall"], s["cf_recall"], s["seen_accuracy"],
                                    -s["seen_fpr"], -abs(s["weights"][0] - .5)))


def train(parent, cache, out):
    report = json.loads((parent / "vi_hybrid_stacking_report.json").read_text(encoding="utf8"))
    file = parent / "vi_hybrid_stacking_v4.joblib"
    val_path = ROOT / "data/counterfactual_v4/vietnamese_v4_4_val_ext.csv"
    train_path = ROOT / "data/counterfactual_v4/vietnamese_v4_4_train.csv"
    manifest = report["feature_manifest"]
    if (report["version"] != "v4_5_vi_lexical" or file_sha256(file) != report["bundle_sha256"]
            or file_sha256(cache) != report["feature_cache_sha256"]
            or file_sha256(val_path) != manifest["sha256"]["val_csv"]
            or file_sha256(train_path) != report["train_sha256"]):
        raise ValueError("Không khớp nguồn gốc của bộ kết hợp VI v4.5.")
    for model, fname in (("phobert", "phobert_best.pt"), ("phobert_v3", "phobert_v3_anchor.pt"),
                         ("xlmr", "xlmr_vi_best.pt")):
        if file_sha256(parent / fname) != manifest["sha256"][model]:
            raise ValueError(f"Sai mã băm {model}.")
    bundle = joblib.load(file)
    if bundle["feature_names"] != NAMES or bundle["pipeline"].weights != (1., 0., 0.):
        raise ValueError("Cần mô hình hai nhánh general đã kiểm tra.")
    data = pd.read_csv(val_path)
    assert_split_isolation(data, None, pd.read_csv(train_path))
    y = data.label.to_numpy(dtype=int)
    cf = get_counterfactual_mask(data)
    tags = extract_family_tags(data, y, cf)
    groups = source_groups(data)
    mask = (y == 0) | np.isin(tags, ["smollm2", "granite31", "falcon3"])
    masks = {"seen": ~cf, "all_rewrites": (y == 0) | data.aug_type.str.contains("rewrite").to_numpy()}
    plm, zs = load_features(cache, manifest)
    lex = bundle["lexical_transformer"].transform(data.text)
    oof = np.full((len(SEEDS), len(y), 4), np.nan)
    for row, seed in enumerate(SEEDS):
        folds, audit = grouped_validation_splits(y, cf, tags, groups, 5, seed)
        for i, (t, v) in enumerate(folds):
            expected = report["grouped_cv"][row]["folds"][i]
            if audit["folds"][i]["validation_groups_sha256"] != expected["validation_groups_sha256"]:
                raise ValueError("Cách chia validation đã thay đổi.")
            temperatures = expected["temperatures"]
            X, _ = build_vi_hybrid_features(plm["val"], zs["val"], temperatures, BASE, ZS)
            X = np.column_stack([X, lex])
            model = LexicalUnion(NAMES, [seed])
            model.indices = {k: model.indices[k] for k in masks}
            model.fit(X[t], y[t], {k: a[t] for k, a in masks.items()})
            pred = model.components(X[v])
            sub = t[mask[t]]
            sw = compute_family_balanced_weights(y[sub], tags[sub])
            side = DistributionBranch(NAMES, [seed]).fit(X[sub], y[sub], sw)
            oof[row, v] = np.column_stack([pred["seen"], pred["all_rewrites"], side.scores(X[v])])
        print("Đã kiểm tra seed", seed, flush=True)
    if not np.isfinite(oof).all():
        raise ValueError("Thiếu dự đoán.")
    avg = oof.mean(axis=0)
    core = (avg[:, :2] >= bundle["pipeline"].thresholds).any(axis=1)
    old = report["selected_model_cv"]
    if core[cf].mean() != old["cf_recall"] or (core[~cf] == y[~cf]).mean() != old["seen_accuracy"]:
        raise ValueError("Không tái tạo được kết quả ngoài fold của mô hình gốc.")
    best = choose_branch(core, avg[:, 2:], y, cf, tags)
    full, _ = build_vi_hybrid_features(plm["val"], zs["val"], bundle["temperatures"], BASE, ZS)
    full = np.column_stack([full, lex])
    weights = compute_family_balanced_weights(y[mask], tags[mask])
    branch = DistributionBranch(NAMES, SEEDS).fit(full[mask], y[mask], weights)
    pipeline = DistributionUnion(bundle["pipeline"], branch, best["weights"], best["threshold"])
    version = "v4_6_vi_distribution"
    bundle.update(pipeline=pipeline, version=version, model_name="lexical_distribution")
    out.mkdir(exist_ok=True, parents=True)
    output = out / file.name
    if output.exists() or (out / "vi_hybrid_stacking_report.json").exists():
        raise FileExistsError(out)
    joblib.dump(bundle, output, compress=3)
    check = joblib.load(output)["pipeline"]
    np.testing.assert_allclose(check.predict_proba(full[:80]), pipeline.predict_proba(full[:80]))
    report.update(
        version=version, selected_model="lexical_distribution", parent_bundle_sha256=report["bundle_sha256"],
        bundle_sha256=file_sha256(output), selected_model_cv=best, parent_model_cv=old,
        validation_status="PASS" if best["min_family_cf_recall"] >= .84 else "FAIL",
    )
    report.pop("all_candidates_cv", None)
    params = json.loads((parent / "vi_ensemble_weights.json").read_text(encoding="utf8"))
    params.update(version=version, selected_meta_learner="lexical_distribution")
    for name, doc in (("vi_ensemble_weights", params), ("vi_hybrid_stacking_report", report)):
        (out / (name + ".json")).write_text(json.dumps(doc, indent=2, allow_nan=False) + "\n", encoding="utf8")
    print(best)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", required=True, type=Path)
    parser.add_argument("--feature_cache", required=True, type=Path)
    parser.add_argument("--output_dir", required=True, type=Path)
    args = parser.parse_args()
    train(args.parent, args.feature_cache, args.output_dir)
