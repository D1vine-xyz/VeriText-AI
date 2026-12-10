"""
Thực nghiệm Đo Độ Suy Giảm Hiệu Năng Trên Mô Hình LLM Bên Thứ 3 Chưa Từng Thấy (Unseen LLM Degradation Benchmark)
Đồ án Chuyên ngành Kỹ thuật Phần mềm: VeriText AI (Ensemble PLMs EN & PhoBERT v2 VI)

Mục tiêu khoa học:
  Rút tập mẫu phân tầng cân bằng từ tập Test độc lập (`english_v2_test.csv` và `vietnamese_v3_test.csv`),
  đưa qua một mô hình LLM bên thứ 3 hoàn toàn chưa từng xuất hiện trong quá trình huấn luyện
  (mặc định: `Qwen/Qwen2.5-1.5B-Instruct` của Alibaba Cloud — chạy cục bộ FP16 trên GPU RTX 3050,
   tùy chọn hỗ trợ `--backend gemini_api`) theo 2 kịch bản khắc nghiệt:
    1. Unseen LLM Paraphrase Attack: Bài AI gốc được Unseen LLM diễn đạt lại tự nhiên để né máy dò.
    2. Unseen LLM Human-to-AI Rewrite: Bài Người thật gốc được Unseen LLM viết lại toàn bộ.
  Sau đó giải phóng VRAM, nạp 4 checkpoint tự huấn luyện của VeriText AI (`inference.py`) và đo chính xác:
    Δ Accuracy, Δ Recall, Δ F1-Score, Δ AUC-ROC ở cả ngưỡng chuẩn (0.50) và ngưỡng Khóa luận (0.30).

Lưu kết quả vào:
  - backend/output/unseen_llm_degradation_results.json
  - backend/output/unseen_llm_degradation_samples.csv
"""

import argparse
import concurrent.futures
import gc
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import torch
from dotenv import load_dotenv
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CURRENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = CURRENT_DIR.parent
DATA_DIR = CURRENT_DIR / "data"
OUTPUT_DIR = CURRENT_DIR / "output"

if str(CURRENT_DIR) not in sys.path:
    sys.path.insert(0, str(CURRENT_DIR))

load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_LOCAL_LLM = "Qwen/Qwen2.5-1.5B-Instruct"

_PREAMBLE_RE = re.compile(
    r"^(?:here\s+is\s+(?:the\s+|a\s+)?rewritten\s+(?:text|version|passage)[^:\n]*:|"
    r"rewritten\s+(?:text|version|passage)[^:\n]*:|"
    r"paraphrased\s+(?:text|version|passage)[^:\n]*:|"
    r"dưới\s+đây\s+là\s+[^:\n]*:|"
    r"bản\s+viết\s+lại[^:\n]*:|"
    r"đoạn\s+văn\s+(?:đã\s+)?viết\s+lại[^:\n]*:)\s*",
    flags=re.IGNORECASE,
)


def clean_llm_output(text: str) -> str:
    s = (text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    s = _PREAMBLE_RE.sub("", s).strip()
    if (s.startswith('"') and s.endswith('"')) or (s.startswith("“") and s.endswith("”")):
        s = s[1:-1].strip()
    return s


def build_rewrite_prompt(text: str, lang: str, mode: str) -> Tuple[str, str]:
    """Trả về (system_prompt, user_prompt) trung thực cho 2 kịch bản."""
    clipped = " ".join(text.split()[:220])
    word_target = len(clipped.split())

    if lang == "vi":
        sys_p = (
            "Bạn là biên tập viên tiếng Việt giàu kinh nghiệm. "
            "Chỉ xuất ra đúng đoạn văn đã viết lại bằng tiếng Việt, không kèm lời mở đầu, giải thích hay dấu ngoặc kép."
        )
        if mode == "paraphrase_ai":
            usr_p = (
                f"Hãy diễn đạt lại hoàn toàn đoạn văn sau theo văn phong tự nhiên như sinh viên Việt Nam tự viết, "
                f"thay đổi cấu trúc câu, tránh các cụm từ sáo rỗng kiểu máy móc, giữ nguyên ý chính và độ dài khoảng {word_target} từ:\n\n"
                f"{clipped}"
            )
            return sys_p, usr_p
        usr_p = (
            f"Hãy đọc đoạn văn gốc sau và viết lại hoàn toàn thành một đoạn văn tiếng Việt mạch lạc, tự nhiên "
            f"bằng cách hành văn riêng của bạn, giữ đúng nội dung chính và độ dài khoảng {word_target} từ:\n\n"
            f"{clipped}"
        )
        return sys_p, usr_p

    sys_p = (
        "You are an experienced editor. Output ONLY the single rewritten English passage "
        "with no preamble, explanation, bullet list, or quotation marks."
    )
    if mode == "paraphrase_ai":
        usr_p = (
            f"Completely paraphrase the following English passage so it sounds natural and human-written. "
            f"Vary sentence rhythm, avoid generic AI clichés, preserve the core meaning, and keep around {word_target} words:\n\n"
            f"{clipped}"
        )
        return sys_p, usr_p
    usr_p = (
        f"Rewrite the following English passage completely in your own clear, fluent wording while keeping the same facts, "
        f"topic, and approximate length (~{word_target} words):\n\n"
        f"{clipped}"
    )
    return sys_p, usr_p


def sample_stratified_subset(
    csv_path: Path,
    n_per_class: int,
    group_col: str,
    seed: int = 42,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    df = pd.read_csv(csv_path)
    df["text"] = df["text"].astype(str).str.strip()
    df["wc"] = df["text"].apply(lambda x: len(x.split()))
    df = df[(df["wc"] >= 60) & (df["wc"] <= 280)].copy()

    def _pick_class(label_val: int) -> List[Dict[str, Any]]:
        sub = df[df["label"] == label_val].copy()
        if group_col in sub.columns:
            groups = list(sub[group_col].dropna().unique())
            rng = np.random.default_rng(seed + label_val)
            rng.shuffle(groups)
            buckets = {
                g: sub[sub[group_col] == g].sample(frac=1.0, random_state=seed + label_val).to_dict("records")
                for g in groups
            }
            picked: List[Dict[str, Any]] = []
            while len(picked) < n_per_class:
                progressed = False
                for g in groups:
                    if buckets[g] and len(picked) < n_per_class:
                        picked.append(buckets[g].pop(0))
                        progressed = True
                if not progressed:
                    break
            return picked
        return sub.sample(n=min(n_per_class, len(sub)), random_state=seed + label_val).to_dict("records")

    return _pick_class(0), _pick_class(1)


def generate_rewrites_local_hf(
    model_name: str,
    jobs: List[Tuple[str, str, List[Dict[str, Any]]]],
    batch_size: int = 4,
    max_new_tokens: int = 340,
) -> Dict[Tuple[str, str], List[Dict[str, Any]]]:
    """
    Chạy mô hình Unseen LLM mã nguồn mở (vd: Qwen/Qwen2.5-1.5B-Instruct) trực tiếp trên CUDA FP16
    bằng batching trái (left-padding), sau đó giải phóng sạch GPU VRAM trước khi chạy VeriText AI.
    """
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32
    print(f"\n[*] Đang nạp Unseen LLM cục bộ: {model_name} ({device}, {dtype})...", flush=True)
    t_load = time.time()

    tok = AutoTokenizer.from_pretrained(model_name)
    tok.padding_side = "left"
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        model_name,
        torch_dtype=dtype,
        low_cpu_mem_usage=True,
    ).to(device)
    model.eval()
    vram_mb = (torch.cuda.memory_allocated(0) / (1024 ** 2)) if device == "cuda" else 0.0
    print(f"[v] Đã nạp {model_name} trong {time.time() - t_load:.1f}s (VRAM: {vram_mb:.1f} MB)", flush=True)

    outputs_by_job: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}

    try:
        for step_idx, (lang, mode, items) in enumerate(jobs, start=1):
            print(f"\n[*] Bước {step_idx}/{len(jobs)}: {lang.upper()} • {mode} ({len(items)} mẫu)...", flush=True)
            recs: List[Dict[str, Any]] = []
            for start in range(0, len(items), batch_size):
                chunk = items[start : start + batch_size]
                prompts_formatted = []
                for it in chunk:
                    sys_p, usr_p = build_rewrite_prompt(it["text"], lang=lang, mode=mode)
                    msgs = [
                        {"role": "system", "content": sys_p},
                        {"role": "user", "content": usr_p},
                    ]
                    prompts_formatted.append(
                        tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
                    )

                enc = tok(
                    prompts_formatted,
                    return_tensors="pt",
                    padding=True,
                    truncation=True,
                    max_length=1024,
                ).to(device)
                prompt_len = enc["input_ids"].shape[1]

                with torch.inference_mode():
                    gen_ids = model.generate(
                        **enc,
                        max_new_tokens=max_new_tokens,
                        do_sample=True,
                        temperature=0.72,
                        top_p=0.90,
                        repetition_penalty=1.08,
                        pad_token_id=tok.pad_token_id,
                    )

                for i, it in enumerate(chunk):
                    new_tokens = gen_ids[i, prompt_len:]
                    raw_out = tok.decode(new_tokens, skip_special_tokens=True)
                    cleaned = clean_llm_output(raw_out)
                    recs.append({
                        "orig_text": it["text"],
                        "rewritten_text": cleaned if len(cleaned.split()) >= 20 else None,
                        "error": None if len(cleaned.split()) >= 20 else f"Short output ({len(cleaned.split())} words)",
                        "group": it.get("domain") or it.get("genre") or it.get("source") or "",
                        "source": it.get("source") or "",
                    })

                ok_cnt = sum(1 for r in recs if r["rewritten_text"])
                print(
                    f"    [{lang.upper()} • {mode}] Tiến độ: {len(recs)}/{len(items)} (thành công: {ok_cnt})",
                    flush=True,
                )

            outputs_by_job[(lang, mode)] = recs
    finally:
        del model
        del tok
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        print("[*] Đã giải phóng hoàn toàn GPU VRAM sau khi sinh mẫu Unseen LLM.", flush=True)

    return outputs_by_job


def call_gemini_api(prompt: str, api_key: str, model_name: str, max_retries: int = 4) -> Tuple[Optional[str], Optional[str]]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
    payload = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.75, "topP": 0.92, "maxOutputTokens": 2048},
    }).encode("utf-8")
    last_err = None
    for attempt in range(max_retries):
        try:
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=35) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
            final_parts = [p.get("text", "") for p in parts if not p.get("thought") and p.get("text")]
            cleaned = clean_llm_output("\n".join(final_parts))
            if len(cleaned.split()) >= 20:
                return cleaned, None
            last_err = f"Too short ({len(cleaned.split())} words)"
        except Exception as e:
            last_err = f"{type(e).__name__}: {str(e)[:120]}"
            time.sleep(2.0 * (attempt + 1))
    return None, last_err


def generate_rewrites_gemini_api(
    model_name: str,
    jobs: List[Tuple[str, str, List[Dict[str, Any]]]],
    workers: int = 3,
) -> Dict[Tuple[str, str], List[Dict[str, Any]]]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Thiếu GEMINI_API_KEY trong c:\\DoAn\\.env")
    outputs_by_job: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for step_idx, (lang, mode, items) in enumerate(jobs, start=1):
        print(f"\n[*] Bước {step_idx}/{len(jobs)}: {lang.upper()} • {mode} ({len(items)} mẫu qua API {model_name})...", flush=True)
        res_list: List[Optional[Dict[str, Any]]] = [None] * len(items)

        def _one(idx: int, it: Dict[str, Any]):
            sys_p, usr_p = build_rewrite_prompt(it["text"], lang=lang, mode=mode)
            out, err = call_gemini_api(f"{sys_p}\n\n{usr_p}", api_key=api_key, model_name=model_name)
            return idx, {
                "orig_text": it["text"],
                "rewritten_text": out,
                "error": err,
                "group": it.get("domain") or it.get("genre") or it.get("source") or "",
                "source": it.get("source") or "",
            }

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            for fut in concurrent.futures.as_completed([ex.submit(_one, i, it) for i, it in enumerate(items)]):
                idx, rec = fut.result()
                res_list[idx] = rec
        outputs_by_job[(lang, mode)] = [r for r in res_list if r is not None]
    return outputs_by_job


def compute_binary_metrics(y_true: List[int], probs: List[float], threshold: float = 0.5) -> Dict[str, Any]:
    y_arr = np.array(y_true, dtype=int)
    p_arr = np.array(probs, dtype=float)
    preds = (p_arr >= threshold).astype(int)

    acc = float(accuracy_score(y_arr, preds))
    prec = float(precision_score(y_arr, preds, zero_division=0))
    rec = float(recall_score(y_arr, preds, zero_division=0))
    f1 = float(f1_score(y_arr, preds, zero_division=0))
    auc = float(roc_auc_score(y_arr, p_arr)) if len(set(y_true)) > 1 else 0.0

    human_mask = y_arr == 0
    ai_mask = y_arr == 1
    fpr = float(np.mean(preds[human_mask] == 1)) if np.any(human_mask) else 0.0
    fnr = float(np.mean(preds[ai_mask] == 0)) if np.any(ai_mask) else 0.0

    return {
        "n_samples": int(len(y_arr)),
        "n_human": int(np.sum(human_mask)),
        "n_ai": int(np.sum(ai_mask)),
        "threshold": threshold,
        "accuracy": round(acc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "auc": round(auc, 4),
        "fpr": round(fpr, 4),
        "fnr": round(fnr, 4),
        "mean_prob_human": round(float(np.mean(p_arr[human_mask])), 4) if np.any(human_mask) else 0.0,
        "mean_prob_ai": round(float(np.mean(p_arr[ai_mask])), 4) if np.any(ai_mask) else 0.0,
    }


def compute_degradation(base: Dict[str, Any], stress: Dict[str, Any]) -> Dict[str, float]:
    return {
        "delta_accuracy_pct": round((stress["accuracy"] - base["accuracy"]) * 100.0, 2),
        "delta_recall_pct": round((stress["recall"] - base["recall"]) * 100.0, 2),
        "delta_f1_pct": round((stress["f1"] - base["f1"]) * 100.0, 2),
        "delta_auc_pct": round((stress["auc"] - base["auc"]) * 100.0, 2),
        "delta_mean_prob_ai_pct": round((stress["mean_prob_ai"] - base["mean_prob_ai"]) * 100.0, 2),
    }


def main():
    parser = argparse.ArgumentParser(description="Đo độ suy giảm mô hình VeriText AI trên Unseen 3rd-Party LLM")
    parser.add_argument("--backend", choices=["local_hf", "gemini_api"], default="local_hf")
    parser.add_argument("--model", type=str, default=DEFAULT_LOCAL_LLM)
    parser.add_argument("--n-per-class", type=int, default=25)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    print("=" * 76, flush=True)
    print(f"  THỰC NGHIỆM ĐO ĐỘ SUY GIẢM TRÊN UNSEEN 3RD-PARTY LLM: {args.model}", flush=True)
    print(f"  Backend: {args.backend} | Mẫu: {args.n_per_class} Human + {args.n_per_class} AI / ngôn ngữ", flush=True)
    print("=" * 76, flush=True)

    en_humans, en_ais = sample_stratified_subset(DATA_DIR / "english_v2_test.csv", args.n_per_class, "domain", args.seed)
    vi_humans, vi_ais = sample_stratified_subset(DATA_DIR / "vietnamese_v3_test.csv", args.n_per_class, "genre", args.seed)
    print(f"[*] Đã rút mẫu Test độc lập: EN ({len(en_humans)}H + {len(en_ais)}AI), VI ({len(vi_humans)}H + {len(vi_ais)}AI)", flush=True)

    jobs = [
        ("en", "paraphrase_ai", en_ais),
        ("en", "rewrite_human", en_humans),
        ("vi", "paraphrase_ai", vi_ais),
        ("vi", "rewrite_human", vi_humans),
    ]

    t_gen0 = time.time()
    if args.backend == "local_hf":
        gen_map = generate_rewrites_local_hf(args.model, jobs, batch_size=args.batch_size)
    else:
        gen_map = generate_rewrites_gemini_api(args.model, jobs)
    gen_sec = round(time.time() - t_gen0, 1)
    print(f"\n[v] Hoàn tất sinh toàn bộ 100 mẫu Unseen LLM ({args.model}) trong {gen_sec}s.", flush=True)

    from inference import AITextDetector

    detector = AITextDetector(models_dir=str(OUTPUT_DIR), load_phobert=True)
    sample_logs: List[Dict[str, Any]] = []

    def _score_texts(texts: List[str], lang: str) -> List[Dict[str, Any]]:
        return [detector.predict(txt, threshold=0.5, detailed=True, force_language=lang) for txt in texts]

    def _evaluate_language(
        lang: str,
        humans: List[Dict[str, Any]],
        ais: List[Dict[str, Any]],
        ai_para_recs: List[Dict[str, Any]],
        hum_rew_recs: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        h_preds = _score_texts([h["text"] for h in humans], lang)
        a_preds = _score_texts([a["text"] for a in ais], lang)
        h_probs = [float(p["ai_probability"]) for p in h_preds]
        a_probs = [float(p["ai_probability"]) for p in a_preds]

        for h, p in zip(humans, h_preds):
            sample_logs.append({
                "language": lang, "scenario": "baseline_human", "true_label": 0,
                "group": h.get("domain") or h.get("genre") or "",
                "ai_probability": p["ai_probability"], "pred_050": int(p["ai_probability"] >= 0.5),
                "word_count": len(h["text"].split()), "text_preview": h["text"][:160].replace("\n", " "),
            })
        for a, p in zip(ais, a_preds):
            sample_logs.append({
                "language": lang, "scenario": "baseline_ai", "true_label": 1,
                "group": a.get("domain") or a.get("genre") or "",
                "ai_probability": p["ai_probability"], "pred_050": int(p["ai_probability"] >= 0.5),
                "word_count": len(a["text"].split()), "text_preview": a["text"][:160].replace("\n", " "),
            })

        base_050 = compute_binary_metrics([0] * len(h_probs) + [1] * len(a_probs), h_probs + a_probs, threshold=0.5)
        base_030 = compute_binary_metrics([0] * len(h_probs) + [1] * len(a_probs), h_probs + a_probs, threshold=0.3)

        valid_para = [r for r in ai_para_recs if r["rewritten_text"]]
        para_preds = _score_texts([r["rewritten_text"] for r in valid_para], lang)
        para_probs = [float(p["ai_probability"]) for p in para_preds]
        for r, p in zip(valid_para, para_preds):
            sample_logs.append({
                "language": lang, "scenario": "unseen_llm_paraphrase_ai", "true_label": 1,
                "group": r["group"], "ai_probability": p["ai_probability"], "pred_050": int(p["ai_probability"] >= 0.5),
                "word_count": len(r["rewritten_text"].split()), "text_preview": r["rewritten_text"][:160].replace("\n", " "),
            })
        para_050 = compute_binary_metrics([0] * len(h_probs) + [1] * len(para_probs), h_probs + para_probs, threshold=0.5)
        para_030 = compute_binary_metrics([0] * len(h_probs) + [1] * len(para_probs), h_probs + para_probs, threshold=0.3)

        valid_rew = [r for r in hum_rew_recs if r["rewritten_text"]]
        rew_preds = _score_texts([r["rewritten_text"] for r in valid_rew], lang)
        rew_probs = [float(p["ai_probability"]) for p in rew_preds]
        for r, p in zip(valid_rew, rew_preds):
            sample_logs.append({
                "language": lang, "scenario": "unseen_llm_rewrite_human", "true_label": 1,
                "group": r["group"], "ai_probability": p["ai_probability"], "pred_050": int(p["ai_probability"] >= 0.5),
                "word_count": len(r["rewritten_text"].split()), "text_preview": r["rewritten_text"][:160].replace("\n", " "),
            })
        rew_050 = compute_binary_metrics([0] * len(h_probs) + [1] * len(rew_probs), h_probs + rew_probs, threshold=0.5)
        rew_030 = compute_binary_metrics([0] * len(h_probs) + [1] * len(rew_probs), h_probs + rew_probs, threshold=0.3)

        individual_en = None
        if lang == "en":
            def _ex(preds_list: List[Dict[str, Any]], key: str) -> List[float]:
                return [
                    float(((p.get("model_breakdown") or {}).get("individual_models") or {}).get(key, {}).get("probability", p["ai_probability"]))
                    for p in preds_list
                ]

            individual_en = {}
            for mkey in ("bert", "roberta", "longformer"):
                mh, ma, mp, mr = _ex(h_preds, mkey), _ex(a_preds, mkey), _ex(para_preds, mkey), _ex(rew_preds, mkey)
                b_m = compute_binary_metrics([0] * len(mh) + [1] * len(ma), mh + ma, 0.5)
                p_m = compute_binary_metrics([0] * len(mh) + [1] * len(mp), mh + mp, 0.5)
                r_m = compute_binary_metrics([0] * len(mh) + [1] * len(mr), mh + mr, 0.5)
                individual_en[mkey] = {
                    "baseline": {"accuracy": b_m["accuracy"], "recall": b_m["recall"], "f1": b_m["f1"], "auc": b_m["auc"]},
                    "paraphrase_ai": {"accuracy": p_m["accuracy"], "recall": p_m["recall"], "f1": p_m["f1"], "auc": p_m["auc"]},
                    "rewrite_human": {"accuracy": r_m["accuracy"], "recall": r_m["recall"], "f1": r_m["f1"], "auc": r_m["auc"]},
                }

        return {
            "baseline_th050": base_050,
            "baseline_th030": base_030,
            "scenario_1_paraphrase_ai": {
                "metrics_th050": para_050,
                "metrics_th030": para_030,
                "degradation_th050": compute_degradation(base_050, para_050),
                "degradation_th030": compute_degradation(base_030, para_030),
                "failed_generations": len(ai_para_recs) - len(valid_para),
            },
            "scenario_2_rewrite_human": {
                "metrics_th050": rew_050,
                "metrics_th030": rew_030,
                "degradation_th050": compute_degradation(base_050, rew_050),
                "degradation_th030": compute_degradation(base_030, rew_030),
                "failed_generations": len(hum_rew_recs) - len(valid_rew),
            },
            "individual_models_en": individual_en,
        }

    print("\n[*] Đang chấm điểm cục bộ trên GPU bằng 4 checkpoint VeriText AI...", flush=True)
    en_rep = _evaluate_language("en", en_humans, en_ais, gen_map[("en", "paraphrase_ai")], gen_map[("en", "rewrite_human")])
    vi_rep = _evaluate_language("vi", vi_humans, vi_ais, gen_map[("vi", "paraphrase_ai")], gen_map[("vi", "rewrite_human")])

    summary = {
        "unseen_llm_model": args.model,
        "backend": args.backend,
        "seed": args.seed,
        "n_per_class": args.n_per_class,
        "generation_time_sec": gen_sec,
        "english_ensemble_v2": en_rep,
        "vietnamese_phobert_v31": vi_rep,
    }

    out_json = OUTPUT_DIR / "unseen_llm_degradation_results.json"
    out_csv = OUTPUT_DIR / "unseen_llm_degradation_samples.csv"
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    pd.DataFrame(sample_logs).to_csv(out_csv, index=False, encoding="utf-8-sig")

    print("\n" + "=" * 76, flush=True)
    print(f"  KẾT QUẢ ĐO ĐỘ SUY GIẢM VỚI UNSEEN LLM: {args.model}", flush=True)
    print("=" * 76, flush=True)
    for title, rep in [
        ("TUYẾN TIẾNG ANH (Ensemble 3 PLMs + Stacking)", en_rep),
        ("TUYẾN TIẾNG VIỆT (PhoBERT base v2 + PyVi)", vi_rep),
    ]:
        b = rep["baseline_th050"]
        s1 = rep["scenario_1_paraphrase_ai"]["metrics_th050"]
        d1 = rep["scenario_1_paraphrase_ai"]["degradation_th050"]
        s2 = rep["scenario_2_rewrite_human"]["metrics_th050"]
        d2 = rep["scenario_2_rewrite_human"]["degradation_th050"]
        s1_30 = rep["scenario_1_paraphrase_ai"]["metrics_th030"]
        s2_30 = rep["scenario_2_rewrite_human"]["metrics_th030"]
        print(f"\n>>> {title}", flush=True)
        print(
            f"  [Baseline Gốc | th=0.50]         Acc={b['accuracy']*100:.2f}% | Recall={b['recall']*100:.2f}% | "
            f"F1={b['f1']*100:.2f}% | AUC={b['auc']*100:.2f}% | FPR={b['fpr']*100:.2f}% | MeanP(AI)={b['mean_prob_ai']*100:.1f}%",
            flush=True,
        )
        print(
            f"  [1. Paraphrase AI | th=0.50]     Acc={s1['accuracy']*100:.2f}% ({d1['delta_accuracy_pct']:+.2f}%) | "
            f"Recall={s1['recall']*100:.2f}% ({d1['delta_recall_pct']:+.2f}%) | F1={s1['f1']*100:.2f}% ({d1['delta_f1_pct']:+.2f}%) | "
            f"AUC={s1['auc']*100:.2f}% ({d1['delta_auc_pct']:+.2f}%) | MeanP(AI)={s1['mean_prob_ai']*100:.1f}%",
            flush=True,
        )
        print(
            f"  [1. Paraphrase AI | th=0.30]     Acc={s1_30['accuracy']*100:.2f}% | Recall={s1_30['recall']*100:.2f}% | "
            f"F1={s1_30['f1']*100:.2f}% | FPR={s1_30['fpr']*100:.2f}%",
            flush=True,
        )
        print(
            f"  [2. Rewrite Human->AI | th=0.50] Acc={s2['accuracy']*100:.2f}% ({d2['delta_accuracy_pct']:+.2f}%) | "
            f"Recall={s2['recall']*100:.2f}% ({d2['delta_recall_pct']:+.2f}%) | F1={s2['f1']*100:.2f}% ({d2['delta_f1_pct']:+.2f}%) | "
            f"AUC={s2['auc']*100:.2f}% ({d2['delta_auc_pct']:+.2f}%) | MeanP(AI)={s2['mean_prob_ai']*100:.1f}%",
            flush=True,
        )
        print(
            f"  [2. Rewrite Human->AI | th=0.30] Acc={s2_30['accuracy']*100:.2f}% | Recall={s2_30['recall']*100:.2f}% | "
            f"F1={s2_30['f1']*100:.2f}% | FPR={s2_30['fpr']*100:.2f}%",
            flush=True,
        )

    print(f"\n[v] Đã lưu báo cáo JSON tại: {out_json}", flush=True)
    print(f"[v] Đã lưu chi tiết từng mẫu tại: {out_csv}", flush=True)


if __name__ == "__main__":
    main()
