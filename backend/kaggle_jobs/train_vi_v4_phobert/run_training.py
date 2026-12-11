"""
Kaggle GPU T4 Remote Job: Huấn luyện PhoBERT base v2 (VeriText AI v4 — Tiếng Việt).
- Cài pyvi cho tách từ PhoBERT.
- Clone mã nguồn từ https://github.com/D1vine-xyz/VeriText-AI.git vào /tmp/VeriText-AI.
- Tự động tìm vietnamese_v4_train.csv và vietnamese_v4_val_ext.csv trong /kaggle/input/**.
- Xuất phobert_best.pt, phobert_temperature.json, training_log_phobert_v4.csv,
  phobert_v4_test_results.json và tokenizer_phobert/ trực tiếp vào /kaggle/working/.
"""

import glob
import os
import shutil
import subprocess
import sys

os.environ["TOKENIZERS_PARALLELISM"] = "false"

print("=" * 80)
print("  KAGGLE REMOTE JOB: VERITEXT TRAIN VI v4 — PHOBERT BASE v2 (TESLA T4 GPU)")
print("=" * 80)

# 1. Kiểm tra GPU CUDA
try:
    import torch

    print(f"[*] Phiên bản PyTorch : {torch.__version__}")
    print(f"[*] CUDA Sẵn sàng     : {torch.cuda.is_available()}")
    if torch.cuda.is_available():
        print(f"[*] Tên GPU           : {torch.cuda.get_device_name(0)}")
        vram_gb = torch.cuda.get_device_properties(0).total_memory / (1024**3)
        print(f"[*] Bộ nhớ GPU        : {vram_gb:.2f} GB")
    else:
        print("[!] CẢNH BÁO: Không tìm thấy GPU CUDA! Kiểm tra enable_gpu=true.")
except Exception as exc:
    print(f"[!] Lỗi kiểm tra GPU: {exc}")

# 2. Cài đặt thư viện pyvi (bắt buộc cho PhoBERT)
print("\n[*] Đang cài đặt thư viện pyvi...")
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "pyvi"], check=True)

# 3. Clone mã nguồn VeriText-AI vào /tmp/VeriText-AI
REPO_URL = "https://github.com/D1vine-xyz/VeriText-AI.git"
CLONE_DIR = "/tmp/VeriText-AI"

if os.path.exists(CLONE_DIR):
    shutil.rmtree(CLONE_DIR, ignore_errors=True)

print(f"[*] Đang clone mã nguồn từ GitHub: {REPO_URL} -> {CLONE_DIR}")
subprocess.run(["git", "clone", "--depth", "1", REPO_URL, CLONE_DIR], check=True)

BACKEND_DIR = os.path.join(CLONE_DIR, "backend")
os.chdir(BACKEND_DIR)
sys.path.insert(0, BACKEND_DIR)


def find_dataset_file(filename: str, fallback_rel: str) -> str:
    """Ưu tiên tìm file trong /kaggle/input/** (kernel_sources), sau đó fallback trong repo."""
    matches = sorted(glob.glob(f"/kaggle/input/**/{filename}", recursive=True))
    if matches:
        return matches[0]
    local_path = os.path.join(BACKEND_DIR, fallback_rel)
    if os.path.exists(local_path):
        return local_path
    all_inputs = glob.glob("/kaggle/input/**/*", recursive=True)[:40]
    raise FileNotFoundError(
        f"Không tìm thấy '{filename}' trong /kaggle/input/** hay '{local_path}'.\n"
        f"Các tệp hiện có trong /kaggle/input (tối đa 40): {all_inputs}"
    )


# 4. Định vị bộ dữ liệu v4 (Train + Val Ext) & bộ Test v3 độc lập (2.250 mẫu)
TRAIN_CSV = find_dataset_file("vietnamese_v4_train.csv", "data/vietnamese_v4_train.csv")
VAL_CSV = find_dataset_file("vietnamese_v4_val_ext.csv", "data/vietnamese_v4_val_ext.csv")
TEST_CSV = find_dataset_file("vietnamese_v3_test.csv", "data/vietnamese_v3_test.csv")

print("\n[*] Đường dẫn dữ liệu đã định vị:")
print(f"    - Train   : {TRAIN_CSV}")
print(f"    - Val Ext : {VAL_CSV}")
print(f"    - Test v3 : {TEST_CSV}")

# 5. Huấn luyện PhoBERT v4 và xuất thẳng artifacts vào /kaggle/working
OUTPUT_DIR = "/kaggle/working"
os.makedirs(OUTPUT_DIR, exist_ok=True)

train_cmd = [
    sys.executable,
    "train_vi_v4.py",
    "--model_type", "phobert",
    "--train_file", TRAIN_CSV,
    "--val_file", VAL_CSV,
    "--test_file", TEST_CSV,
    "--output_dir", OUTPUT_DIR,
    "--epochs", "4",
    "--batch_size", "16",
    "--lr", "2e-5",
    "--max_length", "256",
    "--label_smoothing", "0.05",
    "--fp16",
]

print("\n[*] Chạy lệnh huấn luyện:")
print("    " + " ".join(train_cmd))
res = subprocess.run(train_cmd)

if res.returncode != 0:
    print(f"\n[!] Huấn luyện PhoBERT v4 thất bại (exit code={res.returncode}).")
    sys.exit(res.returncode)

# 6. Xác minh các artifacts đầu ra trong /kaggle/working
expected_files = [
    "phobert_best.pt",
    "phobert_temperature.json",
    "training_log_phobert_v4.csv",
    "phobert_v4_test_results.json",
]
print("\n[*] Kiểm tra artifacts trong /kaggle/working:")
missing = []
for fname in expected_files:
    fpath = os.path.join(OUTPUT_DIR, fname)
    if os.path.exists(fpath):
        size_mb = os.path.getsize(fpath) / (1024**2)
        print(f"    [v] {fname} ({size_mb:.2f} MB)")
    else:
        print(f"    [X] THIẾU: {fname}")
        missing.append(fname)

if missing:
    print(f"[!] Thiếu file đầu ra bắt buộc: {missing}")
    sys.exit(1)

print("=" * 80)
print("  HOÀN TẤT KAGGLE JOB: VERITEXT TRAIN VI v4 PHOBERT!")
print("=" * 80)
