"""
Module Phân Tích Pháp Y Văn Bản, Chống Qua Mặt AI & Giải Thích Ngôn Ngữ Học (Text Forensics & XAI)
Đồ án Chuyên ngành Kỹ thuật Phần mềm (Chủ đề 6): VeriText AI

Gồm 4 thành phần cốt lõi phục vụ Giảng viên & Nhà trường:
1. Anti-Bypass Detector (`detect_bypass_attempts`):
   - Phát hiện ký tự tàng hình (Zero-Width Space, Soft Hyphen, BOM, Word Joiner, Bidi controls).
   - Phát hiện tấn công ký tự đồng hình (Cyrillic / Greek Homoglyph spoofing giả dạng Latin).
   - Phát hiện khoảng trắng Unicode bất thường / chèn ký tự giãn cách phá tokenizer.
   - Tự động trả về `sanitized_text` sạch để lõi AI chấm điểm chính xác không bị đánh lừa.
2. Smart Academic Filter (`apply_academic_filters`):
   - Tùy chọn bỏ qua trích dẫn nguyên văn trong ngoặc kép dài (>= 8 từ).
   - Tùy chọn tự động cắt phần Tài liệu tham khảo / References ở cuối bài tiểu luận.
3. Explainable AI - Linguistic XAI (`analyze_linguistic_xai`):
   - Burstiness Score (0-100): Đo độ biến thiên độ dài & nhịp điệu câu (CV = std / mean).
   - Lexical Diversity (MATTR & TTR, 0-100): Đo độ phong phú từ vựng độc lập với độ dài bài.
   - Perplexity Proxy / Predictability Index (0-100): Kết hợp entropy phân bố từ, lặp đầu câu và mật độ cụm sáo rỗng.
   - AI Cliché Detector (Song ngữ EN + VI): Bắt các cụm từ khuôn mẫu đặc trưng của ChatGPT/Gemini.
4. Multi-Tier Authorship Classification (`classify_authorship_tier`):
   - Phân loại 4 cấp độ thực tế thay vì chỉ 0/1: Tự viết / AI hỗ trợ biên tập / Văn bản lai / AI toàn phần.
"""

import difflib
import math
import re
import unicodedata
from collections import Counter
from typing import Dict, Any, List, Optional, Tuple


# ==============================================================================
# 1. CẤU HÌNH THỂ LOẠI VĂN BẢN & NGƯỠNG KIỂM TRA AI (SINGLE SOURCE OF TRUTH)
# ==============================================================================

DETECTION_PRESETS: List[Dict[str, Any]] = [
    {
        "key": "strict",
        "threshold": 0.30,
        "short_label": "Nghiên cứu khoa học",
        "label": "Nghiên cứu khoa học / Bài báo (30%)",
        "strictness": "Nghiêm ngặt",
        "description": "Siết chặt dấu hiệu AI cho bài báo khoa học, nghiên cứu công bố và báo cáo thực nghiệm.",
        "recommended_filter_quotes": False,
        "recommended_filter_references": True,
    },
    {
        "key": "thesis",
        "threshold": 0.35,
        "short_label": "Khóa luận / Luận văn",
        "label": "Khóa luận / Luận văn tốt nghiệp (35%)",
        "strictness": "Chặt cao",
        "description": "Phù hợp khóa luận, đồ án tốt nghiệp và luận văn cần độ nguyên bản cao.",
        "recommended_filter_quotes": False,
        "recommended_filter_references": True,
    },
    {
        "key": "academic_essay",
        "threshold": 0.40,
        "short_label": "Bài luận học thuật",
        "label": "Bài luận / Nghị luận / Essay (40%)",
        "strictness": "Chặt",
        "description": "Phù hợp bài luận nghị luận, Essay tiếng Anh (IELTS/TOEFL) và bài phân tích chuyên sâu.",
        "recommended_filter_quotes": False,
        "recommended_filter_references": True,
    },
    {
        "key": "balanced",
        "threshold": 0.50,
        "short_label": "Tiểu luận / Tổng quát",
        "label": "Tiểu luận / Báo cáo tổng quát (50%)",
        "strictness": "Cân bằng",
        "description": "Mặc định cân bằng giữa độ nhạy phát hiện văn AI và tỷ lệ chống báo oan.",
        "recommended_filter_quotes": False,
        "recommended_filter_references": True,
    },
    {
        "key": "journalism",
        "threshold": 0.55,
        "short_label": "Báo chí / Truyền thông",
        "label": "Báo chí / Tin tức / Truyền thông (55%)",
        "strictness": "Trung bình",
        "description": "Phù hợp bài báo, bản tin, phóng sự và nội dung PR có nhiều câu trích dẫn phát ngôn.",
        "recommended_filter_quotes": True,
        "recommended_filter_references": False,
    },
    {
        "key": "formal_doc",
        "threshold": 0.60,
        "short_label": "Pháp luật / Kỹ thuật",
        "label": "Hành chính / Pháp luật / Kỹ thuật (60%)",
        "strictness": "Nới nhẹ",
        "description": "Nới ngưỡng cho văn bản pháp lý, quy định, hợp đồng và đặc tả kỹ thuật dùng cấu trúc chuẩn mực.",
        "recommended_filter_quotes": True,
        "recommended_filter_references": True,
    },
    {
        "key": "literature",
        "threshold": 0.65,
        "short_label": "Bài văn / Văn học",
        "label": "Bài văn / Văn học / Sáng tác (65%)",
        "strictness": "Nới rộng",
        "description": "Phù hợp bài làm văn, truyện ngắn, tản văn, cảm thụ văn học — tránh báo nhầm nhịp điệu biểu cảm.",
        "recommended_filter_quotes": True,
        "recommended_filter_references": False,
    },
    {
        "key": "lenient",
        "threshold": 0.70,
        "short_label": "Blog / Tham khảo",
        "label": "Blog / Nội dung số / Tham khảo (70%)",
        "strictness": "Nới lỏng",
        "description": "Phù hợp blog, mạng xã hội, dàn ý hoặc bản nháp — chỉ cảnh báo khi dấu hiệu AI rất rõ ràng.",
        "recommended_filter_quotes": False,
        "recommended_filter_references": False,
    },
]

DETECTION_PRESETS_MAP: Dict[str, Dict[str, Any]] = {p["key"]: p for p in DETECTION_PRESETS}

# Duy trì tương thích ngược 100% cho toàn bộ caller đang đọc STRICTNESS_PRESETS[key] -> (threshold, label)
STRICTNESS_PRESETS: Dict[str, Tuple[float, str]] = {
    p["key"]: (float(p["threshold"]), str(p["label"])) for p in DETECTION_PRESETS
}

# Các ký tự tàng hình / điều khiển thường dùng để phá tokenizer
ZERO_WIDTH_CHARS = {
    "\u200b": "Zero-Width Space (ZWSP)",
    "\u200c": "Zero-Width Non-Joiner (ZWNJ)",
    "\u200d": "Zero-Width Joiner (ZWJ)",
    "\u2060": "Word Joiner",
    "\ufeff": "Zero-Width No-Break Space (BOM)",
    "\u00ad": "Soft Hyphen",
    "\u180e": "Mongolian Vowel Separator",
    "\u200e": "Left-to-Right Mark",
    "\u200f": "Right-to-Left Mark",
    "\u202a": "Left-to-Right Embedding",
    "\u202b": "Right-to-Left Embedding",
    "\u202c": "Pop Directional Formatting",
    "\u202d": "Left-to-Right Override",
    "\u202e": "Right-to-Left Override",
    "\u034f": "Combining Grapheme Joiner",
}

# Bảng ánh xạ ký tự đồng hình (Cyrillic & Greek -> Latin tương ứng)
HOMOGLYPH_MAP = {
    # Cyrillic lowercase
    "\u0430": "a",  # а
    "\u0435": "e",  # е
    "\u043e": "o",  # о
    "\u0440": "p",  # р
    "\u0441": "c",  # с
    "\u0443": "y",  # у
    "\u0445": "x",  # х
    "\u0456": "i",  # і
    "\u0458": "j",  # ј
    "\u0455": "s",  # ѕ
    "\u04bb": "h",  # һ
    "\u043a": "k",  # к
    "\u043c": "m",  # м
    "\u043d": "h",  # н
    "\u0442": "t",  # т
    "\u0432": "b",  # в
    # Cyrillic uppercase
    "\u0410": "A",  # А
    "\u0412": "B",  # В
    "\u0415": "E",  # Е
    "\u041a": "K",  # К
    "\u041c": "M",  # М
    "\u041d": "H",  # Н
    "\u041e": "O",  # О
    "\u0420": "P",  # Р
    "\u0421": "C",  # С
    "\u0422": "T",  # Т
    "\u0425": "X",  # Х
    "\u0406": "I",  # І
    "\u0405": "S",  # Ѕ
    "\u0408": "J",  # Ј
    # Greek lookalikes
    "\u03b1": "a",  # α
    "\u03bf": "o",  # ο
    "\u03c1": "p",  # ρ
    "\u03bd": "v",  # ν
    "\u0391": "A",  # Α
    "\u0392": "B",  # Β
    "\u0395": "E",  # Ε
    "\u0397": "H",  # Η
    "\u0399": "I",  # Ι
    "\u039a": "K",  # Κ
    "\u039c": "M",  # Μ
    "\u039d": "N",  # Ν
    "\u039f": "O",  # Ο
    "\u03a1": "P",  # Ρ
    "\u03a4": "T",  # Τ
    "\u03a7": "X",  # Χ
}

# Các khoảng trắng Unicode bất thường dùng để lách bộ tách từ
WEIRD_SPACES = {
    "\u00a0",  # NBSP
    "\u2000", "\u2001", "\u2002", "\u2003", "\u2004",
    "\u2005", "\u2006", "\u2007", "\u2008", "\u2009", "\u200a",
    "\u202f", "\u205f", "\u3000",
}

# Cụm từ sáo rỗng / dấu hiệu khuôn mẫu LLM đặc trưng (Tiếng Việt & Tiếng Anh)
AI_CLICHES_VI = [
    "đóng vai trò then chốt",
    "đóng vai trò quan trọng",
    "không thể phủ nhận",
    "trong bối cảnh hiện nay",
    "trong thời đại công nghệ",
    "bên cạnh đó",
    "hơn nữa",
    "mặt khác",
    "tóm lại",
    "nhìn chung",
    "chính vì vậy",
    "từ đó có thể thấy",
    "có thể thấy rằng",
    "vô cùng cấp thiết",
    "bước chuyển biến to lớn",
    "mang lại nhiều lợi ích",
    "đặt ra nhiều thách thức",
    "một cách ấn tượng",
    "một cách toàn diện",
    "hướng đi vô cùng",
    "nâng cao chất lượng",
    "tối ưu hóa hiệu suất",
    "góp phần không nhỏ",
    "đáng chú ý là",
    "tuy nhiên, sự xuất hiện",
    "cân bằng giữa",
]

AI_CLICHES_EN = [
    "delve into",
    "it is crucial to note",
    "it is important to note",
    "paramount importance",
    "play a pivotal role",
    "plays a crucial role",
    "in conclusion",
    "furthermore",
    "moreover",
    "consequently",
    "in today's digital age",
    "rapidly evolving landscape",
    "multifaceted",
    "testament to",
    "underscores the importance",
    "ever-evolving",
    "foster innovation",
    "holistic approach",
    "harness the power",
    "unprecedented",
    "rich tapestry",
    "navigate the complexities",
    "shed light on",
    "pave the way for",
    "realm of",
    "noteworthy that",
]


def normalize_preset(preset: Optional[str], default: str = "balanced") -> str:
    """Chuẩn hóa mã thể loại kiểm tra AI; trả về default nếu mã không hợp lệ."""
    if preset:
        key = str(preset).strip().lower()
        if key in DETECTION_PRESETS_MAP:
            return key
    return default if default in DETECTION_PRESETS_MAP else "balanced"


def get_preset_threshold(preset: Optional[str], default: float = 0.50) -> float:
    """Lấy ngưỡng phát hiện AI ứng với mã thể loại văn bản."""
    if preset:
        key = str(preset).strip().lower()
        if key in DETECTION_PRESETS_MAP:
            return float(DETECTION_PRESETS_MAP[key]["threshold"])
    return float(default)


def get_preset_label(preset: Optional[str]) -> str:
    """Lấy nhãn tiếng Việt đầy đủ cho mã thể loại kiểm tra AI."""
    key = normalize_preset(preset, default="balanced")
    return str(DETECTION_PRESETS_MAP[key]["label"])


def find_preset_by_threshold(threshold: float) -> Optional[str]:
    """Ánh xạ ngược từ giá trị ngưỡng (0.05..0.95) về mã thể loại khớp chính xác (theo bội 1%)."""
    try:
        pct = int(round(float(threshold) * 100))
    except (TypeError, ValueError):
        return None
    for item in DETECTION_PRESETS:
        if int(round(float(item["threshold"]) * 100)) == pct:
            return str(item["key"])
    return None


def list_detection_presets() -> List[Dict[str, Any]]:
    """Trả về danh sách đầy đủ các cấu hình thể loại văn bản kiểm tra AI (bản sao an toàn)."""
    return [dict(item) for item in DETECTION_PRESETS]


SHORT_TEXT_MIN_WORDS = 35

_VI_DIACRITIC_SET = set(
    "àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ"
)
_COMMON_VI_PLAIN_WORDS = {
    "khong", "nhung", "trong", "cua", "cho", "voi", "duoc", "nhieu", "nguoi",
    "nay", "khi", "cac", "mot", "nhu", "the", "con", "hay", "van", "rat",
}
_COMMON_EN_MARKERS = {
    "the", "and", "with", "from", "this", "that", "which", "their", "these",
    "those", "have", "has", "been", "into", "between", "through", "however",
    "therefore", "furthermore", "moreover", "system", "model", "models",
    "framework", "performance", "learning", "architecture", "analysis", "data",
    "language", "training", "evaluation", "feature", "features", "network",
}


def assess_statistical_context(text: str, routed_language: str = "vi") -> Dict[str, Any]:
    """
    Đánh giá bối cảnh thống kê của văn bản đầu vào (sau khi lọc trích dẫn/tham khảo):
    1. Cảnh báo văn bản ngắn (< 35 từ): minh bạch biên độ dao động thống kê cao.
    2. Phát hiện trộn song ngữ Anh - Việt đáng kể (Code-Switching >= 18% mỗi ngôn ngữ):
       chú thích rõ ngôn ngữ chính đã được Router lựa chọn.
    """
    words = [w for w in (text or "").strip().split() if w]
    word_count = len(words)
    is_short = 0 < word_count < SHORT_TEXT_MIN_WORDS
    short_msg = (
        f"Văn bản ngắn ({word_count} từ < {SHORT_TEXT_MIN_WORDS} từ khuyến nghị): "
        "các đặc trưng thống kê (Burstiness, MATTR, độ cong xác suất GPT-2) có biên độ dao động cao, chỉ nên dùng để tham khảo nhanh."
        if is_short
        else ""
    )

    alpha_tokens = re.findall(r"[^\W\d_]{2,}", (text or "").lower(), flags=re.UNICODE)
    vi_hits = 0
    en_hits = 0
    for tok in alpha_tokens:
        if any(ch in _VI_DIACRITIC_SET for ch in tok) or tok in _COMMON_VI_PLAIN_WORDS:
            vi_hits += 1
        elif tok.isascii() and (
            tok in _COMMON_EN_MARKERS
            or (len(tok) >= 5 and tok.endswith(("tion", "ment", "ness", "able", "ible", "ing", "ed", "ly", "ive", "ous")))
        ):
            en_hits += 1

    denom = max(len(alpha_tokens), 1)
    vi_share = vi_hits / denom
    en_share = en_hits / denom
    is_code_switched = (
        word_count >= 12
        and vi_hits >= 3
        and en_hits >= 3
        and vi_share >= 0.16
        and en_share >= 0.16
    )
    route_name = "Tiếng Việt (Hybrid v4 VI)" if str(routed_language).lower() == "vi" else "Tiếng Anh (Hybrid v4 EN)"
    cs_note = (
        f"Phát hiện văn bản pha trộn song ngữ Anh – Việt (~{int(round(vi_share * 100))}% dấu hiệu Việt / "
        f"~{int(round(en_share * 100))}% thuật ngữ Anh). Hệ thống đã định tuyến theo mạch ngôn ngữ chính: {route_name}."
        if is_code_switched
        else ""
    )

    return {
        "word_count": word_count,
        "min_recommended_words": SHORT_TEXT_MIN_WORDS,
        "short_text_warning": is_short,
        "short_text_message": short_msg,
        "is_code_switched": is_code_switched,
        "code_switching_note": cs_note,
        "vi_lexical_share_pct": round(vi_share * 100.0, 1),
        "en_lexical_share_pct": round(en_share * 100.0, 1),
    }


def resolve_threshold(threshold: float, strictness_preset: Optional[str] = None) -> Tuple[float, str]:
    """Chuẩn hóa ngưỡng phân loại từ thể loại văn bản kiểm tra AI (nếu có) hoặc giá trị thanh trượt."""
    if strictness_preset:
        key = strictness_preset.strip().lower()
        if key in STRICTNESS_PRESETS:
            return STRICTNESS_PRESETS[key]
    try:
        val = float(threshold)
        if not math.isfinite(val):
            val = 0.5
    except (TypeError, ValueError):
        val = 0.5
    clamped = max(0.05, min(0.95, val))
    return clamped, f"Tùy chỉnh ({int(round(clamped * 100))}%)"


# ==============================================================================
# 2. BỘ PHÁT HIỆN TIỂU XẢO QUA MẶT AI (ANTI-BYPASS DETECTOR)
# ==============================================================================

def detect_bypass_attempts(text: str) -> Dict[str, Any]:
    """
    Quét văn bản đầu vào để phát hiện các kỹ thuật cố tình né máy dò AI:
    - Ký tự tàng hình (Zero-Width / Soft Hyphen / Bidi)
    - Tráo ký tự đồng hình (Cyrillic / Greek Homoglyph)
    - Khoảng trắng Unicode bất thường
    Trả về báo cáo chi tiết kèm `sanitized_text` đã khôi phục về dạng chuẩn.
    """
    if not text:
        return {
            "has_bypass_warning": False,
            "risk_level": "NONE",
            "zero_width_count": 0,
            "homoglyph_count": 0,
            "weird_space_count": 0,
            "total_anomalies": 0,
            "summary": "Không phát hiện dấu hiệu can thiệp kỹ thuật.",
            "flagged_samples": [],
            "sanitized_text": "",
        }

    # Bỏ qua duy nhất 1 ký tự UTF-8 BOM hợp lệ ở vị trí đầu file (index 0) để không báo động nhầm file Notepad
    if text.startswith("\ufeff"):
        text = text[1:]

    zero_width_count = 0
    homoglyph_count = 0
    weird_space_count = 0
    flagged_samples: List[str] = []

    def _is_latin_alpha(c: str) -> bool:
        o = ord(c)
        return (65 <= o <= 90) or (97 <= o <= 122) or (0x00C0 <= o <= 0x024F) or (0x1E00 <= o <= 0x1EFF)

    # Quét từng từ để gom ví dụ cụ thể và phát hiện chính xác vị trí homoglyph thực sự
    sanitized_parts: List[str] = []
    for part in _TOKEN_OR_WS_RE.findall(text):
        if part.isspace():
            for ch in part:
                if ch in ZERO_WIDTH_CHARS:
                    zero_width_count += 1
                elif ch in WEIRD_SPACES:
                    weird_space_count += 1
                    sanitized_parts.append(" ")
                else:
                    sanitized_parts.append(ch)
            continue

        tok_has_latin = any(_is_latin_alpha(ch) for ch in part)
        tok_zw = False
        tok_hg = False
        clean_chars: List[str] = []
        for ch in part:
            if ch in ZERO_WIDTH_CHARS:
                zero_width_count += 1
                tok_zw = True
                continue
            if ch in WEIRD_SPACES:
                weird_space_count += 1
                clean_chars.append(" ")
                continue
            if ch in HOMOGLYPH_MAP:
                # Nếu là chữ Hy Lạp đứng độc lập không trộn cùng chữ Latin -> giữ nguyên ký hiệu toán học
                if ch in _GREEK_MATH_CHARS and not tok_has_latin:
                    clean_chars.append(ch)
                    continue
                homoglyph_count += 1
                tok_hg = True
                clean_chars.append(HOMOGLYPH_MAP[ch])
                continue
            clean_chars.append(ch)

        clean_tok = "".join(clean_chars)
        sanitized_parts.append(clean_tok)
        if (tok_zw or tok_hg) and len(flagged_samples) < 8:
            tag = []
            if tok_zw:
                tag.append("ký tự ẩn")
            if tok_hg:
                tag.append("Cyrillic/Greek giả Latin")
            flagged_samples.append(f"\"{clean_tok}\" ({' + '.join(tag)})")

    sanitized_text = unicodedata.normalize("NFC", "".join(sanitized_parts))
    # Gom khoảng trắng thừa liên tiếp nhưng giữ ngắt đoạn \n
    sanitized_text = _COLLAPSE_HSPACE_RE.sub(" ", sanitized_text).strip()

    # Chỉ coi weird_space là bất thường nếu xuất hiện dày (>= 5 lần) hoặc đi kèm zw/homoglyph
    significant_weird_space = weird_space_count if (weird_space_count >= 5 or zero_width_count > 0 or homoglyph_count > 0) else 0
    total_anomalies = zero_width_count + homoglyph_count + significant_weird_space
    has_warning = (zero_width_count >= 1) or (homoglyph_count >= 1) or (weird_space_count >= 8)

    if not has_warning:
        risk_level = "NONE"
        summary = "Văn bản sạch, không phát hiện dấu hiệu chèn ký tự ẩn hoặc giả mạo bảng chữ cái."
    else:
        if total_anomalies >= 10 or (zero_width_count >= 3 and homoglyph_count >= 2):
            risk_level = "HIGH"
        elif total_anomalies >= 3:
            risk_level = "MEDIUM"
        else:
            risk_level = "LOW"

        parts = []
        if zero_width_count > 0:
            parts.append(f"{zero_width_count} ký tự tàng hình (Zero-Width)")
        if homoglyph_count > 0:
            parts.append(f"{homoglyph_count} ký tự đồng hình Cyrillic/Hy Lạp giả Latin")
        if significant_weird_space > 0:
            parts.append(f"{significant_weird_space} khoảng trắng Unicode bất thường")

        summary = (
            f"CẢNH BÁO LÁCH LUẬT: Phát hiện {', '.join(parts)}. "
            "Hệ thống đã tự động làm sạch và khôi phục văn bản gốc trước khi chấm điểm."
        )

    return {
        "has_bypass_warning": has_warning,
        "risk_level": risk_level,
        "zero_width_count": zero_width_count,
        "homoglyph_count": homoglyph_count,
        "weird_space_count": weird_space_count,
        "total_anomalies": total_anomalies,
        "summary": summary,
        "flagged_samples": flagged_samples,
        "sanitized_text": sanitized_text,
    }


# ==============================================================================
# 3. BỘ LỌC HỌC THUẬT THÔNG MINH (SMART ACADEMIC FILTERS)
# ==============================================================================

REFERENCE_HEADING_PATTERN = re.compile(
    r"(?im)^\s*(?:\d+\.?\s*)?(?:tài\s+liệu\s+tham\s+khảo|danh\s+mục\s+tài\s+liệu\s+tham\s+khảo|references|bibliography|works\s+cited)\s*:?\s*$"
)

LONG_QUOTE_PATTERN = re.compile(r'"([^"\n]{35,})"|“([^”\n]{35,})”|«([^»\n]{35,})»')
_GREEK_MATH_CHARS = frozenset(ch for ch in HOMOGLYPH_MAP if 0x0370 <= ord(ch) <= 0x03FF)
_TOKEN_OR_WS_RE = re.compile(r"\S+|\s+")
_COLLAPSE_HSPACE_RE = re.compile(r"[ \t]{2,}")
_NEWLINE_SPLIT_RE = re.compile(r"\n+")
_NUM_PREFIX_RE = re.compile(r"^(\d{1,2}\.)\s+(.*)$")
_SENT_END_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+")
_LEADING_NONWORD_RE = re.compile(r"^\W+")
_WORD_TOKEN_RE = re.compile(r"[^\W_]+", flags=re.UNICODE)


def split_sentences_smart(text: str) -> List[str]:
    """Tách câu theo dấu ngắt dòng và dấu kết thúc câu, giữ nguyên tiền tố đánh số đầu mục (vd: '1. Mở đầu')."""
    sentences: List[str] = []
    for line in _NEWLINE_SPLIT_RE.split(text.strip()):
        line = line.strip()
        if not line:
            continue
        m_prefix = _NUM_PREFIX_RE.match(line)
        if m_prefix:
            prefix, rest = m_prefix.group(1), m_prefix.group(2)
            parts = [p.strip() for p in _SENT_END_SPLIT_RE.split(rest) if p.strip()]
            if parts:
                parts[0] = f"{prefix} {parts[0]}"
        else:
            parts = [p.strip() for p in _SENT_END_SPLIT_RE.split(line) if p.strip()]
        sentences.extend(parts)
    return sentences


def apply_academic_filters(
    text: str,
    filter_quotes: bool = False,
    filter_references: bool = False,
) -> Dict[str, Any]:
    """
    Loại bỏ các thành phần học thuật dễ gây chấm oan (trích dẫn nguyên văn & danh mục tài liệu tham khảo).
    Nếu sau khi lọc văn bản còn quá ngắn (< 5 từ), tự động giữ lại bản gốc để không làm hỏng suy luận.
    """
    original_words = len(text.split())
    working = text
    quotes_removed = 0
    references_stripped = False

    if filter_references and working:
        matches = list(REFERENCE_HEADING_PATTERN.finditer(working))
        if matches:
            # Lấy mục Tài liệu tham khảo cuối cùng nếu nằm sau ít nhất 30% độ dài văn bản
            last_match = matches[-1]
            if last_match.start() >= int(len(working) * 0.30):
                working = working[:last_match.start()].strip()
                references_stripped = True

    if filter_quotes and working:
        def _replace_long_quote(match: re.Match) -> str:
            nonlocal quotes_removed
            inner = (match.group(1) or match.group(2) or match.group(3) or "").strip()
            if len(inner.split()) >= 8:
                quotes_removed += 1
                return " "
            return match.group(0)

        working = LONG_QUOTE_PATTERN.sub(_replace_long_quote, working)
        working = re.sub(r"[ \t]{2,}", " ", working).strip()

    filtered_words = len(working.split())
    fallback_used = False
    if filtered_words < 5 and original_words >= 5:
        working = text
        filtered_words = original_words
        fallback_used = True

    applied_notes = []
    if references_stripped and not fallback_used:
        applied_notes.append("đã bỏ mục Tài liệu tham khảo")
    if quotes_removed > 0 and not fallback_used:
        applied_notes.append(f"đã loại trừ {quotes_removed} đoạn trích dẫn nguyên văn")

    if applied_notes:
        filter_summary = f"Bộ lọc học thuật: {', '.join(applied_notes)} ({original_words} -> {filtered_words} từ)."
    elif fallback_used:
        filter_summary = "Bộ lọc học thuật: Nội dung còn lại quá ngắn nên đã giữ nguyên toàn văn để thẩm định."
    elif filter_quotes or filter_references:
        filter_summary = "Bộ lọc học thuật đang bật: Không tìm thấy trích dẫn dài hoặc mục tài liệu tham khảo cần cắt."
    else:
        filter_summary = ""

    return {
        "filtered_text": working,
        "filter_quotes_enabled": filter_quotes,
        "filter_references_enabled": filter_references,
        "quotes_removed_count": 0 if fallback_used else quotes_removed,
        "references_stripped": False if fallback_used else references_stripped,
        "original_word_count": original_words,
        "filtered_word_count": filtered_words,
        "filter_applied": bool(applied_notes),
        "filter_summary": filter_summary,
    }


# ==============================================================================
# 4. ĐỘNG CƠ GIẢI THÍCH NGÔN NGỮ HỌC (EXPLAINABLE AI - XAI)
# ==============================================================================

def _compute_mattr(tokens: List[str], window: int = 50) -> float:
    """Tính Moving-Average Type-Token Ratio (MATTR) không bị lệch bởi độ dài bài viết."""
    n = len(tokens)
    if n == 0:
        return 0.0
    if n <= window:
        return len(set(tokens)) / n

    counts = Counter(tokens[:window])
    unique_count = len(counts)
    total_ttr = unique_count / window
    steps = n - window

    for i in range(steps):
        out_tok = tokens[i]
        in_tok = tokens[i + window]
        counts[out_tok] -= 1
        if counts[out_tok] == 0:
            del counts[out_tok]
            unique_count -= 1
        if counts[in_tok] == 0:
            unique_count += 1
        counts[in_tok] += 1
        total_ttr += unique_count / window

    return total_ttr / (steps + 1)


_CLICHE_PATTERNS_VI = [(p, re.compile(r"(?<!\w)" + re.escape(p) + r"(?!\w)")) for p in AI_CLICHES_VI]
_CLICHE_PATTERNS_EN = [(p, re.compile(r"(?<!\w)" + re.escape(p) + r"(?!\w)")) for p in AI_CLICHES_EN]


def analyze_linguistic_xai(
    text: str,
    language: str = "en",
    domain_whitelist: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Tính toán các chỉ số bằng chứng ngôn ngữ học (XAI) dễ hiểu cho Giảng viên:
    - Burstiness Score (0 - 100): Biến thiên nhịp điệu câu (cao = giống người, thấp = đều như máy).
    - Lexical Diversity / MATTR (0 - 100): Độ đa dạng vốn từ.
    - Perplexity Proxy (0 - 100): Chỉ số độ bất ngờ từ vựng & cấu trúc (thấp = dễ đoán kiểu LLM).
    - AI Cliché Matches: Danh sách cụm từ sáo rỗng đặc trưng AI tìm thấy trong bài (hỗ trợ miễn trừ theo Domain Whitelist).
    """
    clean = text.strip()
    if not clean:
        return {
            "burstiness_score": 0.0,
            "burstiness_label": "Chưa đủ dữ liệu",
            "perplexity_score": 0.0,
            "perplexity_label": "Chưa đủ dữ liệu",
            "lexical_diversity": 0.0,
            "ttr_score": 0.0,
            "sentence_stats": {
                "count": 0, "avg_length": 0.0, "std_length": 0.0,
                "min_length": 0, "max_length": 0, "starter_repetition_rate": 0.0,
            },
            "ai_cliches": [],
            "ai_cliche_count": 0,
            "whitelisted_excluded": [],
            "explanation_bullets": [],
        }

    # 1. Phân tích cấp câu -> Burstiness (đồng bộ bộ tách câu theo ngắt dòng & dấu kết thúc câu)
    raw_sentences = split_sentences_smart(clean)
    sentences = [s for s in raw_sentences if len(s.split()) >= 2]
    if not sentences:
        sentences = [clean]

    sent_lengths = [len(s.split()) for s in sentences]
    avg_len = sum(sent_lengths) / len(sent_lengths)
    if len(sent_lengths) >= 2:
        variance = sum((x - avg_len) ** 2 for x in sent_lengths) / len(sent_lengths)
        std_len = math.sqrt(variance)
        cv = std_len / max(avg_len, 1.0)
        # Quy đổi CV (thường 0.10 - 0.80) về thang 0 - 100
        burstiness_score = round(min(100.0, max(5.0, cv * 135.0)), 1)
    else:
        std_len = 0.0
        burstiness_score = 45.0  # 1 câu đơn chưa đủ đo nhịp điệu

    if burstiness_score < 32:
        burstiness_label = "Thấp (Nhịp câu đều đặn kiểu AI)"
    elif burstiness_score < 58:
        burstiness_label = "Trung bình (Cân bằng)"
    else:
        burstiness_label = "Cao (Nhịp điệu tự nhiên kiểu Người)"

    # Tỷ lệ lặp từ mở đầu câu
    starters = [_LEADING_NONWORD_RE.sub("", s.split()[0].lower()) for s in sentences if s.split()]
    starter_rep_rate = 0.0
    if len(starters) >= 3:
        starter_rep_rate = round((1.0 - (len(set(starters)) / len(starters))) * 100.0, 1)

    # 2. Phân tích từ vựng -> TTR, MATTR & Shannon Entropy
    word_tokens = _WORD_TOKEN_RE.findall(clean.lower())
    n_tokens = len(word_tokens)
    ttr = (len(set(word_tokens)) / n_tokens) if n_tokens > 0 else 0.0
    mattr = _compute_mattr(word_tokens, window=50)
    lexical_diversity = round(mattr * 100.0, 1)

    # Shannon Entropy chuẩn hóa (0 - 1)
    if n_tokens > 1:
        freq = Counter(word_tokens)
        entropy = -sum((c / n_tokens) * math.log2(c / n_tokens) for c in freq.values())
        max_entropy = math.log2(n_tokens)
        norm_entropy = entropy / max(max_entropy, 1e-6)
    else:
        norm_entropy = 0.5

    # 3. Bắt cụm từ khuôn mẫu (AI Clichés) có loại trừ Từ điển chuyên ngành cá nhân (Domain Whitelist)
    lower_text = clean.lower()
    cliche_patterns = _CLICHE_PATTERNS_VI if language == "vi" else _CLICHE_PATTERNS_EN
    wl_norm = [str(w).strip().lower() for w in (domain_whitelist or []) if str(w or "").strip()]
    matched_cliches: List[Dict[str, Any]] = []
    whitelisted_excluded: List[str] = []
    total_cliche_hits = 0

    for phrase, pat in cliche_patterns:
        occurrences = sum(1 for _ in pat.finditer(lower_text))
        if occurrences > 0:
            is_whitelisted = any(
                w == phrase
                or bool(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", phrase))
                or bool(re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", w))
                for w in wl_norm
            )
            if is_whitelisted:
                whitelisted_excluded.append(phrase)
                continue
            matched_cliches.append({"phrase": phrase, "count": occurrences})
            total_cliche_hits += occurrences

    matched_cliches.sort(key=lambda item: item["count"], reverse=True)

    # 4. Perplexity Proxy / Độ bất ngờ ngôn ngữ (0 - 100)
    # Thấp = văn bản dễ đoán, lặp khuôn mẫu AI; Cao = bất ngờ, phong phú kiểu con người
    cliche_penalty = min(35.0, (total_cliche_hits / max(len(sentences), 1)) * 28.0)
    rep_penalty = min(15.0, starter_rep_rate * 0.25)
    raw_perplexity = (norm_entropy * 55.0) + (mattr * 35.0) + (burstiness_score * 0.20) - cliche_penalty - rep_penalty
    perplexity_score = round(min(98.0, max(8.0, raw_perplexity)), 1)

    if perplexity_score < 42:
        perplexity_label = "Thấp (Văn phong dễ đoán, khuôn mẫu AI)"
    elif perplexity_score < 65:
        perplexity_label = "Trung bình (Pha trộn)"
    else:
        perplexity_label = "Cao (Cách diễn đạt sáng tạo, khó đoán)"

    # 5. Sinh nhận định giải thích ngắn gọn cho Giảng viên
    bullets: List[str] = []
    if len(sentences) >= 2:
        bullets.append(
            f"Độ dài trung bình {avg_len:.1f} từ/câu (độ lệch chuẩn ±{std_len:.1f} từ) → Burstiness {burstiness_score}/100 ({burstiness_label})."
        )
    else:
        bullets.append(f"Văn bản chỉ có 1 câu ({avg_len:.0f} từ), độ đa dạng từ vựng đạt {lexical_diversity}%.")

    if total_cliche_hits > 0:
        top_phrases = ", ".join(f'"{m["phrase"]}"' for m in matched_cliches[:4])
        bullets.append(
            f"Phát hiện {total_cliche_hits} cụm từ nối/văn mẫu thường gặp ở ChatGPT/Gemini: {top_phrases}."
        )
    else:
        bullets.append("Không phát hiện cụm từ sáo rỗng khuôn mẫu đặc trưng của LLM trong văn bản.")

    if whitelisted_excluded:
        bullets.append(
            f"Đã miễn trừ {len(whitelisted_excluded)} cụm từ chuyên ngành theo từ điển cá nhân ({', '.join(whitelisted_excluded[:3])})."
        )

    if starter_rep_rate >= 30.0:
        bullets.append(f"Tỷ lệ lặp từ mở đầu câu khá cao ({starter_rep_rate}%), dấu hiệu cấu trúc liệt kê máy móc.")

    stat_ctx = assess_statistical_context(text, routed_language=language)
    if stat_ctx["short_text_warning"]:
        bullets.append(stat_ctx["short_text_message"])
    if stat_ctx["is_code_switched"]:
        bullets.append(stat_ctx["code_switching_note"])

    return {
        "burstiness_score": burstiness_score,
        "burstiness_label": burstiness_label,
        "perplexity_score": perplexity_score,
        "perplexity_label": perplexity_label,
        "lexical_diversity": lexical_diversity,
        "ttr_score": round(ttr * 100.0, 1),
        "sentence_stats": {
            "count": len(sentences),
            "avg_length": round(avg_len, 1),
            "std_length": round(std_len, 1),
            "min_length": min(sent_lengths),
            "max_length": max(sent_lengths),
            "starter_repetition_rate": starter_rep_rate,
        },
        "ai_cliches": matched_cliches[:10],
        "ai_cliche_count": total_cliche_hits,
        "whitelisted_excluded": whitelisted_excluded[:10],
        "statistical_context": stat_ctx,
        "short_text_warning": stat_ctx["short_text_warning"],
        "short_text_message": stat_ctx["short_text_message"],
        "code_switching_note": stat_ctx["code_switching_note"],
        "explanation_bullets": bullets,
    }


def build_student_self_check_tips(
    overall_ai_prob: float,
    xai_metrics: Optional[Dict[str, Any]],
    sentences: List[Dict[str, Any]],
    threshold: float = 0.5,
) -> List[Dict[str, str]]:
    """
    Sinh danh sách gợi ý cải thiện diễn đạt học thuật lành mạnh cho Sinh viên
    dựa hoàn toàn trên chỉ số thực tế của bài viết (không viết lại hộ, không hướng dẫn lách luật).
    """
    tips: List[Dict[str, str]] = []
    xm = xai_metrics or {}
    burstiness = float(xm.get("burstiness_score") or 50.0)
    lexical = float(xm.get("lexical_diversity") or 60.0)
    sent_stats = xm.get("sentence_stats") or {}
    starter_rep = float(sent_stats.get("starter_repetition_rate") or 0.0)
    cliches = xm.get("ai_cliches") or []

    flagged_sents = [s for s in (sentences or []) if s.get("highlight_color") in ("red", "yellow")]
    flagged_sents.sort(key=lambda s: float(s.get("ai_probability") or 0.0), reverse=True)

    if flagged_sents:
        top_nums = ", ".join(f"Câu #{int(s.get('sentence_index', 0))}" for s in flagged_sents[:3])
        tips.append({
            "category": "Câu cần rà soát lại diễn đạt",
            "severity": "high" if any(s.get("highlight_color") == "red" for s in flagged_sents) else "medium",
            "detail": (
                f"Có {len(flagged_sents)} câu mang sắc thái máy móc (nổi bật: {top_nums}). "
                "Hãy đọc lại từng câu này và diễn đạt bằng ngôn từ của chính bạn kèm ví dụ hoặc số liệu thực tế của bài làm."
            ),
        })

    if burstiness < 38.0 and int(sent_stats.get("count") or 0) >= 3:
        tips.append({
            "category": "Nhịp điệu câu đều đặn",
            "severity": "medium",
            "detail": (
                f"Chỉ số Burstiness hiện ở mức thấp ({burstiness:.1f}/100, độ dài trung bình {sent_stats.get('avg_length', 0)} từ/câu). "
                "Nên kết hợp linh hoạt giữa câu nhận định ngắn gọn và câu phân tích chuyên sâu để mạch văn tự nhiên hơn."
            ),
        })

    if cliches:
        sample_phrases = ", ".join(f'"{c["phrase"]}"' for c in cliches[:3])
        tips.append({
            "category": "Cụm từ sáo rỗng khuôn mẫu",
            "severity": "medium",
            "detail": (
                f"Phát hiện {len(cliches)} mẫu câu hay xuất hiện trong văn bản AI ({sample_phrases}). "
                "Thay vì mở đầu chung chung, hãy đi thẳng vào luận điểm, phương pháp hoặc kết quả bạn tự khảo sát."
            ),
        })

    if lexical < 58.0 and int(sent_stats.get("count") or 0) >= 3:
        tips.append({
            "category": "Lặp từ vựng",
            "severity": "low",
            "detail": (
                f"Độ đa dạng từ vựng (MATTR) đạt {lexical:.1f}%. Nên rà lại các đoạn lặp cùng một cấu trúc từ nối "
                "và bổ sung trích dẫn nguồn học thuật chuẩn xác."
            ),
        })

    if starter_rep >= 30.0:
        tips.append({
            "category": "Lặp cách mở đầu câu",
            "severity": "low",
            "detail": (
                f"{starter_rep:.1f}% số câu có từ mở đầu giống nhau. Hãy thử liên kết các ý bằng mạch nhân-quả thay vì liệt kê đồng dạng."
            ),
        })

    if not tips:
        if overall_ai_prob < threshold:
            tips.append({
                "category": "Văn phong tự nhiên",
                "severity": "ok",
                "detail": (
                    "Bài viết có nhịp điệu câu và vốn từ tự nhiên, chưa thấy cụm từ sáo rỗng đặc trưng của AI. "
                    "Hãy kiểm tra lại trích dẫn tài liệu tham khảo lần cuối trước khi nộp."
                ),
            })
        else:
            tips.append({
                "category": "Rà soát tính nguyên bản",
                "severity": "medium",
                "detail": (
                    "Điểm AI tổng thể vượt ngưỡng cảnh báo. Hãy đối chiếu các đoạn có độ tương đồng cấu trúc cao với tài liệu tham khảo và ghi rõ nguồn trích dẫn."
                ),
            })

    return tips[:5]


# ==============================================================================
# 5. PHÂN LOẠI 4 CẤP ĐỘ CAN THIỆP THỰC TẾ (4-TIER AUTHORSHIP CLASSIFICATION)
# ==============================================================================

def classify_authorship_tier(
    overall_ai_prob: float,
    sentences: List[Dict[str, Any]],
    threshold: float = 0.5,
    has_bypass_warning: bool = False,
) -> Dict[str, Any]:
    """
    Phân loại mức độ can thiệp AI thực tế cho môi trường giáo dục thành 4 trạng thái:
    - HUMAN_PURE   : Tự viết hoàn toàn
    - AI_ASSISTED  : Có dấu hiệu nhờ AI biên tập / Paraphrase
    - HYBRID_MIXED : Văn bản lai (Trộn lẫn đoạn người tự viết + đoạn AI sinh)
    - AI_PURE      : AI sinh toàn phần
    """
    total_sents = len(sentences)
    red_cnt = sum(1 for s in sentences if s.get("highlight_color") == "red")
    yellow_cnt = sum(1 for s in sentences if s.get("highlight_color") == "yellow")
    green_cnt = sum(1 for s in sentences if s.get("highlight_color") == "green")

    red_ratio = red_cnt / max(total_sents, 1)
    green_ratio = green_cnt / max(total_sents, 1)

    # Phát hiện văn bản lai (có cả phần chắc chắn AI lẫn phần chắc chắn tự nhiên)
    is_hybrid_pattern = (
        total_sents >= 3
        and red_cnt >= 1
        and green_cnt >= 1
        and (0.20 <= red_ratio <= 0.78)
        and (green_ratio >= 0.20)
    )

    if overall_ai_prob >= max(0.80, threshold + 0.20) and not is_hybrid_pattern:
        tier_code = "AI_PURE"
        label_vi = "AI sinh toàn phần (Pure AI)"
        badge_class = "tier-ai-pure"
        reason = (
            f"Xác suất AI tổng thể rất cao ({overall_ai_prob*100:.1f}%) với {red_cnt}/{total_sents} câu "
            "mang đậm dấu vết ngôn ngữ của LLM."
        )
    elif is_hybrid_pattern:
        tier_code = "HYBRID_MIXED"
        label_vi = "Văn bản lai: Trộn Người + AI (Hybrid)"
        badge_class = "tier-hybrid"
        reason = (
            f"Bài viết có sự pha trộn rõ rệt: {red_cnt} câu nghi AI cao xen kẽ {green_cnt} câu văn phong tự nhiên "
            "(dấu hiệu tự viết một phần và dùng AI viết phần còn lại)."
        )
    elif overall_ai_prob >= threshold or (yellow_cnt >= 2 and overall_ai_prob >= 0.35) or (has_bypass_warning and overall_ai_prob >= 0.35):
        tier_code = "AI_ASSISTED"
        label_vi = "Nghi vấn AI biên tập / Paraphrase"
        badge_class = "tier-assisted"
        reason = (
            f"Xác suất AI ở mức cảnh báo ({overall_ai_prob*100:.1f}%, {yellow_cnt} câu vàng / {red_cnt} câu đỏ) — "
            "thường gặp khi sinh viên tự lên ý rồi nhờ AI trau chuốt hoặc viết lại câu."
        )
    else:
        tier_code = "HUMAN_PURE"
        label_vi = "Tự viết hoàn toàn (Human-Written)"
        badge_class = "tier-human"
        reason = (
            f"Xác suất AI thấp ({overall_ai_prob*100:.1f}%), {green_cnt}/{total_sents} câu có cấu trúc và nhịp điệu tự nhiên."
        )

    if has_bypass_warning:
        reason += " Lưu ý: Phát hiện dấu hiệu chèn ký tự lách bộ lọc!"

    return {
        "code": tier_code,
        "label_vi": label_vi,
        "badge_class": badge_class,
        "reason": reason,
        "sentence_distribution": {
            "red": red_cnt,
            "yellow": yellow_cnt,
            "green": green_cnt,
            "total": total_sents,
        },
    }


# ==============================================================================
# 6. PHÂN TÍCH TỶ LỆ AI THEO CHƯƠNG / MỤC CHO BÀI DÀI (SECTION BREAKDOWN)
# ==============================================================================

_STANDARD_SECTION_TITLES = {
    "tóm tắt", "mở đầu", "lời mở đầu", "đặt vấn đề", "giới thiệu", "tổng quan",
    "tổng quan nghiên cứu", "cơ sở lý thuyết", "nền tảng lý thuyết", "kiến thức nền tảng",
    "phương pháp", "phương pháp nghiên cứu", "phân tích thiết kế", "phân tích và thiết kế",
    "thiết kế hệ thống", "kiến trúc hệ thống", "cài đặt", "triển khai", "thực nghiệm",
    "kết quả", "kết quả thực nghiệm", "đánh giá", "thảo luận", "kết luận",
    "kết luận và hướng phát triển", "kiến nghị", "tài liệu tham khảo",
    "abstract", "introduction", "background", "related work", "literature review",
    "methodology", "methods", "proposed method", "system design", "system architecture",
    "implementation", "experiments", "experimental setup", "experimental results",
    "results", "evaluation", "discussion", "conclusion", "conclusions", "future work",
    "references",
}

_NUMBERED_HEADING_RE = re.compile(
    r"^(?:"
    r"#{1,4}\s+.+|"
    r"(?:chương|phần|mục|chapter|section|part)\s+[0-9ivxlcdm]+[\s.:–—-]?.*|"
    r"(?:[IVXLCDM]{1,5}|[A-Z])\.\s+\S.*|"
    r"\d{1,2}(?:\.\d{1,2}){0,2}[\.)]?\s+\S.*"
    r")$",
    flags=re.IGNORECASE,
)


_HEADING_TRAIL_PUNCT_RE = re.compile(r"[:.\-–—]+$")
_YEAR_START_RE = re.compile(r"^(?:19|20)\d{2}\b")


def _is_section_heading(sentence_obj: Dict[str, Any]) -> bool:
    """Nhận diện một dòng/câu có phải tiêu đề Chương / Mục học thuật hay không."""
    raw = str(sentence_obj.get("sentence") or "").strip()
    if not raw:
        return False
    words = raw.split()
    if len(words) > 16 or len(raw) > 120:
        return False
    if raw.endswith("?") or raw.endswith("!"):
        return False

    # Chuẩn hóa bỏ dấu hai chấm / chấm cuối để đối chiếu tiêu đề chuẩn
    norm = _HEADING_TRAIL_PUNCT_RE.sub("", raw).strip().lower()
    if norm in _STANDARD_SECTION_TITLES:
        return True

    # Tránh nhầm câu trần thuật đầy đủ bắt đầu bằng năm (vd "2024 là năm...")
    if _YEAR_START_RE.match(raw):
        return False

    if _NUMBERED_HEADING_RE.match(raw):
        # Tiêu đề đánh số thường không chứa dấu chấm câu kết thúc giữa chừng và <= 14 từ
        if len(words) <= 14 and not raw.endswith("."):
            return True
        if len(words) <= 10:
            return True

    # Tiêu đề viết hoa toàn bộ ngắn gọn (vd "TỔNG QUAN HỆ THỐNG")
    letters = [c for c in raw if c.isalpha()]
    if len(letters) >= 4 and len(words) <= 10 and all(c.isupper() for c in letters):
        return True

    return False


def _clean_heading_label(raw: str) -> str:
    label = re.sub(r"^#{1,4}\s*", "", str(raw or "").strip())
    label = re.sub(r"[:\s]+$", "", label).strip()
    return label[:90] if label else "Mục không tên"


def analyze_section_breakdown(
    sentences: List[Dict[str, Any]],
    threshold: float = 0.5,
) -> List[Dict[str, Any]]:
    """
    Tự động gom nhóm các câu theo từng Chương / Mục lớn (Mở đầu, Cơ sở lý thuyết, Thực nghiệm, Kết luận...)
    và tính tỷ lệ % AI có trọng số theo số từ cho từng phần.
    Chỉ trả về danh sách khi văn bản có tối thiểu 2 phần cấu trúc rõ ràng.
    """
    if not sentences or len(sentences) < 2:
        return []

    buckets: List[Dict[str, Any]] = []
    current_bucket: Optional[Dict[str, Any]] = None
    found_explicit_heading = False

    for s in sentences:
        if _is_section_heading(s):
            found_explicit_heading = True
            current_bucket = {
                "heading": _clean_heading_label(s.get("sentence", "")),
                "sentences": [],
            }
            buckets.append(current_bucket)
            continue

        if current_bucket is None:
            current_bucket = {
                "heading": "Phần mở đầu",
                "sentences": [],
            }
            buckets.append(current_bucket)
        current_bucket["sentences"].append(s)

    if not found_explicit_heading:
        return []

    sections_out: List[Dict[str, Any]] = []
    for b in buckets:
        sents = b["sentences"]
        if not sents:
            continue

        total_words = 0
        weighted_prob = 0.0
        red_cnt = 0
        yellow_cnt = 0
        green_cnt = 0

        for item in sents:
            w = max(1, int(item.get("word_count") or len(str(item.get("sentence") or "").split())))
            p = float(item.get("ai_probability") or 0.0)
            total_words += w
            weighted_prob += p * w
            hc = item.get("highlight_color")
            if hc == "red":
                red_cnt += 1
            elif hc == "yellow":
                yellow_cnt += 1
            else:
                green_cnt += 1

        sec_prob = round(weighted_prob / max(total_words, 1), 4)
        if sec_prob >= max(threshold + 0.15, 0.70):
            risk = "high"
        elif sec_prob >= max(threshold - 0.05, 0.40):
            risk = "moderate"
        else:
            risk = "safe"

        sections_out.append({
            "index": len(sections_out) + 1,
            "heading": b["heading"],
            "sentence_count": len(sents),
            "word_count": total_words,
            "ai_probability": sec_prob,
            "ai_percentage": f"{sec_prob * 100:.1f}%",
            "red_count": red_cnt,
            "yellow_count": yellow_cnt,
            "green_count": green_cnt,
            "risk_level": risk,
        })

    # Chỉ hiển thị bản đồ theo mục khi có từ 2 phần có nội dung trở lên
    if len(sections_out) < 2:
        return []
    return sections_out


# ==============================================================================
# 7. THỐNG KÊ ĐỌC HIỂU & TRÍCH DẪN HỌC THUẬT (READABILITY & CITATION INSPECTOR)
# ==============================================================================

_NUMERIC_CITE_RE = re.compile(r"\[\s*\d{1,3}(?:\s*[-–,]\s*\d{1,3})*\s*\]")
_AUTHOR_YEAR_PAREN_RE = re.compile(
    r"\([A-ZÀ-Ỹ][A-Za-zÀ-ỹ\s.&\-]{1,42}(?:et\s+al\.)?,\s*(?:19|20)\d{2}[a-z]?"
    r"(?:;\s*[A-ZÀ-Ỹ][A-Za-zÀ-ỹ\s.&\-]{1,42}(?:et\s+al\.)?,\s*(?:19|20)\d{2}[a-z]?)*\)"
)
_INLINE_ET_AL_RE = re.compile(r"\b[A-ZÀ-Ỹ][A-Za-zÀ-ỹ\-]+\s+et\s+al\.\s*\((?:19|20)\d{2}[a-z]?\)")


def analyze_readability_and_citations(
    text: str,
    sentences: List[Dict[str, Any]],
    threshold: float = 0.5,
) -> Dict[str, Any]:
    """
    Tính chỉ số đọc hiểu & trích dẫn học thuật gọn gàng cho giảng viên:
    - Thời gian đọc ước tính (200 từ/phút chuẩn đọc học thuật)
    - Độ dài câu trung bình (từ/câu)
    - Số lượng & mẫu trích dẫn học thuật ([1], (Nguyễn, 2023), Vaswani et al. (2017))
    - Số câu và tỷ lệ câu vượt ngưỡng rủi ro AI cao
    """
    clean = (text or "").strip()
    words = clean.split() if clean else []
    word_count = len(words)

    reading_minutes = round(word_count / 200.0, 1) if word_count > 0 else 0.0
    if word_count == 0:
        reading_label = "0 phút"
    elif reading_minutes < 0.8:
        reading_label = "< 1 phút"
    elif reading_minutes < 10.0:
        reading_label = f"{reading_minutes:.1f} phút"
    else:
        reading_label = f"{int(round(reading_minutes))} phút"

    content_sents = [s for s in (sentences or []) if not _is_section_heading(s)]
    sent_count = len(content_sents)
    if sent_count > 0:
        total_sent_words = sum(
            int(s.get("word_count") or len(str(s.get("sentence") or "").split()))
            for s in content_sents
        )
        avg_sent_words = round(total_sent_words / sent_count, 1)
    else:
        avg_sent_words = float(word_count)

    # Trích xuất các mẫu trích dẫn học thuật (khử trùng lặp theo vị trí xuất hiện)
    found_citations: List[str] = []
    for regex in (_NUMERIC_CITE_RE, _AUTHOR_YEAR_PAREN_RE, _INLINE_ET_AL_RE):
        for m in regex.finditer(clean):
            found_citations.append(m.group(0).strip())

    unique_samples: List[str] = []
    seen = set()
    for c in found_citations:
        if c not in seen:
            seen.add(c)
            unique_samples.append(c)
        if len(unique_samples) >= 8:
            break

    high_thresh = max(float(threshold), 0.70)
    high_risk_sents = [
        s for s in content_sents
        if s.get("highlight_color") == "red" or float(s.get("ai_probability") or 0.0) >= high_thresh
    ]
    high_risk_cnt = len(high_risk_sents)
    high_risk_pct = round((high_risk_cnt / max(sent_count, 1)) * 100.0, 1) if sent_count > 0 else 0.0

    return {
        "word_count": word_count,
        "reading_time_minutes": reading_minutes,
        "reading_time_label": reading_label,
        "sentence_count": sent_count,
        "avg_sentence_words": avg_sent_words,
        "citation_count": len(found_citations),
        "citation_samples": unique_samples,
        "high_risk_sentence_count": high_risk_cnt,
        "high_risk_sentence_pct": high_risk_pct,
    }


# ==============================================================================
# 8. SO SÁNH 2 PHIÊN BẢN BÀI VIẾT (VERSION DIFF & AI REDUCTION TRACKER)
# ==============================================================================

def _normalize_sent_for_diff(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def compare_document_versions(
    old_sentences: List[Dict[str, Any]],
    new_sentences: List[Dict[str, Any]],
    old_ai_prob: float,
    new_ai_prob: float,
    old_word_count: int,
    new_word_count: int,
    threshold: float = 0.5,
) -> Dict[str, Any]:
    """
    Đối chiếu Bản cũ ↔ Bản mới theo từng câu bằng SequenceMatcher trên CPU:
    - Tính chênh lệch % AI (delta_ai_pct) và số từ thay đổi (word_delta)
    - Phân loại từng câu: đã cải thiện, còn dấu hiệu AI, giữ nguyên tự nhiên, mới thêm, đã lược bỏ.
    """
    old_list = list(old_sentences or [])
    new_list = list(new_sentences or [])
    old_norms = [_normalize_sent_for_diff(s.get("sentence", "")) for s in old_list]
    new_norms = [_normalize_sent_for_diff(s.get("sentence", "")) for s in new_list]

    matcher = difflib.SequenceMatcher(None, old_norms, new_norms, autojunk=False)
    diff_items: List[Dict[str, Any]] = []

    improved_count = 0
    remaining_risk_count = 0
    unchanged_safe_count = 0
    added_safe_count = 0
    added_risk_count = 0
    removed_count = 0

    def _is_risky(s_obj: Dict[str, Any]) -> bool:
        return s_obj.get("highlight_color") in ("red", "yellow") or float(s_obj.get("ai_probability") or 0.0) >= threshold

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for oi, nj in zip(range(i1, i2), range(j1, j2)):
                old_s = old_list[oi]
                new_s = new_list[nj]
                risky = _is_risky(new_s)
                if risky:
                    remaining_risk_count += 1
                    status = "unchanged_risk"
                else:
                    unchanged_safe_count += 1
                    status = "unchanged_safe"
                diff_items.append({
                    "status": status,
                    "old_sentence": old_s.get("sentence", ""),
                    "new_sentence": new_s.get("sentence", ""),
                    "old_ai_pct": round(float(old_s.get("ai_probability") or 0.0) * 100.0, 1),
                    "new_ai_pct": round(float(new_s.get("ai_probability") or 0.0) * 100.0, 1),
                    "delta_pct": round((float(new_s.get("ai_probability") or 0.0) - float(old_s.get("ai_probability") or 0.0)) * 100.0, 1),
                })

        elif tag == "replace":
            old_chunk = old_list[i1:i2]
            new_chunk = new_list[j1:j2]
            pair_len = min(len(old_chunk), len(new_chunk))
            for k in range(pair_len):
                old_s = old_chunk[k]
                new_s = new_chunk[k]
                old_p = float(old_s.get("ai_probability") or 0.0)
                new_p = float(new_s.get("ai_probability") or 0.0)
                delta = round((new_p - old_p) * 100.0, 1)

                if (old_p - new_p >= 0.08) or (_is_risky(old_s) and not _is_risky(new_s)):
                    status = "improved"
                    improved_count += 1
                elif _is_risky(new_s):
                    status = "still_risk"
                    remaining_risk_count += 1
                else:
                    status = "modified_safe"
                    unchanged_safe_count += 1

                diff_items.append({
                    "status": status,
                    "old_sentence": old_s.get("sentence", ""),
                    "new_sentence": new_s.get("sentence", ""),
                    "old_ai_pct": round(old_p * 100.0, 1),
                    "new_ai_pct": round(new_p * 100.0, 1),
                    "delta_pct": delta,
                })

            for extra_old in old_chunk[pair_len:]:
                removed_count += 1
                if _is_risky(extra_old):
                    improved_count += 1
                diff_items.append({
                    "status": "removed",
                    "old_sentence": extra_old.get("sentence", ""),
                    "new_sentence": "",
                    "old_ai_pct": round(float(extra_old.get("ai_probability") or 0.0) * 100.0, 1),
                    "new_ai_pct": None,
                    "delta_pct": None,
                })

            for extra_new in new_chunk[pair_len:]:
                risky = _is_risky(extra_new)
                if risky:
                    added_risk_count += 1
                    remaining_risk_count += 1
                    status = "added_risk"
                else:
                    added_safe_count += 1
                    status = "added_safe"
                diff_items.append({
                    "status": status,
                    "old_sentence": "",
                    "new_sentence": extra_new.get("sentence", ""),
                    "old_ai_pct": None,
                    "new_ai_pct": round(float(extra_new.get("ai_probability") or 0.0) * 100.0, 1),
                    "delta_pct": None,
                })

        elif tag == "delete":
            for oi in range(i1, i2):
                old_s = old_list[oi]
                removed_count += 1
                if _is_risky(old_s):
                    improved_count += 1
                diff_items.append({
                    "status": "removed",
                    "old_sentence": old_s.get("sentence", ""),
                    "new_sentence": "",
                    "old_ai_pct": round(float(old_s.get("ai_probability") or 0.0) * 100.0, 1),
                    "new_ai_pct": None,
                    "delta_pct": None,
                })

        elif tag == "insert":
            for nj in range(j1, j2):
                new_s = new_list[nj]
                risky = _is_risky(new_s)
                if risky:
                    added_risk_count += 1
                    remaining_risk_count += 1
                    status = "added_risk"
                else:
                    added_safe_count += 1
                    status = "added_safe"
                diff_items.append({
                    "status": status,
                    "old_sentence": "",
                    "new_sentence": new_s.get("sentence", ""),
                    "old_ai_pct": None,
                    "new_ai_pct": round(float(new_s.get("ai_probability") or 0.0) * 100.0, 1),
                    "delta_pct": None,
                })

    old_pct = round(float(old_ai_prob) * 100.0, 1)
    new_pct = round(float(new_ai_prob) * 100.0, 1)
    delta_ai = round(new_pct - old_pct, 1)
    word_delta = int(new_word_count) - int(old_word_count)

    if delta_ai <= -15.0:
        verdict = "Cải thiện rõ rệt — dấu hiệu AI giảm mạnh sau chỉnh sửa."
        tone = "improved"
    elif delta_ai <= -3.0:
        verdict = "Có tiến bộ — xác suất AI giảm nhẹ so với bản cũ."
        tone = "improved"
    elif delta_ai < 3.0:
        verdict = "Tương đương — mức độ AI gần như không thay đổi giữa 2 phiên bản."
        tone = "neutral"
    else:
        verdict = "Tăng dấu hiệu AI — bản mới có tỷ lệ nghi vấn AI cao hơn bản cũ."
        tone = "worse"

    return {
        "old_ai_pct": old_pct,
        "new_ai_pct": new_pct,
        "delta_ai_pct": delta_ai,
        "old_word_count": int(old_word_count),
        "new_word_count": int(new_word_count),
        "word_delta": word_delta,
        "improved_count": improved_count,
        "remaining_risk_count": remaining_risk_count,
        "unchanged_safe_count": unchanged_safe_count,
        "added_safe_count": added_safe_count,
        "added_risk_count": added_risk_count,
        "removed_count": removed_count,
        "summary_verdict": verdict,
        "summary_tone": tone,
        "diff_items": diff_items[:120],
    }
