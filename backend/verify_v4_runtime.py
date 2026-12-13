"""Đo bộ nhớ của một tiến trình suy luận chuẩn, chạy riêng trên GPU số 0."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import threading
import time

import torch
from inference import AITextDetector


def measure(folder):
    if not torch.cuda.is_available():
        raise RuntimeError("Cần CUDA để kiểm chứng FP16.")
    samples = []
    command = ["nvidia-smi", "-i", "0", "--query-gpu=memory.used", "--format=csv,noheader,nounits"]
    options = dict(text=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    baseline = int(subprocess.check_output(command, **options).strip())
    proc = subprocess.Popen(command + ["-lms", "100"], stdout=subprocess.PIPE, **options)

    def collect():
        for s in proc.stdout:
            if s.strip().isdigit():
                samples.append(int(s.strip()))

    watcher = threading.Thread(target=collect, daemon=True)
    watcher.start()
    try:
        torch.cuda.reset_peak_memory_stats()
        t0 = time.perf_counter()
        detector = AITextDetector(models_dir=str(folder), device="cuda", use_fp16=True)
        runtime = detector._hybrid
        models = [*runtime.models.values(), *(x.model for x in runtime.extractors.values())]
        assert len(models) == 8 and all(next(m.parameters()).dtype == torch.float16 for m in models)
        load_time = time.perf_counter() - t0
        rows = []
        texts = {
            "en": "The library opens early during exams. I usually sit by the window and review yesterday's notes. ",
            "vi": "Thư viện mở cửa sớm vào mùa thi. Tôi thường ngồi gần cửa sổ và xem lại những ghi chú của hôm trước. ",
        }
        for repeats in (1, 56, 1):
            for lang, sample in texts.items():
                text = (sample * repeats).strip()
                pred = detector.predict(text, force_language=lang)
                assert pred["language"] == lang and 0 <= pred["ai_probability"] <= 1
                assert pred["model_breakdown"]["ensemble_stacking"]["probability"] == pred["ai_probability"]
                if repeats > 1:
                    assert pred["text_stats"]["chunk_count"] > 1
                rows.append({"lang": lang, "words": len(text.split()), "ms": pred["inference_time_ms"]})
        for lang, sample in texts.items():
            sentences = detector.analyze_sentences(sample * 2, force_language=lang)
            assert len(sentences) >= 2 and all(0 <= row["ai_probability"] <= 1 for row in sentences)
        torch.cuda.synchronize()
        reserved = torch.cuda.max_memory_reserved()
        allocated = torch.cuda.max_memory_allocated()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
        watcher.join(timeout=5)
        proc.stdout.close()
    if len(samples) < 2:
        raise RuntimeError("Thiếu số đo nvidia-smi.")
    delta = max(samples) - baseline
    limit = 2_500_000_000
    return dict(gpu=torch.cuda.get_device_name(), precision="FP16", models=len(models),
                load_seconds=round(load_time, 2), documents=rows, sentence_checks=True,
                peak_allocated_bytes=allocated, peak_reserved_bytes=reserved,
                smi_samples=len(samples), smi_interval_ms=100, smi_baseline_mib=baseline,
                smi_total_peak_mib=max(samples), smi_peak_increase_mib=delta, limit_bytes=limit,
                passed=max(reserved, delta * 1024**2) <= limit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models_dir", type=Path, default=Path(__file__).resolve().parent / "output")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    results = measure(args.models_dir.resolve())
    args.report.write_text(json.dumps(results, indent=2) + "\n", encoding="utf8")
    print(results)
    raise SystemExit(0 if results["passed"] else 1)
