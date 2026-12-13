"""Huấn luyện VI v4.5 bằng CPU từ cache validation của train_vi_hybrid_stacking.py."""
import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from train_vi_features import feature_manifest, file_sha256, load_features
from train_vi_hybrid_stacking import (
    build_vi_hybrid_features, extract_family_tags, fit_temperature_from_logits,
    grouped_validation_splits, fit_dual_plm_weights,
)
from train_vi_safety import assert_split_isolation, get_counterfactual_mask, source_groups
from train_vi_thresholds import optimize_oof_thresholds
from vi_lexical import LEXICAL_NAMES, VietnameseLexicalFeatures
from vi_lexical_meta import LexicalUnion
from zero_shot_features import ZeroShotFeatureExtractor


ROOT = Path(__file__).resolve().parent
SEEDS = (42, 101, 2026)
VERSION = "v4_5_vi_lexical"
ZS = list(ZeroShotFeatureExtractor.FEATURE_NAMES)
BASE = ["p_phobert", "p_xlmr", "logit_phobert", "logit_xlmr", "logit_phobert_v3", *ZS]
NAMES = BASE + LEXICAL_NAMES
WEIGHTS = {
    "general": (1., 0., 0.),
    "diverse": (.70, 0., .30),
    "balanced": (.45, .25, .30),
    "fluent": (.55, .30, .15),
}


def cache_inputs(models, val_path, size):
    checkpoints = {"phobert": models / "phobert_best.pt", "xlmr": models / "xlmr_vi_best.pt",
                   "phobert_v3": models / "phobert_v3_anchor.pt"}
    files = {**checkpoints, "val_csv": val_path}
    for name in ("zero_shot_features.py", "text_forensics.py", "models.py", "evaluate_full_unseen_gate.py"):
        files[name] = ROOT / name
    tokenizers = {"phobert": models / "tokenizer_phobert", "xlmr": models / "tokenizer_xlmr_vi"}
    manifest = feature_manifest(files, tokenizers, {"val": size}, checkpoints, ZS, False, True)
    manifest["xlmr_backbone"] = "xlm-roberta-base"
    return manifest


def tune(outputs, y, cf, tags):
    results = {}
    mean = {k: np.mean([o[k] for o in outputs], axis=0) for k in outputs[0]}
    for name, weights in WEIGHTS.items():
        scores = LexicalUnion.branches(mean, weights)
        stats = optimize_oof_thresholds(scores, y, cf, tags, .032, .98, prioritize_seen=True)
        ta, tb = stats["branch_thresholds"]
        repeats = []
        for o in outputs:
            a, b = LexicalUnion.branches(o, weights)
            pred = (a >= ta) | (b >= tb)
            repeats.append({
                "accuracy": float((pred[~cf] == y[~cf]).mean()),
                "fpr": float(pred[y == 0].mean()),
                "cf_recall": float(pred[cf].mean()),
                "min_recall": float(min(pred[tags == k].mean() for k in set(tags[cf]))),
            })
        stats["repeats"] = repeats
        stats["weights"] = weights
        results[name] = stats

    def rank(k):
        s = results[k]
        reps = s["repeats"]
        guard = min(r["accuracy"] for r in reps)
        robust = min(.65 * r["cf_recall"] + .35 * r["min_recall"] for r in reps)
        return (s["all_constraints_passed"], s["satisfies_seen_acc"] and s["satisfies_fpr"],
                robust - 2 * max(0., .98 - guard), s["seen_accuracy"])
    return max(results, key=rank), results


def train(models, cache, out):
    for file in ("vi_hybrid_stacking_v4.joblib", "vi_hybrid_stacking_report.json", "vi_ensemble_weights.json"):
        if (out / file).exists():
            raise FileExistsError(out / file)
    folder = ROOT / "data/counterfactual_v4"
    tr_path = folder / "vietnamese_v4_4_train.csv"
    val_path = folder / "vietnamese_v4_4_val_ext.csv"
    tr, val = pd.read_csv(tr_path), pd.read_csv(val_path)
    assert_split_isolation(val, None, tr)
    manifest = cache_inputs(models, val_path, len(val))
    cached = load_features(cache, manifest)
    if cached is None:
        raise ValueError("Cần cache FP16 khớp SHA-256, chỉ có validation v4.4.")
    plm, zs = cached[0]["val"], cached[1]["val"]
    lexical = VietnameseLexicalFeatures().fit_train(tr)
    lex = lexical.transform(val.text)
    y = val.label.to_numpy(dtype=int)
    cf = get_counterfactual_mask(val)
    tags = extract_family_tags(val, y, cf)
    groups = source_groups(val)
    rewrite = val.aug_type.str.contains("rewrite", na=False).to_numpy()
    fluent = val.aug_type.eq("human_to_ai_rewrite_fluent8b").to_numpy()
    masks = {"seen": ~cf, "all_rewrites": (y == 0) | rewrite,
             "fluent": (y == 0) | fluent, "diverse": (y == 0) | (rewrite & ~fluent)}

    def features(idx):
        details = {}
        for key, values in plm.items():
            fit_rows = idx[~cf[idx]] if key == "phobert_v3" else idx
            details[key] = fit_temperature_from_logits(values, y, fit_rows)
        temps = {k: round(v["temperature"], 4) for k, v in details.items()}
        matrix, outputs = build_vi_hybrid_features(plm, zs, temps, BASE, ZS)
        return np.column_stack([matrix, lex]), temps, details, outputs

    audits, repeats = [], []
    for seed in SEEDS:
        folds, audit = grouped_validation_splits(y, cf, tags, groups, 5, seed)
        audit.pop("internal_calibration", None)
        pred = {key: np.full(len(val), np.nan) for key in masks}
        for fold, (t, v) in enumerate(folds):
            X, temperatures, _, _ = features(t)
            audit["folds"][fold]["temperatures"] = temperatures
            m = LexicalUnion(NAMES, [seed]).fit(X[t], y[t], {k: a[t] for k, a in masks.items()})
            for key, values in m.components(X[v]).items():
                pred[key][v] = values
        if not all(np.isfinite(v).all() for v in pred.values()):
            raise ValueError("Thiếu điểm ngoài fold.")
        audits.append(audit)
        repeats.append(pred)
        print(f"Đã hoàn thành 5 fold, seed {seed}.", flush=True)
    name, results = tune(repeats, y, cf, tags)
    best = results[name]
    X, temps, details, outputs = features(np.arange(len(val)))
    pipeline = LexicalUnion(NAMES, SEEDS).fit(X, y, masks)
    pipeline.weights = WEIGHTS[name]
    pipeline.thresholds = best["branch_thresholds"]
    weights = fit_dual_plm_weights(outputs["phobert"][0], outputs["xlmr"][0], y)
    common = {
        "version": VERSION, "vi_temperatures": temps, "plm_weights": weights,
        "optimal_threshold": 0.5, "has_phobert_v3_anchor": True, "num_features": len(NAMES),
        "has_human_norm": False, "use_cross_lm": False,
    }
    bundle = {
        **common, "pipeline": pipeline, "lexical_transformer": lexical, "feature_names": NAMES,
        "temperatures": temps, "model_name": name, "zero_shot_feature_names": ZS,
    }
    report = {
        **common, "feature_names": NAMES, "grouped_cv": audits, "selected_model": name,
        "selected_model_cv": best, "all_candidates_cv": results, "feature_manifest": manifest,
        "val_samples": len(val), "val_seen_samples": int((~cf).sum()), "val_cf_samples": int(cf.sum()),
        "train_sha256": file_sha256(tr_path), "feature_cache_sha256": file_sha256(cache),
        "validation_status": "PASS" if best["all_constraints_passed"] else "FAIL",
        "test_comparison": None,
    }
    out.mkdir(exist_ok=True, parents=True)
    path = out / "vi_hybrid_stacking_v4.joblib"
    joblib.dump(bundle, path, compress=3)
    restored = joblib.load(path)
    np.testing.assert_allclose(pipeline.predict_proba(X[:40]), restored["pipeline"].predict_proba(X[:40]))
    report["bundle_sha256"] = file_sha256(path)

    def write(filename, value):
        (out / filename).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                                   encoding="utf-8")
    write("vi_hybrid_stacking_report.json", report)
    write("vi_ensemble_weights.json", {**common, "selected_meta_learner": name})
    for k, prefix in (("phobert", "phobert"), ("xlmr", "xlmr_vi"), ("phobert_v3", "phobert_v3_anchor")):
        write(prefix + "_temperature.json", {"version": VERSION, "model_type": k, **details[k]})
    print(name, report["validation_status"], best["seen_accuracy"], best["cf_recall"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models_dir", type=Path, required=True)
    parser.add_argument("--feature_cache", type=Path, required=True)
    parser.add_argument("--output_dir", type=Path, required=True)
    args = parser.parse_args()
    train(args.models_dir, args.feature_cache, args.output_dir)
