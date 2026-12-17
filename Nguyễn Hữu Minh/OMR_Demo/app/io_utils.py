# -*- coding: utf-8 -*-
"""
io_utils.py
-----------
1) Đọc/ghi ảnh AN TOÀN với đường dẫn có ký tự Unicode (ví dụ "Nguyễn Hữu Minh").
   Trên Windows, cv2.imread()/cv2.imwrite() KHÔNG đọc/ghi được file nếu đường
   dẫn chứa ký tự tiếng Việt có dấu. Dùng numpy.fromfile/imdecode và
   imencode/tofile để tránh hoàn toàn vấn đề này.

2) Khai báo các THƯ MỤC của dự án để mọi file dùng chung (không phụ thuộc
   thư mục đang đứng khi chạy):
        OMR_Demo/
          ├── app/        (mã nguồn - chứa file này)
          ├── input/      (ảnh phiếu để thử: anh_mau_mo_phong/ + anh_bo_sung_them/)
          ├── mau_phieu/  (mẫu phiếu trống)
          └── output/     (ảnh kết quả xử lý)
"""
import os
import sys
import numpy as np
import cv2

# Ép console in được tiếng Việt (tránh lỗi UnicodeEncodeError trên Windows cp1252)
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# --- Thư mục dự án (ROOT = thư mục cha của app/) ---
APP_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(APP_DIR)
INPUT_DIR = os.path.join(ROOT_DIR, "input")
MAU_DIR = os.path.join(INPUT_DIR, "anh_mau_mo_phong")     # 6 ảnh mô phỏng do code sinh ra
CHUP_THAT_DIR = os.path.join(INPUT_DIR, "anh_bo_sung_them")  # ảnh bổ sung thêm (bản sao ảnh thật), chia theo điều kiện
TEMPLATE_DIR = os.path.join(ROOT_DIR, "mau_phieu")
OUTPUT_DIR = os.path.join(ROOT_DIR, "output")
MA_DE_DIR = os.path.join(ROOT_DIR, "ma_de")          # DR-01: các mã đề mẫu
ANH_THAT_DIR = os.path.join(ROOT_DIR, "anh_that")    # ảnh in + chụp thật (tuần 7)


def ensure_dirs():
    """Tạo các thư mục input/mau_phieu/output/ma_de nếu chưa có."""
    for d in (INPUT_DIR, MAU_DIR, TEMPLATE_DIR, OUTPUT_DIR, MA_DE_DIR):
        os.makedirs(d, exist_ok=True)


def imread_u(path, flags=cv2.IMREAD_COLOR):
    """
    Đọc ảnh, hỗ trợ đường dẫn Unicode. Trả về None nếu lỗi.
    Ảnh điện thoại thường lưu "nằm ngang" kèm thẻ EXIF Orientation; hàm này
    xoay ảnh đúng chiều như khi xem trên điện thoại.
    """
    try:
        data = np.fromfile(path, dtype=np.uint8)
        if data.size == 0:
            return None
    except Exception:
        return None
    if flags == cv2.IMREAD_COLOR:
        try:
            import io
            from PIL import Image, ImageOps
            with Image.open(io.BytesIO(data.tobytes())) as im:
                im = ImageOps.exif_transpose(im).convert("RGB")
                return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)
        except Exception:
            pass
    try:
        return cv2.imdecode(data, flags)
    except Exception:
        return None


def imwrite_u(path, img):
    """Ghi ảnh, hỗ trợ đường dẫn Unicode. Trả về True/False."""
    try:
        ext = "." + path.rsplit(".", 1)[-1] if "." in path else ".png"
        ok, buf = cv2.imencode(ext, img)
        if not ok:
            return False
        buf.tofile(path)
        return True
    except Exception:
        return False
