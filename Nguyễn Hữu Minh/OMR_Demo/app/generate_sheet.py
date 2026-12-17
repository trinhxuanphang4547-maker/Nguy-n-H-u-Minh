# -*- coding: utf-8 -*-
"""
generate_sheet.py
-----------------
Vẽ MẪU PHIẾU TRẮC NGHIỆM TRỐNG theo đúng hình học trong sheet_config.py.

Phiếu gồm:
  - 4 ô vuông đen đặc ở 4 góc  (4 đỉnh dùng để canh chỉnh/nắn phối cảnh)
  - Khung viền
  - Tiêu đề + ô ghi họ tên / mã sinh viên (chỉ để demo bố cục)
  - Lưới 20 câu x 4 ô tròn (A, B, C, D), chia 2 cột

Chạy:  python generate_sheet.py
Kết quả:  mau_phieu/mau_phieu_trong.png (khung chuẩn 800x1100)
          mau_phieu/mau_phieu_IN_A4_300dpi.png (bản để IN ra giấy A4 rồi tô, chụp)
"""
import os
import cv2
import numpy as np
import sheet_config as cfg
from io_utils import imwrite_u, TEMPLATE_DIR, ensure_dirs

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
GRAY = (120, 120, 120)


def _p(v, k):
    return int(round(v * k))


def draw_markers(img, k=1.0):
    """Vẽ 4 ô vuông đen đặc ở 4 góc."""
    s = cfg.MARKER_SIZE
    for (cx, cy) in cfg.MARKER_CENTERS:
        x0 = cx - s / 2
        y0 = cy - s / 2
        cv2.rectangle(img, (_p(x0, k), _p(y0, k)), (_p(x0 + s, k), _p(y0 + s, k)), BLACK, -1)


def _text(img, txt, x, y, scale, color, thick, k):
    cv2.putText(img, txt, (_p(x, k), _p(y, k)), cv2.FONT_HERSHEY_SIMPLEX,
                scale * k, color, max(1, _p(thick, k)), cv2.LINE_AA)


def draw_header(img, k=1.0):
    """Khung viền + tiêu đề + dòng kẻ điền thông tin."""
    cv2.rectangle(img, (_p(15, k), _p(15, k)),
                  (_p(cfg.PAGE_W - 15, k), _p(cfg.PAGE_H - 15, k)), BLACK, max(1, _p(2, k)))
    _text(img, "PHIEU TRA LOI TRAC NGHIEM (DEMO OMR)", 110, 110, 0.8, BLACK, 2, k)
    _text(img, "Ho ten: .............................", 110, 150, 0.6, BLACK, 1, k)
    _text(img, "Ma SV : .............................", 110, 180, 0.6, BLACK, 1, k)
    _text(img, "To kin o chi mot o cho moi cau (A/B/C/D)", 110, 205, 0.45, GRAY, 1, k)


def draw_bubbles(img, k=1.0):
    """Vẽ nhãn số câu, nhãn A/B/C/D và các ô tròn rỗng."""
    centers = cfg.get_bubble_centers()
    for qnum, opts in centers.items():
        first_x, y = opts[0]
        _text(img, f"{qnum:>2}", first_x - 48, y + 6, 0.55, BLACK, 1, k)
        for j, (x, y) in enumerate(opts):
            cv2.circle(img, (_p(x, k), _p(y, k)), _p(cfg.BUBBLE_RADIUS, k), BLACK,
                       max(1, _p(2, k)), cv2.LINE_AA if k > 1 else cv2.LINE_8)
            # chữ cái mờ bên trong ô (A/B/C/D) để người tô biết
            _text(img, cfg.OPTIONS[j], x - 6, y + 6, 0.5, GRAY, 1, k)


def build_sheet(k=1.0):
    """Phiếu ở khung chuẩn (k=1: 800x1100). k>1 để vẽ nét cao khi in."""
    img = np.full((_p(cfg.PAGE_H, k), _p(cfg.PAGE_W, k), 3), 255, dtype=np.uint8)
    draw_header(img, k)
    draw_bubbles(img, k)
    draw_markers(img, k)
    return img


def build_print_a4(dpi=300):
    """
    Bản in A4 (210 x 297 mm) ở 300 dpi: phiếu vẽ lại nét cao (x3) rồi đặt giữa
    trang. Lưu PNG có ghi dpi để máy in in đúng kích thước (chọn "Actual size / 100%").
    """
    W, H = int(8.27 * dpi), int(11.69 * dpi)          # 2480 x 3508
    k = min((W - 40) / cfg.PAGE_W, (H - 40) / cfg.PAGE_H)
    sheet = build_sheet(k)
    page = np.full((H, W, 3), 255, dtype=np.uint8)
    y0, x0 = (H - sheet.shape[0]) // 2, (W - sheet.shape[1]) // 2
    page[y0:y0 + sheet.shape[0], x0:x0 + sheet.shape[1]] = sheet
    return page


def save_print_a4(path, dpi=300):
    from PIL import Image
    Image.fromarray(build_print_a4(dpi)[:, :, ::-1]).save(path, dpi=(dpi, dpi))
    return path


if __name__ == "__main__":
    ensure_dirs()
    out = os.path.join(TEMPLATE_DIR, "mau_phieu_trong.png")
    imwrite_u(out, build_sheet())
    print(f"[OK] Da tao mau phieu trong: {out}  ({cfg.PAGE_W}x{cfg.PAGE_H})")
    out2 = save_print_a4(os.path.join(TEMPLATE_DIR, "mau_phieu_IN_A4_300dpi.png"))
    print(f"[OK] Ban in A4 300 dpi:      {out2}")
