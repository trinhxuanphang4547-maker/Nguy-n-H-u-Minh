# -*- coding: utf-8 -*-
"""
run_demo.py
-----------
Chạy demo ở chế độ DÒNG LỆNH (không giao diện), đo theo tiêu chí nghiệm thu SRS 4.1:
  1) Sinh mẫu phiếu trống + bộ ảnh mẫu + mã đề DE01
  2) Đọc TẤT CẢ ảnh mẫu, so với kết quả mong đợi:
       - câu tô đậm   -> phải chốt ĐÚNG phương án
       - câu tô mờ / tô 2 ô -> phải là KHÔNG CHẮC (không được tự chốt - FR-04)
       - câu bỏ trống -> phải là trống
     Chỉ tiêu quan trọng nhất: "chốt sai" = 0.
  3) Chạy thử luồng xác nhận + xuất (FR-06/07/08) trên ảnh khó nhất.

Chạy:  python run_demo.py
"""
import os
import sys

import sheet_config as cfg
from io_utils import MAU_DIR, OUTPUT_DIR, imwrite_u, TEMPLATE_DIR, ensure_dirs
from generate_sheet import build_sheet
from make_test_photo import generate_all, CASES, expected_states, MA_DE_MAU
from omr_grader import cham_phieu, CHAC, KHONG_CHAC
from luot_cham import LuotCham, XuatBiChan


def prepare():
    ensure_dirs()
    imwrite_u(os.path.join(TEMPLATE_DIR, "mau_phieu_trong.png"), build_sheet())
    print("[1] Mau phieu trong  -> mau_phieu/mau_phieu_trong.png")
    print("    Sinh anh thu     -> input/anh_mau_mo_phong/   (ma de mau: ma_de/%s.json)" % MA_DE_MAU)
    generate_all()
    print()


def evaluate(name):
    """So kết quả máy đọc với kết quả mong đợi của một ảnh mẫu."""
    res = cham_phieu(os.path.join(MAU_DIR, name), MA_DE_MAU, save_debug=True)
    exp = expected_states(name)
    dung = chot_sai = co_dung = 0
    loi = []
    for q in range(1, cfg.NUM_QUESTIONS + 1):
        d = res["questions"][q]
        got = (d["trang_thai"], d["phuong_an"])
        if got == exp[q]:
            dung += 1
        else:
            loi.append((q, exp[q], got))
            if d["trang_thai"] == CHAC:          # máy tự chốt mà lẽ ra không được
                chot_sai += 1
        if exp[q][0] == KHONG_CHAC and d["trang_thai"] == KHONG_CHAC:
            co_dung += 1
    return res, dung, chot_sai, co_dung, loi


def demo_xuat(res):
    """FR-06 -> FR-07 -> FR-08 trên một kết quả có câu không chắc."""
    lc = LuotCham(res, ma_thi_sinh="TS001")
    print(f"    Cau KHONG CHAC: {lc.cau_chua_xac_nhan()}")
    try:
        lc.xuat(OUTPUT_DIR)
        print("    !!! LOI: xuat duoc khi chua xac nhan")
        return False
    except XuatBiChan as e:
        print(f"    Thu xuat truoc khi xac nhan -> BI CHAN (dung FR-06): {e}")
    con = lc.cau_chua_xac_nhan()
    for q in con[:-1]:                       # chốt theo gợi ý, câu cuối thì BỎ
        lc.xac_nhan(q, res["questions"][q]["goi_y"])
    if con:
        lc.bo_cau(con[-1])
    print(f"    Nguoi cham: chot {con[:-1]} theo goi y, BO cau {con[-1:]}")
    out = lc.xuat(OUTPUT_DIR)
    print(f"    Da xuat: {os.path.basename(out['csv'])}, {os.path.basename(out['xml'])}")
    print(f"    So cau CSV = so cau XML = {out['so_cau']} (NFR-04 khop)  |  "
          f"diem theo dap an mau: {out['diem']}/{out['so_cau_de']}")
    return True


def main():
    print("=" * 74)
    print("  OMR - Cham phieu trac nghiem tu anh  (Nhom 19, SRS-TTTN-V1)")
    print("=" * 74)
    prepare()

    print("[2] Doc tung anh mau va so voi ket qua mong doi:")
    line = "    +" + "-" * 40 + "+----------+----------+-----------+"
    print(line)
    print("    | Truong hop (anh input)                 | Dung TT  | Chot sai | Co khong  |")
    print("    |                                        | (/20)    | (phai 0) | chac dung |")
    print(line)
    ok = True
    results = {}
    for name in CASES:
        res, dung, chot_sai, co_dung, loi = evaluate(name)
        results[name] = res
        n_exp = sum(1 for t, _ in expected_states(name).values() if t == KHONG_CHAC)
        ok = ok and not loi
        print(f"    | {name:<38} | {dung:>2}/20    | {chot_sai:>5}    | {co_dung:>3}/{n_exp:<3}   |")
        for q, e, g in loi:
            print(f"    |    -> Cau {q}: mong doi {e}, may tra {g}")
    print(line)
    print("    Dung TT  = so cau may tra dung trang thai (chot dung phuong an / khong chac / trong)")
    print("    Chot sai = so cau may TU CHOT ma le ra phai khac -> loi nghiem trong nhat\n")

    print("[3] Luong xac nhan + xuat diem tren anh 05 (FR-06, FR-07, FR-08):")
    ok = demo_xuat(results["05_phieu_nghieng_thieu_sang_to_mo.jpg"]) and ok
    print(f"\n[4] Anh ket qua, CSV, XML, lich_su_xuat.csv: {OUTPUT_DIR}")
    print("=" * 74)
    print("  KET LUAN:", "DAT tat ca" if ok else "CO LOI - xem chi tiet o tren")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
