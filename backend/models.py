"""
Module định nghĩa kiến trúc các mô hình phân loại văn bản dựa trên Pre-trained Language Models (PLMs).
Phục vụ Đồ án Chuyên ngành (Chủ đề 6): Phát hiện văn bản do LLM sinh sử dụng mô hình kết hợp (Ensemble PLMs).

Bao gồm:
1. BERTTextClassifier: Mô hình dựa trên bert-base-uncased (Tối ưu cho văn bản ngắn).
2. RoBERTATextClassifier: Mô hình dựa trên roberta-base (Tối ưu cho ngữ pháp & văn phong).
3. LongformerTextClassifier: Mô hình dựa trên allenai/longformer-base-4096 (Tối ưu cho bài báo dài).
4. PhoBERTTextClassifier: Mô hình dựa trên vinai/phobert-base-v2 (Tiếng Việt tách từ PyVi, 256 tokens).
5. XLMRoBERTaTextClassifier: Mô hình dựa trên xlm-roberta-base (Tiếng Việt SentencePiece đa ngữ, 512 tokens).
6. build_model(): Factory function khởi tạo mô hình theo định danh chuẩn hóa.
"""

import sys
from typing import Optional

# Đảm bảo UTF-8 trên Windows console
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import torch
import torch.nn as nn
from transformers import AutoModel, AutoConfig


def _find_local_hf_snapshot(pretrained_name: str) -> Optional[str]:
    """Tìm snapshot cục bộ trong ~/.cache/huggingface/hub khi repo chuyển sang gated/offline."""
    import os
    from pathlib import Path

    if os.path.isdir(pretrained_name):
        return pretrained_name
    if "/" not in pretrained_name:
        return None
    hub_dir = Path.home() / ".cache" / "huggingface" / "hub" / f"models--{pretrained_name.replace('/', '--')}" / "snapshots"
    if not hub_dir.is_dir():
        return None
    for snap in sorted(hub_dir.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if (snap / "config.json").is_file():
            return str(snap)
    return None


def _load_hf_config_and_backbone(pretrained_name: str, init_pretrained: bool = True):
    """
    Nạp AutoConfig & AutoModel ưu tiên cache cục bộ (offline-ready, tăng tốc khởi động):
    - Khi `init_pretrained=False` (dùng khi suy luận nạp thẳng checkpoint `*_best.pt`):
      chỉ khởi tạo kiến trúc từ config mà không đọc thừa trọng số gốc từ HuggingFace Hub.
    """
    resolved = pretrained_name
    try:
        config = AutoConfig.from_pretrained(resolved, local_files_only=True)
    except Exception:
        snap = _find_local_hf_snapshot(pretrained_name)
        if snap is not None:
            resolved = snap
            config = AutoConfig.from_pretrained(resolved, local_files_only=True)
        else:
            config = AutoConfig.from_pretrained(resolved)

    if not init_pretrained:
        backbone = AutoModel.from_config(config)
        return config, backbone

    try:
        backbone = AutoModel.from_pretrained(resolved, config=config, local_files_only=True)
    except Exception:
        backbone = AutoModel.from_pretrained(resolved, config=config)
    return config, backbone


class BERTTextClassifier(nn.Module):
    """
    Mô hình phát hiện văn bản do AI sinh dựa trên BERT (bert-base-uncased).
    Kiến trúc: BERT Backbone -> Dropout -> Linear Classification Head (Logit nhị phân).
    """

    def __init__(
        self,
        pretrained_name: str = "bert-base-uncased",
        dropout_rate: float = 0.3,
        freeze_backbone: bool = False,
        init_pretrained: bool = True,
    ):
        super().__init__()
        self.pretrained_name = pretrained_name
        self.config, self.bert = _load_hf_config_and_backbone(pretrained_name, init_pretrained=init_pretrained)

        if freeze_backbone:
            for param in self.bert.parameters():
                param.requires_grad = False

        self.dropout = nn.Dropout(dropout_rate)
        self.classifier = nn.Linear(self.config.hidden_size, 1)

        # Khởi tạo trọng số cho tầng phân loại theo chuẩn Xavier
        nn.init.xavier_normal_(self.classifier.weight)
        nn.init.zeros_(self.classifier.bias)

    def forward(
        self,
        input_ids: torch.Tensor,
        attention_mask: Optional[torch.Tensor] = None,
        token_type_ids: Optional[torch.Tensor] = None,
        **kwargs,
    ) -> torch.Tensor:
        """
        Forward pass của BERT.
        :param input_ids: Tensor tensor (batch_size, seq_len)
        :param attention_mask: Tensor (batch_size, seq_len)
        :param token_type_ids: Tensor (batch_size, seq_len) đặc thù của BERT
        :return: logits dạng raw tensor shape (batch_size,) cho BCEWithLogitsLoss
        """
        outputs = self.bert(
            input_ids=input_ids,
            attention_mask=attention_mask,
            token_type_ids=token_type_ids,
        )

        # Trích xuất biểu diễn của token đầu tiên [CLS]
        cls_output = outputs.last_hidden_state[:, 0, :]  # Shape: (batch_size, hidden_size)
        pooled = self.dropout(cls_output)
        logits = self.classifier(pooled).squeeze(-1)      # Shape: (batch_size,)
        return logits


class RoBERTATextClassifier(nn.Module):
    """
    Mô hình phát hiện văn bản do AI sinh dựa trên RoBERTa (roberta-base).
    Lưu ý: RoBERTa không sử dụng token_type_ids.
    """

    def __init__(
        self,
        pretrained_name: str = "roberta-base",
        dropout_rate: float = 0.3,
        freeze_backbone: bool = False,
        init_pretrained: bool = True,
    ):
        super().__init__()
        self.pretrained_name = pretrained_name
        self.config, self.roberta = _load_hf_config_and_backbone(pretrained_name, init_pretrained=init_pretrained)

        if freeze_backbone:
            for param in self.roberta.parameters():
                param.requires_grad = False

        self.dropout = nn.Dropout(dropout_rate)
        self.classifier = nn.Linear(self.config.hidden_size, 1)

        nn.init.xavier_normal_(self.classifier.weight)
        nn.init.zeros_(self.classifier.bias)

    def forward(
        self,
        input_ids: torch.Tensor,
        attention_mask: Optional[torch.Tensor] = None,
        **kwargs,
    ) -> torch.Tensor:
        outputs = self.roberta(
            input_ids=input_ids,
            attention_mask=attention_mask,
        )
        cls_output = outputs.last_hidden_state[:, 0, :]  # Token <s>
        pooled = self.dropout(cls_output)
        logits = self.classifier(pooled).squeeze(-1)
        return logits


class LongformerTextClassifier(nn.Module):
    """
    Mô hình phát hiện văn bản do AI sinh dựa trên Longformer (allenai/longformer-base-4096).
    Đặc thù: Hỗ trợ văn bản dài tới 4096 tokens với cơ chế Sliding Window Attention.
    """

    def __init__(
        self,
        pretrained_name: str = "allenai/longformer-base-4096",
        dropout_rate: float = 0.3,
        freeze_backbone: bool = False,
        init_pretrained: bool = True,
    ):
        super().__init__()
        self.pretrained_name = pretrained_name
        self.config, self.longformer = _load_hf_config_and_backbone(pretrained_name, init_pretrained=init_pretrained)

        if freeze_backbone:
            for param in self.longformer.parameters():
                param.requires_grad = False

        self.dropout = nn.Dropout(dropout_rate)
        self.classifier = nn.Linear(self.config.hidden_size, 1)

        nn.init.xavier_normal_(self.classifier.weight)
        nn.init.zeros_(self.classifier.bias)

    def forward(
        self,
        input_ids: torch.Tensor,
        attention_mask: Optional[torch.Tensor] = None,
        global_attention_mask: Optional[torch.Tensor] = None,
        **kwargs,
    ) -> torch.Tensor:
        # Nếu chưa cung cấp global_attention_mask, mặc định gán global attention cho token đầu tiên <s>
        if global_attention_mask is None and input_ids is not None:
            global_attention_mask = torch.zeros_like(input_ids)
            global_attention_mask[:, 0] = 1

        outputs = self.longformer(
            input_ids=input_ids,
            attention_mask=attention_mask,
            global_attention_mask=global_attention_mask,
        )
        cls_output = outputs.last_hidden_state[:, 0, :]
        pooled = self.dropout(cls_output)
        logits = self.classifier(pooled).squeeze(-1)
        return logits


class PhoBERTTextClassifier(nn.Module):
    """
    Mô hình phát hiện văn bản do AI sinh cho Tiếng Việt dựa trên PhoBERT (vinai/phobert-base-v2).
    Kiến trúc: PhoBERT Backbone -> Dropout -> Linear Classification Head (Logit nhị phân).
    """

    def __init__(
        self,
        pretrained_name: str = "vinai/phobert-base-v2",
        dropout_rate: float = 0.3,
        freeze_backbone: bool = False,
        init_pretrained: bool = True,
    ):
        super().__init__()
        self.pretrained_name = pretrained_name
        self.config, self.phobert = _load_hf_config_and_backbone(pretrained_name, init_pretrained=init_pretrained)

        if freeze_backbone:
            for param in self.phobert.parameters():
                param.requires_grad = False

        self.dropout = nn.Dropout(dropout_rate)
        self.classifier = nn.Linear(self.config.hidden_size, 1)

        nn.init.xavier_normal_(self.classifier.weight)
        nn.init.zeros_(self.classifier.bias)

    def forward(
        self,
        input_ids: torch.Tensor,
        attention_mask: Optional[torch.Tensor] = None,
        **kwargs,
    ) -> torch.Tensor:
        outputs = self.phobert(input_ids=input_ids, attention_mask=attention_mask)
        sequence_output = outputs[0]
        cls_token = sequence_output[:, 0, :]
        cls_token = self.dropout(cls_token)
        logits = self.classifier(cls_token)
        return logits.squeeze(-1)


class XLMRoBERTaTextClassifier(nn.Module):
    """
    Mô hình phát hiện văn bản do AI sinh dựa trên XLM-RoBERTa (xlm-roberta-base).
    Đặc thù: Sử dụng SentencePiece trực tiếp (không cần tách từ PyVi), hỗ trợ ngữ cảnh 512 tokens
    nhằm bổ trợ cấu trúc văn xuôi/học thuật dài cho PhoBERT trong VI Dual-PLM Ensemble v4.
    """

    def __init__(
        self,
        pretrained_name: str = "xlm-roberta-base",
        dropout_rate: float = 0.3,
        freeze_backbone: bool = False,
        init_pretrained: bool = True,
    ):
        super().__init__()
        self.pretrained_name = pretrained_name
        self.config, self.xlmr = _load_hf_config_and_backbone(pretrained_name, init_pretrained=init_pretrained)

        if freeze_backbone:
            for param in self.xlmr.parameters():
                param.requires_grad = False

        self.norm = nn.LayerNorm(self.config.hidden_size)
        self.dropout = nn.Dropout(dropout_rate)
        self.classifier = nn.Linear(self.config.hidden_size, 1)

        nn.init.xavier_normal_(self.classifier.weight)
        nn.init.zeros_(self.classifier.bias)

    def forward(
        self,
        input_ids: torch.Tensor,
        attention_mask: Optional[torch.Tensor] = None,
        **kwargs,
    ) -> torch.Tensor:
        outputs = self.xlmr(
            input_ids=input_ids,
            attention_mask=attention_mask,
        )
        hidden = outputs.last_hidden_state
        if attention_mask is not None:
            mask_f = attention_mask.unsqueeze(-1).to(hidden.dtype)
            pooled = (hidden * mask_f).sum(dim=1) / mask_f.sum(dim=1).clamp(min=1e-6)
        else:
            pooled = hidden.mean(dim=1)
        pooled = self.dropout(self.norm(pooled))
        logits = self.classifier(pooled).squeeze(-1)     # Shape: (batch_size,)
        return logits


def build_model(
    model_type: str = "bert",
    pretrained_name: Optional[str] = None,
    dropout_rate: float = 0.3,
    freeze_backbone: bool = False,
    init_pretrained: bool = True,
) -> nn.Module:
    """
    Factory function khởi tạo mô hình chuẩn hóa cho Ensemble Pipeline.
    :param model_type: 'bert', 'roberta', 'longformer', 'phobert', hoặc 'xlmr' ('xlm-roberta', 'xlm-roberta-base')
    :param pretrained_name: Tên checkpoint Hugging Face (nếu None sẽ lấy mặc định)
    :param dropout_rate: Tỷ lệ Dropout cho head phân loại
    :param freeze_backbone: Có đóng băng tầng backbone hay không
    :param init_pretrained: True khi train từ pretrained HF, False khi nạp trực tiếp state_dict đã fine-tune
    :return: Thực thể nn.Module tương ứng
    """
    model_type = model_type.lower().strip()
    if model_type == "bert":
        name = pretrained_name or "bert-base-uncased"
        return BERTTextClassifier(pretrained_name=name, dropout_rate=dropout_rate, freeze_backbone=freeze_backbone, init_pretrained=init_pretrained)
    elif model_type == "roberta":
        name = pretrained_name or "roberta-base"
        return RoBERTATextClassifier(pretrained_name=name, dropout_rate=dropout_rate, freeze_backbone=freeze_backbone, init_pretrained=init_pretrained)
    elif model_type == "longformer":
        name = pretrained_name or "allenai/longformer-base-4096"
        return LongformerTextClassifier(pretrained_name=name, dropout_rate=dropout_rate, freeze_backbone=freeze_backbone, init_pretrained=init_pretrained)
    elif model_type in ["phobert", "phobert-base", "phobert-base-v2"]:
        name = pretrained_name or "vinai/phobert-base-v2"
        return PhoBERTTextClassifier(pretrained_name=name, dropout_rate=dropout_rate, freeze_backbone=freeze_backbone, init_pretrained=init_pretrained)
    elif model_type in ["xlmr", "xlm-roberta", "xlm-roberta-base"]:
        name = pretrained_name or "xlm-roberta-base"
        return XLMRoBERTaTextClassifier(pretrained_name=name, dropout_rate=dropout_rate, freeze_backbone=freeze_backbone, init_pretrained=init_pretrained)
    else:
        raise ValueError(f"Loại mô hình '{model_type}' không được hỗ trợ. Chọn trong: ['bert', 'roberta', 'longformer', 'phobert', 'xlmr']")


if __name__ == "__main__":
    print("=" * 70)
    print("  KIỂM THỬ KHỞI TẠO KIẾN TRÚC MÔ HÌNH (MODELS.PY)")
    print("=" * 70)

    # 1. Khởi tạo mô hình BERT
    print("\n[*] Đang khởi tạo BERTTextClassifier...")
    bert_model = build_model(model_type="bert", dropout_rate=0.3)
    num_params = sum(p.numel() for p in bert_model.parameters())
    num_trainable = sum(p.numel() for p in bert_model.parameters() if p.requires_grad)
    print(f"  [v] Khởi tạo thành công!")
    print(f"  - Tổng số tham số        : {num_params:,}")
    print(f"  - Tham số có thể train   : {num_trainable:,}")

    # 2. Dummy forward test
    batch_size, seq_len = 2, 16
    dummy_input_ids = torch.randint(0, 1000, (batch_size, seq_len))
    dummy_attention_mask = torch.ones((batch_size, seq_len), dtype=torch.long)
    dummy_token_types = torch.zeros((batch_size, seq_len), dtype=torch.long)

    with torch.no_grad():
        out = bert_model(
            input_ids=dummy_input_ids,
            attention_mask=dummy_attention_mask,
            token_type_ids=dummy_token_types,
        )

    print(f"\n[*] Kiểm tra Dummy Forward Pass:")
    print(f"  - Input Shape : {dummy_input_ids.shape}")
    print(f"  - Output Shape: {out.shape} (Kỳ vọng: ({batch_size},))")
    print(f"  - Output Value: {out.tolist()}")
    assert out.shape == (batch_size,), f"Lỗi shape đầu ra: {out.shape} khác ({batch_size},)"
    print("  [v] Forward pass chính xác 100%!")
    print("=" * 70)

