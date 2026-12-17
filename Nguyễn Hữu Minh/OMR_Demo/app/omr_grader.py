# -*- coding: utf-8 -*-
"""
omr_grader.py  --  TRÁI TIM CỦA ĐỀ TÀI (Nhóm 19 - phần Nguyễn Hữu Minh)
=====================================================================
Đọc ảnh chụp phiếu trắc nghiệm và trả về phương án / cờ KHÔNG CHẮC từng câu.
Đáp ứng SRS-TTTN-V1: FR-01 (nhận ảnh theo mã đề), FR-02 (căn chỉnh),
FR-03 (đọc ô), FR-04 (tô mờ -> không chắc), FR-05 (thiếu sáng).

CÁC BƯỚC:
  (0) Nhận ảnh     : kiểm tra đã chọn mã đề (FR-01), xoay theo EXIF của điện thoại.
  (1) Tiền xử lý   : xám hoá + làm mờ + nhị phân thích nghi  -> chịu được
                     ảnh thiếu sáng, sáng không đều.
  (2) Phát hiện 4 đỉnh : tìm 4 ô vuông đen đặc ở 4 góc (dò trên ảnh thu nhỏ
                     để chạy được cả ảnh điện thoại 12 MP).
  (3) Nắn phối cảnh    : homography đưa ảnh nghiêng về khung phiếu CHUẨN;
                     tự lật 180° nếu phát hiện phiếu bị chụp ngược.
  (4) Đọc ô tô         : tại mỗi ô đo 2 đại lượng
                       - tỷ lệ điểm tô (ratio)       : ô được tô bao nhiêu diện tích
                       - độ tương phản (contrast)    : nét tô đậm hay nhạt so với nền
                         giấy ngay xung quanh ô (nên không phụ thuộc độ sáng ảnh)
  (5) Quyết định  (mỗi câu một trong 3 trạng thái):
        CHAC       : đúng 1 ô tô ĐẬM, không có ô mờ nào  -> chốt phương án
        TRONG      : không ô nào có dấu tô               -> câu bỏ trống
        KHONG_CHAC : có ô tô mờ, hoặc tô >= 2 ô           -> KHÔNG tự chốt (FR-04),
                     chỉ đưa ra GỢI Ý; người chấm phải xác nhận (FR-06).

Dùng như thư viện:
    from omr_grader import cham_phieu
    result = cham_phieu("anh.jpg", "DE01")

Hoặc chạy trực tiếp:
    python omr_grader.py anh.jpg [MA_DE]
"""
import os
import sys
import cv2
import numpy as np
import sheet_config as cfg
from io_utils import imread_u, imwrite_u, OUTPUT_DIR, ensure_dirs

# --- Trạng thái của một câu ---
CHAC = "chac"
TRONG = "trong"
KHONG_CHAC = "khong_chac"

# --- Ngưỡng quyết định (đo trên bộ ảnh mẫu: contrast ô đậm ~0.8, ô mờ ~0.33, ô trống < 0.07;
#     ratio ô đậm >= 0.71, ô mờ >= 0.56, ô trống <= 0.12 vì có chữ A/B/C/D in sẵn) ---
DARK_CONTRAST = 0.55       # độ tương phản >= ngưỡng này: nét tô ĐẬM (chắc chắn)
FAINT_CONTRAST = 0.15      # từ ngưỡng này tới DARK_CONTRAST: nét tô MỜ (không chắc)
FILL_THRESHOLD = 0.45      # tỷ lệ diện tích có mực tối thiểu để một ô đậm được tính là "đã tô"
FAINT_FILL = 0.42          # diện tích có mực từ mức này (dù nhạt / tô dở) cũng coi là có dấu vết

REL_DARK = 0.64            # đậm nếu >= 64% mức đậm điển hình của chính tờ phiếu
REF_MIN_CONTRAST = 0.45    # nét có contrast >= mức này mới dùng để tính mức đậm của tờ
MIN_REF_MARKS = 5          # cần ít nhất ngần này nét rõ thì mới dùng ngưỡng tương đối
DARK_FLOOR = 0.38          # ngưỡng đậm không bao giờ thấp hơn mức này
DETECT_MAX_SIDE = 1600     # thu nhỏ ảnh về cạnh dài tối đa này khi dò 4 đỉnh


# ---------------------------------------------------------------------------
# (0) NHẬN ẢNH THEO MÃ ĐỀ  (FR-01)
# ---------------------------------------------------------------------------
class ChuaChonMaDe(ValueError):
    """Ném ra khi người dùng chưa chọn mã đề hoặc mã đề không tồn tại."""


def cham_phieu(image_path, ma_de, save_debug=True):
    """
    Điểm vào chính theo SRS: nhận MỘT ảnh của MỘT mã đề.
    Từ chối (ChuaChonMaDe) khi chưa chọn mã đề hoặc mã đề không có trong ma_de/.
    """
    import ma_de as md
    if not ma_de or not str(ma_de).strip():
        raise ChuaChonMaDe("Chưa chọn mã đề. Hãy chọn mã đề trước khi đưa ảnh vào.")
    de = md.load(ma_de)
    if de is None:
        raise ChuaChonMaDe(f"Mã đề '{ma_de}' không tồn tại trong thư mục ma_de/.")
    if de["so_cau"] != cfg.NUM_QUESTIONS:
        raise ChuaChonMaDe(
            f"Mã đề {ma_de} có {de['so_cau']} câu, mẫu phiếu chỉ có {cfg.NUM_QUESTIONS} câu.")
    res = grade_sheet(image_path, save_debug=save_debug)
    res["ma_de"] = de["ma_de"]
    return res


# ---------------------------------------------------------------------------
# (1) TIỀN XỬ LÝ
# ---------------------------------------------------------------------------
def preprocess(gray):
    """Làm mờ nhẹ rồi nhị phân thích nghi (adaptive) để chịu ánh sáng không đều."""
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    binary = cv2.adaptiveThreshold(
        blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV, 41, 10)
    return binary


# ---------------------------------------------------------------------------
# (2) PHÁT HIỆN 4 ĐỈNH (4 ô vuông đen ở 4 góc)
# ---------------------------------------------------------------------------
def _order_corners(pts):
    """Sắp xếp 4 điểm theo thứ tự TL, TR, BR, BL."""
    pts = np.array(pts, dtype=np.float32)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    tl = pts[np.argmin(s)]
    br = pts[np.argmax(s)]
    tr = pts[np.argmin(d)]
    bl = pts[np.argmax(d)]
    return np.float32([tl, tr, br, bl])


# Hình học chuẩn của bộ 4 đỉnh (để nhận ra đúng 4 ô vuông của phiếu giữa các vật khác)
_MK_W = cfg.MARKER_CENTERS[1][0] - cfg.MARKER_CENTERS[0][0]     # khoảng cách ngang 2 tâm
_MK_H = cfg.MARKER_CENTERS[3][1] - cfg.MARKER_CENTERS[0][1]     # khoảng cách dọc 2 tâm
_MK_ASPECT = _MK_W / float(_MK_H)                                 # ~0.70
_MK_SIDE_RATIO = cfg.MARKER_SIZE / ((_MK_W + _MK_H) / 2.0)        # cạnh ô / cạnh khung ~0.06


def _square_candidates(binary):
    """Các contour đen, đặc, gần VUÔNG (xấp xỉ đa giác 4 đỉnh, lồi)."""
    h, w = binary.shape
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    img_area = h * w
    out = []
    for c in contours:
        area = cv2.contourArea(c)
        if area < img_area * 0.00008 or area > img_area * 0.05:
            continue
        (_, _), (rw, rh), _ = cv2.minAreaRect(c)     # hình chữ nhật bao XOAY theo ô
        if min(rw, rh) <= 0 or max(rw, rh) / min(rw, rh) > 1.6:
            continue
        if area / float(rw * rh) < 0.75:             # độ "đặc" (đúng cả khi phiếu nghiêng)
            continue
        approx = cv2.approxPolyDP(c, 0.06 * cv2.arcLength(c, True), True)
        if len(approx) != 4 or not cv2.isContourConvex(approx):
            continue                                  # loại vết bẩn / hình méo
        # Hình tròn (ô đã tô, cốc) cũng bị xấp xỉ thành 4 đỉnh, nhưng diện tích thật
        # lớn hơn tứ giác xấp xỉ ~1.57 lần; ô vuông thì ~1.0 (kể cả khi bị nghiêng).
        if not (0.85 < area / max(cv2.contourArea(approx), 1.0) < 1.25):
            continue
        M = cv2.moments(c)
        out.append((M["m10"] / M["m00"], M["m01"] / M["m00"], area))
    return out


def _quad_score(cands, idx):
    """Điểm của một bộ 4 ứng viên; None nếu không giống bộ 4 đỉnh của phiếu."""
    areas = [cands[i][2] for i in idx]
    if max(areas) > 3.0 * min(areas):                # 4 ô phải cùng cỡ
        return None
    q = _order_corners([(cands[i][0], cands[i][1]) for i in idx])
    if len({tuple(p) for p in q.tolist()}) < 4:
        return None
    if not cv2.isContourConvex(q.reshape(-1, 1, 2)):
        return None
    top, bot = np.linalg.norm(q[1] - q[0]), np.linalg.norm(q[2] - q[3])
    lef, rig = np.linalg.norm(q[3] - q[0]), np.linalg.norm(q[2] - q[1])
    if min(top, bot, lef, rig) <= 0:
        return None
    if max(top, bot) > 1.8 * min(top, bot) or max(lef, rig) > 1.8 * min(lef, rig):
        return None                                   # méo phối cảnh quá mức
    aspect = (top + bot) / (lef + rig)
    if not (0.6 * _MK_ASPECT < aspect < 1.6 * _MK_ASPECT):
        return None                                   # khung không có tỉ lệ của phiếu
    side_ratio = np.sqrt(np.mean(areas)) / ((top + bot + lef + rig) / 4.0)
    if not (0.4 * _MK_SIDE_RATIO < side_ratio < 2.2 * _MK_SIDE_RATIO):
        return None                                   # ô quá to/nhỏ so với khung
    # 4 ô càng đều cỡ, tỉ lệ khung và cỡ ô càng sát mẫu thì điểm càng cao
    # (tránh chọn nhầm phím máy tính / ô gạch to hơn nằm cạnh phiếu)
    deu = min(areas) / float(max(areas))
    lech = abs(np.log(aspect / _MK_ASPECT)) + abs(np.log(side_ratio / _MK_SIDE_RATIO))
    return cv2.contourArea(q.reshape(-1, 1, 2)) * deu ** 2 * np.exp(-4.0 * lech)


def find_marker_quads(binary, top=12):
    """
    Tìm các bộ 4 ô vuông đen có thể là 4 góc phiếu, xếp theo độ tin cậy giảm dần.
      1) Lọc ứng viên: đen, đặc, hình VUÔNG (4 đỉnh, lồi).
      2) Xét mọi bộ 4 ứng viên, chỉ giữ bộ: 4 ô cùng cỡ, tạo tứ giác lồi có tỉ lệ
         giống khung phiếu và cỡ ô hợp với cỡ khung. Bộ diện tích lớn hơn đứng trước.
    Nhờ vậy không bị nhầm với điện thoại, sách, cốc... đặt cạnh phiếu khi chụp thật.
    Mỗi bộ trả về là 4 tâm theo thứ tự TL,TR,BR,BL.
    """
    from itertools import combinations
    binaries = binary if isinstance(binary, (list, tuple)) else [binary]
    cands = []
    for b in binaries:              # gộp ứng viên; trùng tâm thì giữ contour LỚN hơn
        for c in _square_candidates(b):         # (viền ngoài, không phải lõi rỗng)
            tol = 0.5 * np.sqrt(c[2])
            same = [k for k, o in enumerate(cands)
                    if abs(c[0] - o[0]) + abs(c[1] - o[1]) <= max(6.0, tol)]
            if not same:
                cands.append(c)
            elif c[2] > cands[same[0]][2]:
                cands[same[0]] = c
    if len(cands) < 4:
        raise RuntimeError(
            f"Chỉ tìm thấy {len(cands)} đỉnh (cần 4). "
            "Ảnh quá mờ/tối hoặc thiếu góc phiếu - hãy chụp lại cho thấy đủ 4 ô vuông đen.")
    cands = sorted(cands, key=lambda c: -c[2])[:36]   # giới hạn để xét tổ hợp nhanh
    scored = []
    for idx in combinations(range(len(cands)), 4):
        s = _quad_score(cands, idx)
        if s is not None:
            scored.append((s, idx))
    if not scored:
        raise RuntimeError(
            "Không tìm được bộ 4 ô vuông đen có hình dạng của phiếu. "
            "Hãy chụp lại cho thấy đủ 4 góc phiếu, không bị che/loá.")
    scored.sort(key=lambda t: -t[0])
    return [_order_corners([(cands[i][0], cands[i][1]) for i in idx])
            for _, idx in scored[:top]]


def find_markers(binary):
    """Bộ 4 đỉnh tin cậy nhất (TL,TR,BR,BL)."""
    return find_marker_quads(binary, top=1)[0]


def find_markers_scaled(gray, top=12):
    """
    Dò 4 đỉnh trên ảnh đã thu nhỏ (ảnh điện thoại thường 3000-4000 px), rồi đổi
    toạ độ về ảnh gốc. Trả về DANH SÁCH các bộ 4 đỉnh ứng viên (tốt nhất trước).
    """
    h, w = gray.shape[:2]
    scale = min(1.0, DETECT_MAX_SIDE / float(max(h, w)))
    small = gray if scale >= 1.0 else cv2.resize(
        gray, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    # 2 mức nhị phân: khối nhỏ (ảnh xa) + khối lớn (ô vuông to không bị "rỗng ruột")
    blur = cv2.GaussianBlur(small, (5, 5), 0)
    big = cv2.adaptiveThreshold(blur, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                cv2.THRESH_BINARY_INV, 151, 15)
    return [q / scale for q in find_marker_quads([preprocess(small), big], top=top)]


def markers_ok(warped, min_contrast=0.5):
    """
    Kiểm tra SAU KHI NẮN: 4 ô vuông đen phải nằm đúng chỗ trong khung chuẩn và
    đen hơn hẳn giấy xung quanh. Sai -> bộ 4 đỉnh đã chọn nhầm (vd. góc quá tối).
    """
    s = cfg.MARKER_SIZE / 2.0
    for (cx, cy) in cfg.MARKER_CENTERS:
        inner = warped[int(cy - s * 0.6):int(cy + s * 0.6), int(cx - s * 0.6):int(cx + s * 0.6)]
        y0, y1 = int(max(0, cy - s * 2.2)), int(cy + s * 2.2)
        x0, x1 = int(max(0, cx - s * 2.2)), int(cx + s * 2.2)
        around = warped[y0:y1, x0:x1].astype(np.float32)
        paper = float(np.percentile(around, 90))
        if paper <= 1 or (paper - float(np.median(inner))) / paper < min_contrast:
            return False
    return True


# ---------------------------------------------------------------------------
# (3) NẮN PHỐI CẢNH
# ---------------------------------------------------------------------------
def warp_to_template(gray, markers):
    """Đưa ảnh về đúng khung phiếu chuẩn (PAGE_W x PAGE_H)."""
    markers = np.float32(markers)
    # Ảnh điện thoại rất lớn: thu nhỏ trước (INTER_AREA) cho phiếu còn ~2 lần khung
    # chuẩn, tránh răng cưa/nhiễu khi warpPerspective lấy mẫu thưa.
    span = float(np.linalg.norm(markers[1] - markers[0]))
    target = 2.0 * (cfg.DST_MARKER_POINTS[1][0] - cfg.DST_MARKER_POINTS[0][0])
    if span > target:
        f = target / span
        gray = cv2.resize(gray, (max(1, int(gray.shape[1] * f)),
                                 max(1, int(gray.shape[0] * f))),
                          interpolation=cv2.INTER_AREA)
        markers = markers * f
    dst = np.float32(cfg.DST_MARKER_POINTS)   # TL,TR,BR,BL tâm mốc chuẩn
    M = cv2.getPerspectiveTransform(markers, dst)
    warped = cv2.warpPerspective(gray, M, (cfg.PAGE_W, cfg.PAGE_H),
                                 flags=cv2.INTER_LINEAR,
                                 borderValue=255)
    return warped


def _ink(warped, y0, y1):
    """Lượng mực trong một dải ngang của phiếu đã nắn (để đoán phiếu có bị ngược)."""
    band = warped[y0:y1, 60:cfg.PAGE_W - 60]
    b = cv2.adaptiveThreshold(band, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                              cv2.THRESH_BINARY_INV, 25, 15)
    return cv2.countNonZero(b)


def is_upside_down(warped):
    """
    Phần đầu phiếu (tiêu đề, họ tên, mã SV) luôn nhiều chữ; vùng dưới lưới câu hỏi
    luôn trống. Nếu ngược lại -> ảnh bị chụp ngược 180°.
    """
    last_row = cfg.FIRST_ROW_Y + (cfg.ROWS_PER_COL - 1) * cfg.ROW_GAP
    head = _ink(warped, 85, 200)
    tail = _ink(warped, cfg.PAGE_H - 200, cfg.PAGE_H - 85)
    return tail > head * 1.5 and last_row < cfg.PAGE_H - 200


# ---------------------------------------------------------------------------
# (4) ĐỌC Ô TÔ
# ---------------------------------------------------------------------------
INK_DARKNESS = 0.25        # một điểm ảnh tối hơn nền cục bộ >= 25% thì tính là "có mực"


def _bubble_masks(shape, center, radius):
    cx, cy = int(round(center[0])), int(round(center[1]))
    core = np.zeros(shape, dtype=np.uint8)
    cv2.circle(core, (cx, cy), int(radius * 0.72), 255, -1)   # lõi, tránh vòng in sẵn
    ring = np.zeros(shape, dtype=np.uint8)
    cv2.circle(ring, (cx, cy), int(radius * 1.9), 255, -1)
    cv2.circle(ring, (cx, cy), int(radius * 1.4), 0, -1)      # vành giấy quanh ô
    return core > 0, ring > 0


def measure_bubble(warped, center, radius):
    """
    Đo một ô trên ảnh xám đã nắn, SO VỚI NỀN GIẤY NGAY QUANH Ô (sáng_nền):
      ratio    = tỷ lệ điểm trong lõi ô tối hơn nền >= INK_DARKNESS  (diện tích có mực)
      contrast = (sáng_nền - trung_vị_lõi) / sáng_nền                  (độ ĐẬM của nét)
    Cả hai đều là tỉ số với nền cục bộ nên không phụ thuộc ảnh sáng hay tối (FR-05),
    tô kín đặc cũng không bị "rỗng ruột" như nhị phân thích nghi; nét bút chì nhạt
    cho contrast thấp rõ rệt (FR-04).
    """
    core, ring = _bubble_masks(warped.shape, center, radius)
    bg = float(np.median(warped[ring]))
    if bg <= 1:
        return 0.0, 0.0
    px = warped[core].astype(np.float32)
    darkness = (bg - px) / bg
    ratio = float(np.mean(darkness >= INK_DARKNESS))
    contrast = max(0.0, (bg - float(np.median(px))) / bg)
    return ratio, contrast


def sheet_dark_threshold(all_contrasts):
    """
    Ngưỡng 'đậm' cho RIÊNG tờ phiếu này. Bút chì thật nhạt hơn mực in và mỗi tờ
    đậm nhạt khác nhau, nên so với các nét tô rõ trên chính tờ đó:
      đậm  <=> contrast >= REL_DARK x (trung vị các nét tô rõ của tờ).
    Ảnh thật đo được: ô tô đậm >= 0.68 x mức tờ, ô tô mờ <= 0.56 x mức tờ.
    Cần ít nhất MIN_REF_MARKS nét rõ để lấy mức tờ; không đủ thì dùng ngưỡng cố định.
    Không bao giờ hạ dưới DARK_FLOOR (để tờ toàn nét mờ không bị chốt nhầm).
    """
    ro = [c for c in all_contrasts if c >= REF_MIN_CONTRAST]
    if len(ro) < MIN_REF_MARKS:
        return DARK_CONTRAST
    return min(DARK_CONTRAST, max(DARK_FLOOR, REL_DARK * float(np.median(ro))))


def classify_bubble(ratio, contrast, dark_thr=DARK_CONTRAST):
    """Phân loại 1 ô: 'dam' (tô đậm) | 'mo' (có dấu tô nhạt / tô dở) | '' (trống)."""
    if contrast >= dark_thr and ratio >= FILL_THRESHOLD:
        return "dam"
    if contrast >= FAINT_CONTRAST or ratio >= FAINT_FILL:
        return "mo"
    return ""


def decide(ratios, contrasts, dark_thr=DARK_CONTRAST):
    """
    Quyết định cho một câu. Trả về dict:
      trang_thai : CHAC | TRONG | KHONG_CHAC
      phuong_an  : 'A'..'D' khi CHAC, None khi khác
      goi_y      : phương án gợi ý cho người chấm khi KHONG_CHAC
      ly_do      : giải thích ngắn
    """
    kinds = [classify_bubble(r, c, dark_thr) for r, c in zip(ratios, contrasts)]
    dam = [k for k, t in enumerate(kinds) if t == "dam"]
    mo = [k for k, t in enumerate(kinds) if t == "mo"]
    best = int(np.argmax(contrasts))
    if len(dam) == 1 and not mo:
        return {"trang_thai": CHAC, "phuong_an": cfg.OPTIONS[dam[0]],
                "goi_y": cfg.OPTIONS[dam[0]], "ly_do": ""}
    if not dam and not mo:
        return {"trang_thai": TRONG, "phuong_an": None, "goi_y": None,
                "ly_do": "Không tô ô nào"}
    if len(dam) >= 2:
        ly_do = "Tô đậm " + "+".join(cfg.OPTIONS[k] for k in dam) + " (tô hơn 1 ô)"
    elif dam and mo:
        ly_do = (f"Tô đậm {cfg.OPTIONS[dam[0]]} nhưng có vết tô ở "
                 + "+".join(cfg.OPTIONS[k] for k in mo))
    else:
        ly_do = "Tô mờ/nhạt ở ô " + "+".join(cfg.OPTIONS[k] for k in mo)
    return {"trang_thai": KHONG_CHAC, "phuong_an": None,
            "goi_y": cfg.OPTIONS[best], "ly_do": ly_do}


def read_answers(warped):
    """
    Với ảnh đã nắn thẳng -> đọc từng câu.
    Trả về (answers, details, questions)
      answers[q]   = 'A'..'D' (chắc chắn) | None (trống) | '?' (không chắc)   [tương thích bản cũ]
      details[q]   = {phương án: tỷ lệ tô}
      questions[q] = kết quả decide() + 'ratio' + 'contrast' từng ô
    """
    warped = cv2.GaussianBlur(warped, (3, 3), 0)        # bớt nhiễu hạt của ảnh tối
    centers = cfg.get_bubble_centers()
    answers, details, questions = {}, {}, {}
    do = {q: [measure_bubble(warped, pt, cfg.BUBBLE_RADIUS) for pt in opts]
          for q, opts in centers.items()}
    dark_thr = sheet_dark_threshold([c for m in do.values() for _, c in m])
    for q, opts in centers.items():
        m = do[q]
        ratios = [r for r, _ in m]
        contrasts = [c for _, c in m]
        d = decide(ratios, contrasts, dark_thr)
        d["ratio"] = {cfg.OPTIONS[k]: round(ratios[k], 3) for k in range(len(opts))}
        d["contrast"] = {cfg.OPTIONS[k]: round(contrasts[k], 3) for k in range(len(opts))}
        questions[q] = d
        if d["trang_thai"] == CHAC:
            answers[q] = d["phuong_an"]
        elif d["trang_thai"] == TRONG:
            answers[q] = None
        else:
            answers[q] = "?"
        details[q] = d["ratio"]
    return answers, details, questions


# ---------------------------------------------------------------------------
# HÀM TỔNG HỢP
# ---------------------------------------------------------------------------
def grade_sheet(image_path, save_debug=True):
    """
    Chạy toàn bộ pipeline trên 1 ảnh (không kiểm tra mã đề - dùng cham_phieu()
    cho luồng chuẩn theo SRS). Trả về dict kết quả.
    Ném RuntimeError có thông báo rõ khi không tìm được vùng phiếu (FR-05:
    không bỏ phiếu mà không báo).
    """
    img = imread_u(image_path)
    if img is None:
        raise FileNotFoundError(f"Không đọc được ảnh: {image_path}")
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    markers = warped = None
    rotated = False
    for cand in find_markers_scaled(gray):          # thử lần lượt các bộ 4 đỉnh
        w = warp_to_template(gray, cand)
        if not markers_ok(w):
            continue
        rotated = is_upside_down(w)
        if rotated:                                  # chụp ngược -> đổi vai 4 đỉnh
            cand = cand[[2, 3, 0, 1]]
            w = warp_to_template(gray, cand)
        markers, warped = cand, w
        break
    if markers is None:
        raise RuntimeError(
            "Không xác định chắc chắn được vùng phiếu (4 ô vuông đen ở góc bị tối, "
            "loá hoặc bị che). Hãy chụp lại nơi đủ sáng, thấy rõ cả 4 góc.")
    answers, details, questions = read_answers(warped)

    vis_markers, vis_warped = _make_vis(img, markers, warped, questions)
    out_paths = {}
    if save_debug:
        ensure_dirs()
        base = os.path.splitext(os.path.basename(image_path))[0]
        p1 = os.path.join(OUTPUT_DIR, f"{base}__1_phat_hien_dinh.jpg")
        p2 = os.path.join(OUTPUT_DIR, f"{base}__2_ket_qua_doc.jpg")
        imwrite_u(p1, vis_markers)
        imwrite_u(p2, vis_warped)
        out_paths = {"markers_img": p1, "result_img": p2}

    return {
        "image": image_path,
        "markers": markers.tolist(),
        "rotated_180": rotated,
        "answers": answers,
        "details": details,
        "questions": questions,       # trạng thái + gợi ý từng câu (dùng cho FR-06)
        "so_khong_chac": sum(1 for d in questions.values()
                             if d["trang_thai"] == KHONG_CHAC),
        "vis_markers": vis_markers,   # ảnh gốc + 4 đỉnh (BGR)
        "vis_warped": vis_warped,     # ảnh nắn thẳng + ô đọc được (BGR)
        "warped": warped,             # ảnh nắn thẳng sạch (xám) - để người chấm xem lại
        "out_paths": out_paths,       # đường dẫn 2 ảnh đã lưu vào output/
    }


def _make_vis(orig, markers, warped, questions):
    """Tạo 2 ảnh minh hoạ (numpy BGR): xanh = chắc chắn, cam = KHÔNG CHẮC (gợi ý)."""
    vis = orig.copy()
    th = max(3, int(max(orig.shape[:2]) / 400))
    labels = ["TL", "TR", "BR", "BL"]
    for (px, py), lb in zip(markers, labels):
        cv2.circle(vis, (int(px), int(py)), 5 * th, (0, 0, 255), th)
        cv2.putText(vis, lb, (int(px) + 6 * th, int(py)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.25 * th, (0, 0, 255), th)

    warp_bgr = cv2.cvtColor(warped, cv2.COLOR_GRAY2BGR)
    centers = cfg.get_bubble_centers()
    for q, opts in centers.items():
        d = questions[q]
        for k, (x, y) in enumerate(opts):
            letter = cfg.OPTIONS[k]
            if d["trang_thai"] == CHAC and d["phuong_an"] == letter:
                cv2.circle(warp_bgr, (int(x), int(y)),
                           cfg.BUBBLE_RADIUS + 3, (0, 170, 0), 3)      # chốt: xanh lá
            elif d["trang_thai"] == KHONG_CHAC and d["goi_y"] == letter:
                cv2.circle(warp_bgr, (int(x), int(y)),
                           cfg.BUBBLE_RADIUS + 3, (0, 140, 255), 3)    # không chắc: cam
        if d["trang_thai"] == KHONG_CHAC:
            x0, y0 = opts[-1]
            cv2.putText(warp_bgr, "?", (int(x0) + 24, int(y0) + 8),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 140, 255), 2)
    return vis, warp_bgr


def _fmt(questions):
    parts = []
    for q in sorted(questions):
        d = questions[q]
        if d["trang_thai"] == CHAC:
            s = d["phuong_an"]
        elif d["trang_thai"] == TRONG:
            s = "(trong)"
        else:
            s = f"KHONG CHAC (goi y {d['goi_y']}: {d['ly_do']})"
        parts.append(f"Cau {q:>2}: {s}")
    return "\n".join(parts)


if __name__ == "__main__":
    from io_utils import MAU_DIR
    default = os.path.join(MAU_DIR, "05_phieu_nghieng_thieu_sang_to_mo.jpg")
    path = sys.argv[1] if len(sys.argv) > 1 else default
    ma = sys.argv[2] if len(sys.argv) > 2 else "DE01"
    res = cham_phieu(path, ma)
    print(f"Anh: {res['image']}   Ma de: {res['ma_de']}"
          + ("   (da tu lat 180 do)" if res["rotated_180"] else ""))
    print("4 dinh (TL,TR,BR,BL):")
    for lb, p in zip(["TL", "TR", "BR", "BL"], res["markers"]):
        print(f"   {lb}: ({p[0]:.0f}, {p[1]:.0f})")
    print("-" * 32)
    print(_fmt(res["questions"]))
    print("-" * 32)
    print(f"So cau KHONG CHAC can nguoi cham xac nhan: {res['so_khong_chac']}")
    for p in res["out_paths"].values():
        print("Da luu:", p)
