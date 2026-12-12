"""
Kaggle GPU T4 Remote Job: Huấn luyện FULL UN-FROZEN FacebookAI/xlm-roberta-base (512 tokens)
trên bộ dữ liệu Tiếng Việt v4.2 đa họ LLM (5+ họ không thuộc Hold-Out: Gemma-2, Llama-3.2,
Falcon-3, Granite-3.1, SmolLM2/Yi-1.5 — CẤM Qwen & Phi).
- 16 GB VRAM Tesla T4: KHÔNG đóng băng word_embeddings (khắc phục hoàn toàn nhược điểm social-media bias của ViSoBERT).
- Kiến trúc MeanPool + LayerNorm + head_lr = 10x backbone_lr + chọn checkpoint theo 0.4*Seen_AUC + 0.6*CF_vs_Human_AUC.
"""

import glob
import os
import shutil
import subprocess
import sys

os.environ["TOKENIZERS_PARALLELISM"] = "false"

print("=" * 80, flush=True)
print("  KAGGLE REMOTE JOB: VERITEXT TRAIN VI v4.2 — FULL XLM-ROBERTA-BASE (T4 GPU)", flush=True)
print("=" * 80, flush=True)

import torch
print(f"[*] PyTorch: {torch.__version__} | CUDA: {torch.cuda.is_available()}", flush=True)
if torch.cuda.is_available():
    print(f"[*] GPU: {torch.cuda.get_device_name(0)} ({torch.cuda.get_device_properties(0).total_memory/(1024**3):.2f} GB)", flush=True)

try:
    import sentencepiece  # noqa: F401
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "sentencepiece"], check=True)

REPO_URL = "https://github.com/D1vine-xyz/VeriText-AI.git"
CLONE_DIR = "/tmp/VeriText-AI"
if os.path.exists(CLONE_DIR):
    shutil.rmtree(CLONE_DIR, ignore_errors=True)
subprocess.run(["git", "clone", "--depth", "1", REPO_URL, CLONE_DIR], check=True)

BACKEND_DIR = os.path.join(CLONE_DIR, "backend")
os.chdir(BACKEND_DIR)
sys.path.insert(0, BACKEND_DIR)


def find_input(filename: str) -> str:
    matches = sorted(glob.glob(f"/kaggle/input/**/{filename}", recursive=True))
    if not matches:
        raise FileNotFoundError(f"Không tìm thấy {filename} trong /kaggle/input/**")
    return matches[0]


v4_train = find_input("vietnamese_v4_train.csv")
v4_val = find_input("vietnamese_v4_val_ext.csv")
extra_train = find_input("vi_v42_extra_train.csv")
extra_val = find_input("vi_v42_extra_val.csv")
test_csv = os.path.join(BACKEND_DIR, "data", "vietnamese_v3_test.csv")

merged_train = "/tmp/vietnamese_v4_2_train.csv"
merged_val = "/tmp/vietnamese_v4_2_val_ext.csv"
OUTPUT_DIR = "/kaggle/working"
os.makedirs(OUTPUT_DIR, exist_ok=True)

# 1. Hợp nhất dữ liệu v4 + v4.2 với 50/50 Human:AI + family-balanced weights & 0% leakage check
merge_cmd = [
    sys.executable, "merge_vi_v42_dataset.py",
    "--v4_train", v4_train,
    "--v4_val", v4_val,
    "--extra_train", extra_train,
    "--extra_val", extra_val,
    "--test_csv", test_csv,
    "--out_train", merged_train,
    "--out_val", merged_val,
    "--out_summary", os.path.join(OUTPUT_DIR, "vietnamese_v4_2_merge_summary.json"),
]
print("[*] Hợp nhất dữ liệu v4.2:", " ".join(merge_cmd), flush=True)
subprocess.run(merge_cmd, check=True)

# 2. Huấn luyện FULL UN-FROZEN uitnlp/visobert (512 tokens, 97M params, 195 MB FP16 VRAM, 4 epochs)
#    trên đủ 5 họ LLM ngoài Hold-Out (Gemma-2, Llama-3.2, Falcon-3, Granite-3.1, SmolLM2)
train_cmd = [
    sys.executable, "train_vi_v4.py",
    "--model_type", "xlmr",
    "--pretrained_name", "uitnlp/visobert",
    "--train_file", merged_train,
    "--val_file", merged_val,
    "--test_file", test_csv,
    "--output_dir", OUTPUT_DIR,
    "--epochs", "4",
    "--batch_size", "16",
    "--grad_accum", "2",
    "--lr", "2.5e-5",
    "--max_length", "512",
    "--label_smoothing", "0.05",
    "--fp16",
]
print("[*] Huấn luyện XLM-RoBERTa-base v4.2:", " ".join(train_cmd), flush=True)
res = subprocess.run(train_cmd)
if res.returncode != 0:
    sys.exit(res.returncode)

for fn in ("xlmr_vi_best.pt", "xlmr_vi_temperature.json", "training_log_xlmr_vi_v4.csv", "xlmr_vi_v4_test_results.json"):
    fp = os.path.join(OUTPUT_DIR, fn)
    assert os.path.exists(fp), f"Thiếu {fn}"
    print(f"  [v] {fn} ({os.path.getsize(fp)/(1024**2):.2f} MB)", flush=True)

print("[v] HOÀN TẤT VERITEXT TRAIN VI v4.2 XLM-ROBERTA-BASE!", flush=True)
