"""
Kaggle GPU T4 Remote Job — VeriText AI v4 EN Part 1:
Huấn luyện tuần tự BERT (bert-base-uncased) và RoBERTa (roberta-base) trên dữ liệu đối chứng `english_v3`.
- Nguồn mã: https://github.com/D1vine-xyz/VeriText-AI.git
- Nguồn dữ liệu ưu tiên: /kaggle/input/** (từ kernel `quannguyenxx/veritext-aug-en-v3`), fallback `backend/data/english_v3_*.csv`.
- Xuất toàn bộ checkpoint (`bert_best.pt`, `roberta_best.pt`), temperature JSONs, logs & báo cáo vào `/kaggle/working/`.
"""

import gc
import os
import subprocess
import sys
from typing import List, Optional

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "true")

print("=" * 80)
print("  KAGGLE GPU JOB: VERITEXT AI v4 — TRAIN EN PART 1 (BERT + RoBERTa)")
print("=" * 80)


def log_gpu_info() -> None:
    try:
        import torch
        print(f"[*] PyTorch Version : {torch.__version__}")
        print(f"[*] CUDA Available  : {torch.cuda.is_available()}")
        if torch.cuda.is_available():
            print(f"[*] GPU Device      : {torch.cuda.get_device_name(0)}")
            total_gb = torch.cuda.get_device_properties(0).total_memory / (1024 ** 3)
            print(f"[*] GPU VRAM        : {total_gb:.2f} GB")
        else:
            print("[!] CẢNH BÁO: Không phát hiện GPU CUDA! Kiểm tra enable_gpu=true.")
    except Exception as exc:
        print(f"[!] Lỗi kiểm tra GPU: {exc}")


def clear_gpu_memory() -> None:
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
    except Exception:
        pass


def find_file(candidates: List[str], search_roots: List[str]) -> Optional[str]:
    """Tìm kiếm đệ quy danh sách tên file ưu tiên trong `/kaggle/input/**` rồi tới fallback cục bộ."""
    for root_dir in search_roots:
        if not root_dir or not os.path.exists(root_dir):
            continue
        for cand in candidates:
            direct = os.path.join(root_dir, cand)
            if os.path.isfile(direct):
                return os.path.abspath(direct)
        for dirpath, _, filenames in os.walk(root_dir):
            for cand in candidates:
                if cand in filenames:
                    return os.path.abspath(os.path.join(dirpath, cand))
    return None


def dump_kaggle_input_tree() -> None:
    if not os.path.exists("/kaggle/input"):
        print("  (Thư mục /kaggle/input không tồn tại)")
        return
    print("[*] Danh sách file hiện có trong /kaggle/input:")
    for dirpath, _, filenames in os.walk("/kaggle/input"):
        for fn in sorted(filenames):
            print(f"    - {os.path.join(dirpath, fn)}")


log_gpu_info()

# 1. Clone mã nguồn VeriText AI vào /tmp/VeriText-AI
REPO_URL = "https://github.com/D1vine-xyz/VeriText-AI.git"
CLONE_DIR = "/tmp/VeriText-AI"

if os.path.exists(CLONE_DIR):
    print(f"[*] Cập nhật mã nguồn tại {CLONE_DIR} (git pull)...")
    subprocess.run(["git", "-C", CLONE_DIR, "pull", "--ff-only"], check=False)
else:
    print(f"[*] Đang clone mã nguồn từ {REPO_URL} -> {CLONE_DIR}...")
    subprocess.run(["git", "clone", "--depth", "1", REPO_URL, CLONE_DIR], check=True)

BACKEND_DIR = os.path.join(CLONE_DIR, "backend")
os.chdir(BACKEND_DIR)
sys.path.insert(0, BACKEND_DIR)

# 2. Tự động tìm english_v3_train.csv & english_v3_val_ext.csv trong /kaggle/input/** (fallback backend/data/)
INPUT_ROOTS = ["/kaggle/input", os.path.join(BACKEND_DIR, "data")]
TRAIN_CSV = find_file(["english_v3_train.csv"], INPUT_ROOTS)
VAL_EXT_CSV = find_file(["english_v3_val_ext.csv", "english_v3_val.csv"], INPUT_ROOTS)
TEST_CSV = find_file(["english_v2_test.csv"], [os.path.join(BACKEND_DIR, "data"), "/kaggle/input"])
TOEFL_CSV = find_file(["toefl_dataset.csv"], [os.path.join(BACKEND_DIR, "data"), "/kaggle/input"])

print("\n[*] Kết quả phân giải dữ liệu:")
print(f"    - Train CSV   : {TRAIN_CSV}")
print(f"    - Val Ext CSV : {VAL_EXT_CSV}")
print(f"    - Test CSV    : {TEST_CSV}")
print(f"    - TOEFL CSV   : {TOEFL_CSV}")

if not TRAIN_CSV or not VAL_EXT_CSV or not TEST_CSV:
    dump_kaggle_input_tree()
    raise FileNotFoundError(
        "Thiếu file dữ liệu bắt buộc (english_v3_train.csv / english_v3_val_ext.csv / english_v2_test.csv). "
        "Kiểm tra kernel_sources=['quannguyenxx/veritext-aug-en-v3'] hoặc backend/data/."
    )

OUTPUT_DIR = "/kaggle/working"
os.makedirs(OUTPUT_DIR, exist_ok=True)


def run_model_training(model_type: str, epochs: int, batch_size: int, lr: float) -> None:
    print("\n" + "=" * 80)
    print(f"  BẮT ĐẦU HUẤN LUYỆN EN v4: {model_type.upper()} (epochs={epochs}, bs={batch_size}, lr={lr})")
    print("=" * 80)
    cmd = [
        sys.executable,
        "train_en_v4.py",
        "--model_type", model_type,
        "--data_dir", "data",
        "--train_file", TRAIN_CSV,
        "--val_ext_file", VAL_EXT_CSV,
        "--test_file", TEST_CSV,
        "--output_dir", OUTPUT_DIR,
        "--epochs", str(epochs),
        "--batch_size", str(batch_size),
        "--gradient_accumulation_steps", "1",
        "--max_length", "512",
        "--lr", str(lr),
        "--weight_decay", "0.01",
        "--warmup_ratio", "0.1",
        "--label_smoothing", "0.05",
        "--max_grad_norm", "1.0",
        "--seed", "42",
        "--fp16",
    ]
    if TOEFL_CSV:
        cmd.extend(["--toefl_file", TOEFL_CSV])

    res = subprocess.run(cmd)
    if res.returncode != 0:
        print(f"[!] Huấn luyện {model_type.upper()} thất bại (exit code={res.returncode})")
        sys.exit(res.returncode)


# 3. Huấn luyện tuần tự BERT -> giải phóng sạch VRAM -> RoBERTa
run_model_training(model_type="bert", epochs=3, batch_size=16, lr=2e-5)

print("\n[*] Đang giải phóng bộ nhớ & VRAM giữa BERT và RoBERTa...")
clear_gpu_memory()

run_model_training(model_type="roberta", epochs=3, batch_size=16, lr=1.5e-5)
clear_gpu_memory()

# 4. Kiểm tra danh sách tạo phẩm đầu ra tại /kaggle/working/
expected_files = [
    "bert_best.pt",
    "bert_temperature.json",
    "training_log_bert.csv",
    "bert_v4_test_results.json",
    "roberta_best.pt",
    "roberta_temperature.json",
    "training_log_roberta.csv",
    "roberta_v4_test_results.json",
]
print("\n" + "=" * 80)
print("  HOÀN TẤT EN v4 PART 1 — KIỂM TRA TẠO PHẨM TẠI /kaggle/working/")
print("=" * 80)
missing = []
for fn in expected_files:
    fpath = os.path.join(OUTPUT_DIR, fn)
    if os.path.exists(fpath):
        size_mb = os.path.getsize(fpath) / (1024 ** 2)
        print(f"  [v] {fn:<32} ({size_mb:.2f} MB)")
    else:
        print(f"  [X] THIẾU: {fn}")
        missing.append(fn)

if missing:
    sys.exit(1)
