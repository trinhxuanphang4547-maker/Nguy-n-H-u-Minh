# -*- coding: utf-8 -*-
"""
ma_de.py  --  DR-01 Mã đề (mã, số câu, đáp án)
=============================================
Mỗi mã đề là một file JSON trong thư mục  ma_de/ , ví dụ  ma_de/DE01.json :

    {
      "ma_de": "DE01",
      "so_cau": 20,
      "dap_an": {"1": "A", "2": "C", ...}
    }

Theo SRS (DR-01): đáp án chỉ dùng để ĐO bộ ảnh mẫu (tính đúng/sai khi xuất điểm),
không phải đáp án kỳ thi thật.
"""
import json
import os

from io_utils import MA_DE_DIR


def list_ma_de():
    """Danh sách mã đề có trong thư mục ma_de/ (đã sắp xếp)."""
    if not os.path.isdir(MA_DE_DIR):
        return []
    return sorted(os.path.splitext(f)[0] for f in os.listdir(MA_DE_DIR)
                  if f.lower().endswith(".json"))


def load(ma):
    """Đọc một mã đề. Trả về dict {ma_de, so_cau, dap_an{int: 'A'..}} hoặc None."""
    if not ma:
        return None
    path = os.path.join(MA_DE_DIR, f"{str(ma).strip()}.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    return {
        "ma_de": d.get("ma_de", ma),
        "so_cau": int(d["so_cau"]),
        "dap_an": {int(k): v for k, v in d.get("dap_an", {}).items()},
    }


def save(ma, so_cau, dap_an):
    """Ghi một mã đề (dùng khi sinh bộ mẫu)."""
    os.makedirs(MA_DE_DIR, exist_ok=True)
    path = os.path.join(MA_DE_DIR, f"{ma}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"ma_de": ma, "so_cau": so_cau,
                   "dap_an": {str(k): v for k, v in sorted(dap_an.items())}},
                  f, ensure_ascii=False, indent=2)
    return path
