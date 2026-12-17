# -*- coding: utf-8 -*-
"""
danh_gia_anh_that.py  --  ĐO BỘ ẢNH IN + CHỤP THẬT (việc tuần 7 thầy giao)
=========================================================================
Chấm hàng loạt mọi ảnh trong  anh_that/anh/  và so với cách tô THẬT của từng tờ
phiếu ghi trong  anh_that/phieu_to.csv . Xuất:
    anh_that/ket_qua_danh_gia.csv   - từng ảnh: tìm 4 đỉnh?, đúng trạng thái, chốt sai, ...
    anh_that/BANG_KET_QUA.md        - bảng tổng hợp theo điều kiện chụp (dán vào báo cáo)
    anh_that/ket_qua/               - ảnh minh hoạ 4 đỉnh + ô đọc được của từng ảnh

QUY ƯỚC
-------
1) Tên ảnh:   <ma_phieu>_<dieu_kien>_<stt>.jpg       ví dụ  P01_nghieng_2.jpg
   dieu_kien gợi ý: thang, nghieng, toi, den_vang, bong_do, xa, nguoc, loa
2) anh_that/phieu_to.csv : mỗi tờ phiếu đã tô 1 dòng
       ma_phieu, ma_de, 1, 2, ..., 20
   Giá trị mỗi câu:  A..D = tô ĐẬM ô đó        -> máy phải chốt đúng
                     a..d = tô MỜ/nhạt ô đó    -> máy phải báo KHÔNG CHẮC
                     AB   = tô 2 ô             -> máy phải báo KHÔNG CHẮC
                     (để trống) = không tô     -> máy phải báo trống

Chạy (trong thư mục app):   python danh_gia_anh_that.py
"""
import csv
import os
import sys
from collections import OrderedDict, defaultdict

import sheet_config as cfg
from io_utils import ANH_THAT_DIR, imwrite_u
from omr_grader import cham_phieu, CHAC, TRONG, KHONG_CHAC

ANH_DIR = os.path.join(ANH_THAT_DIR, "anh")
PHIEU_TO = os.path.join(ANH_THAT_DIR, "phieu_to.csv")
KQ_DIR = os.path.join(ANH_THAT_DIR, "ket_qua")
EXTS = (".jpg", ".jpeg", ".png", ".bmp", ".heic")

# Kế hoạch tô 4 tờ phiếu mẫu (tạo sẵn phieu_to.csv nếu chưa có)
KE_HOACH = OrderedDict([
    ("P01", "ACBDA BCDAC DBACB DABCD"),     # tô đậm toàn bộ = đáp án DE01
    ("P02", "BDAC_ CABD_ ACDBB CADBA"),     # đậm, có 2 câu bỏ trống (_)
    ("P03", "AcBDa BCDAC dBACb DABCD"),     # 5 câu tô MỜ (chữ thường)
    ("P04", "ACBDA [BC]CDAC DB[AD]CB DAB[CD]D"),  # 3 câu tô 2 ô
])


def _parse_plan(s):
    out, i, s = [], 0, s.replace(" ", "")
    while i < len(s):
        if s[i] == "[":
            j = s.index("]", i)
            out.append(s[i + 1:j])
            i = j + 1
        else:
            out.append("" if s[i] == "_" else s[i])
            i += 1
    assert len(out) == cfg.NUM_QUESTIONS, (s, len(out))
    return out


def tao_mau_phieu_to():
    os.makedirs(ANH_DIR, exist_ok=True)
    if os.path.exists(PHIEU_TO):
        return False
    with open(PHIEU_TO, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["ma_phieu", "ma_de"] + [str(q) for q in range(1, cfg.NUM_QUESTIONS + 1)])
        for ma, plan in KE_HOACH.items():
            w.writerow([ma, "DE01"] + _parse_plan(plan))
    return True


def doc_phieu_to():
    """{ma_phieu: (ma_de, {q: (trang_thai_mong_doi, phuong_an)})}"""
    res = {}
    with open(PHIEU_TO, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            exp = {}
            for q in range(1, cfg.NUM_QUESTIONS + 1):
                v = (r.get(str(q)) or "").strip()
                if not v:
                    exp[q] = (TRONG, None)
                elif len(v) == 1 and v in cfg.OPTIONS:
                    exp[q] = (CHAC, v)
                else:                          # chữ thường (mờ) hoặc >= 2 ô
                    exp[q] = (KHONG_CHAC, None)
            res[r["ma_phieu"].strip()] = (r["ma_de"].strip(), exp)
    return res


def danh_gia():
    if tao_mau_phieu_to():
        print(f"Da tao file mau {PHIEU_TO} (ke hoach to 4 to phieu P01-P04).")
    phieu = doc_phieu_to()
    # đọc cả ảnh trong thư mục con (mỗi thư mục = một điều kiện chụp)
    anh = []
    for goc, _, files in os.walk(ANH_DIR):
        for f in files:
            if f.lower().endswith(EXTS):
                anh.append(os.path.relpath(os.path.join(goc, f), ANH_DIR))
    anh.sort()
    if not anh:
        print(f"Chua co anh nao trong {ANH_DIR}. Xem HUONG_DAN_ANH_THAT.md.")
        return 1
    os.makedirs(KQ_DIR, exist_ok=True)

    rows = []
    for rel in anh:
        f = os.path.basename(rel)
        thu_muc = os.path.dirname(rel)
        parts = os.path.splitext(f)[0].split("_")
        ma_phieu = parts[0]
        if thu_muc:                      # điều kiện lấy theo tên thư mục con
            dk = thu_muc.replace(os.sep, "/")
        else:
            dk = "_".join(parts[1:-1]) if len(parts) > 2 else (parts[1] if len(parts) == 2 else "?")
        r = OrderedDict(anh=f, ma_phieu=ma_phieu, dieu_kien=dk, tim_dinh="", lat_180="",
                        dung_trang_thai="", chot_sai=0, bo_sot_khong_chac=0,
                        bao_khong_chac_thua=0, ghi_chu="")
        if ma_phieu not in phieu:
            r["ghi_chu"] = "ma phieu khong co trong phieu_to.csv"
            rows.append(r)
            continue
        ma_de, exp = phieu[ma_phieu]
        try:
            res = cham_phieu(os.path.join(ANH_DIR, rel), ma_de, save_debug=False)
        except Exception as e:
            r.update(tim_dinh="LOI", ghi_chu=str(e))
            rows.append(r)
            continue
        base = os.path.splitext(f)[0]
        imwrite_u(os.path.join(KQ_DIR, base + "__1_dinh.jpg"), res["vis_markers"])
        imwrite_u(os.path.join(KQ_DIR, base + "__2_doc.jpg"), res["vis_warped"])
        dung, sai = 0, []
        for q in range(1, cfg.NUM_QUESTIONS + 1):
            d = res["questions"][q]
            got, e = (d["trang_thai"], d["phuong_an"]), exp[q]
            if got == e:
                dung += 1
                continue
            sai.append(f"C{q}:{e[1] or e[0]}->{got[1] or got[0]}")
            if got[0] == CHAC:
                r["chot_sai"] += 1             # nghiêm trọng: tự chốt sai
            elif e[0] == KHONG_CHAC:
                r["bo_sot_khong_chac"] += 1
            elif got[0] == KHONG_CHAC:
                r["bao_khong_chac_thua"] += 1  # an toàn: người chấm sẽ xác nhận
        r.update(tim_dinh="OK", lat_180="co" if res["rotated_180"] else "",
                 dung_trang_thai=dung, ghi_chu=" ".join(sai))
        rows.append(r)

    out_csv = os.path.join(ANH_THAT_DIR, "ket_qua_danh_gia.csv")
    with open(out_csv, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # --- tổng hợp theo điều kiện chụp ---
    g = defaultdict(lambda: [0, 0, 0, 0, 0])   # so_anh, tim_dinh_ok, dung, tong_cau, chot_sai
    for r in rows:
        for key in (r["dieu_kien"], "TONG"):
            t = g[key]
            t[0] += 1
            if r["tim_dinh"] == "OK":
                t[1] += 1
                t[2] += r["dung_trang_thai"]
                t[3] += cfg.NUM_QUESTIONS
                t[4] += r["chot_sai"]
    lines = ["| Điều kiện chụp | Số ảnh | Tìm đủ 4 đỉnh | Câu đúng trạng thái | Tỉ lệ | Chốt sai |",
             "|---|---:|---:|---:|---:|---:|"]
    for k in sorted(g, key=lambda x: (x == "TONG", x)):
        n, ok, d, tc, cs = g[k]
        tl = f"{100.0 * d / tc:.1f}%" if tc else "-"
        name = "**Tổng**" if k == "TONG" else k
        lines.append(f"| {name} | {n} | {ok}/{n} | {d}/{tc} | {tl} | {cs} |")
    md = os.path.join(ANH_THAT_DIR, "BANG_KET_QUA.md")
    with open(md, "w", encoding="utf-8") as fh:
        fh.write("# Kết quả đo trên ảnh in + chụp thật\n\n" + "\n".join(lines) + "\n\n"
                 "- *Câu đúng trạng thái*: chốt đúng phương án / báo không chắc / trống đúng như cách tô.\n"
                 "- *Chốt sai*: máy tự chốt một phương án sai - lỗi nghiêm trọng nhất, mục tiêu = 0.\n")
    print("\n".join(lines))
    print(f"\nChi tiet tung anh: {out_csv}\nBang cho bao cao: {md}\nAnh minh hoa: {KQ_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(danh_gia())
