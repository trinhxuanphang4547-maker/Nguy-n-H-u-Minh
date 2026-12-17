# -*- coding: utf-8 -*-
"""
luot_cham.py  --  XÁC NHẬN + XUẤT ĐIỂM (phần việc của Trịnh Xuân Phạng)
=====================================================================
Đáp ứng SRS-TTTN-V1:
  FR-06  Xác nhận   : còn câu KHÔNG CHẮC thì lệnh xuất bị CHẶN cho đến khi người chấm
                      xác nhận từng câu (chọn A/B/C/D) hoặc BỎ câu đó.
  FR-07  CSV        : có mã thí sinh mẫu, mã đề, phương án từng câu đã chốt.
  FR-08  Moodle XML : mở được (XML hợp lệ) và có CÙNG SỐ CÂU đã chốt với CSV.
  DR-03  Kết quả câu: ảnh, số câu, phương án hoặc không chắc, đã xác nhận hay chưa.
  DR-04  Lượt xuất  : thời điểm, số câu, định dạng  -> ghi vào output/lich_su_xuat.csv
  NFR-02 Không ghi LMS: module KHÔNG có địa chỉ/kết nối Moodle nào, chỉ ghi file.
  NFR-04 Khớp tệp   : sau khi ghi, đọc lại 2 file và so số câu; lệch -> báo lỗi.

"Câu đã chốt" = câu có phương án A/B/C/D, do máy đọc CHẮC CHẮN hoặc người chấm xác nhận.
Câu trống và câu người chấm BỎ không được xuất (DR-03: "xuất chỉ lấy câu đã chốt").

Định dạng Moodle XML dùng đúng cấu trúc của chức năng "Import grades -> XML file"
của Moodle:  <results><result><assignment/><student/><score/><feedback/></result>...</results>
Mỗi câu đã chốt là một <result> với assignment = "<ma_de>-C<so_cau>".
Đợt thực tập này KHÔNG nhập file vào Moodle (ngoài phạm vi SRS 1.2).

Ví dụ:
    from omr_grader import cham_phieu
    from luot_cham import LuotCham
    lc = LuotCham(cham_phieu("anh.jpg", "DE01"), ma_thi_sinh="TS001")
    lc.cau_chua_xac_nhan()          # -> [5, 11, 18]
    lc.xac_nhan(5, "A"); lc.xac_nhan(11, "D"); lc.bo_cau(18)
    lc.xuat("output/")              # -> {'csv': ..., 'xml': ..., 'so_cau': 18}
"""
import csv
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime

import ma_de as md
import sheet_config as cfg
from io_utils import OUTPUT_DIR

CHAC, TRONG, KHONG_CHAC = "chac", "trong", "khong_chac"

NGUON_MAY = "may_doc"            # máy đọc chắc chắn
NGUON_NGUOI = "nguoi_cham"       # người chấm xác nhận
LICH_SU = "lich_su_xuat.csv"

_MA_TS_HOP_LE = re.compile(r"^[A-Za-z0-9_\-]{1,30}$")


class XuatBiChan(Exception):
    """FR-06: còn câu chưa xác nhận (hoặc thiếu thông tin) nên không được xuất."""


class TepKhongKhop(Exception):
    """NFR-04: số câu trong CSV và Moodle XML của cùng một lượt không bằng nhau."""


class LuotCham:
    """Một lượt chấm = 1 ảnh + 1 mã đề + 1 mã thí sinh mẫu (SRS 2.3)."""

    def __init__(self, ket_qua, ma_thi_sinh=""):
        if not ket_qua.get("ma_de"):
            raise ValueError("Kết quả chưa gắn mã đề (dùng omr_grader.cham_phieu).")
        self.anh = ket_qua["image"]
        self.ma_de = ket_qua["ma_de"]
        self.ma_thi_sinh = ma_thi_sinh
        de = md.load(self.ma_de)
        self.dap_an = de["dap_an"] if de else {}
        # DR-03: trạng thái từng câu
        self.cau = {}
        for q, d in ket_qua["questions"].items():
            self.cau[int(q)] = {
                "trang_thai": d["trang_thai"],
                "phuong_an": d["phuong_an"],          # đã chốt (None nếu chưa)
                "goi_y": d.get("goi_y"),
                "ly_do": d.get("ly_do", ""),
                "da_xac_nhan": d["trang_thai"] != KHONG_CHAC,
                "bo": False,
                "nguon": NGUON_MAY if d["trang_thai"] == CHAC else "",
            }

    # ---------- FR-06: xác nhận ----------
    def cau_chua_xac_nhan(self):
        return sorted(q for q, c in self.cau.items() if not c["da_xac_nhan"])

    def xac_nhan(self, q, phuong_an):
        """Người chấm chốt phương án cho một câu không chắc (hoặc sửa câu bất kỳ)."""
        if phuong_an not in cfg.OPTIONS:
            raise ValueError(f"Phương án phải là một trong {cfg.OPTIONS}")
        c = self.cau[int(q)]
        c.update(phuong_an=phuong_an, da_xac_nhan=True, bo=False, nguon=NGUON_NGUOI)

    def bo_cau(self, q):
        """Người chấm quyết định BỎ câu (để trống) -> không xuất câu này."""
        c = self.cau[int(q)]
        c.update(phuong_an=None, da_xac_nhan=True, bo=True, nguon=NGUON_NGUOI)

    def ly_do_chan(self):
        """Trả về danh sách lý do đang chặn xuất (rỗng = được xuất)."""
        ly_do = []
        con = self.cau_chua_xac_nhan()
        if con:
            ly_do.append("Còn %d câu KHÔNG CHẮC chưa xác nhận: %s"
                         % (len(con), ", ".join(map(str, con))))
        if not self.ma_thi_sinh:
            ly_do.append("Chưa nhập mã thí sinh mẫu.")
        elif not _MA_TS_HOP_LE.match(self.ma_thi_sinh):
            ly_do.append("Mã thí sinh chỉ gồm chữ không dấu, số, '_' hoặc '-' (tối đa 30 ký tự).")
        return ly_do

    def co_the_xuat(self):
        return not self.ly_do_chan()

    # ---------- dữ liệu xuất ----------
    def cau_da_chot(self):
        """[(so_cau, phuong_an, nguon)] chỉ gồm câu có phương án A-D."""
        return [(q, c["phuong_an"], c["nguon"]) for q, c in sorted(self.cau.items())
                if c["da_xac_nhan"] and c["phuong_an"] in cfg.OPTIONS]

    def _dung(self, q, pa):
        dung = self.dap_an.get(q)
        if dung is None:
            return ""
        return 1 if pa == dung else 0

    def ten_tep(self):
        return f"{self.ma_de}_{self.ma_thi_sinh}"

    # ---------- FR-07: CSV ----------
    def ghi_csv(self, path):
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["ma_thi_sinh", "ma_de", "cau", "phuong_an", "dap_an",
                        "diem", "nguon"])
            for q, pa, nguon in self.cau_da_chot():
                w.writerow([self.ma_thi_sinh, self.ma_de, q, pa,
                            self.dap_an.get(q, ""), self._dung(q, pa), nguon])
        return path

    # ---------- FR-08: Moodle XML ----------
    def ghi_moodle_xml(self, path):
        root = ET.Element("results")
        root.append(ET.Comment(
            f" OMR Nhom 19 | ma_de={self.ma_de} | anh={os.path.basename(self.anh)} "
            f"| xuat luc {datetime.now():%Y-%m-%d %H:%M:%S} | KHONG nhap vao Moodle dang day "))
        for q, pa, nguon in self.cau_da_chot():
            r = ET.SubElement(root, "result")
            ET.SubElement(r, "assignment").text = f"{self.ma_de}-C{q:02d}"
            ET.SubElement(r, "student").text = self.ma_thi_sinh
            ET.SubElement(r, "score").text = str(self._dung(q, pa) if self.dap_an else 0)
            ET.SubElement(r, "feedback").text = f"Chon {pa} ({nguon})"
        ET.indent(root)
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
        return path

    # ---------- NFR-04: kiểm tra khớp ----------
    @staticmethod
    def dem_cau_csv(path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            return sum(1 for _ in csv.DictReader(f))

    @staticmethod
    def dem_cau_xml(path):
        return len(ET.parse(path).getroot().findall("result"))   # parse lỗi -> ném lỗi

    # ---------- xuất cả lượt ----------
    def xuat(self, thu_muc=OUTPUT_DIR):
        """
        Xuất CSV + Moodle XML của lượt chấm vào thư mục. Bị chặn (XuatBiChan) nếu
        còn câu chưa xác nhận. Sau khi ghi thì đọc lại để so số câu (NFR-04) và
        ghi một dòng lịch sử lượt xuất (DR-04).
        """
        ly_do = self.ly_do_chan()
        if ly_do:
            raise XuatBiChan("\n".join(ly_do))
        os.makedirs(thu_muc, exist_ok=True)
        p_csv = self.ghi_csv(os.path.join(thu_muc, self.ten_tep() + ".csv"))
        p_xml = self.ghi_moodle_xml(os.path.join(thu_muc, self.ten_tep() + "_moodle.xml"))
        n_csv, n_xml = self.dem_cau_csv(p_csv), self.dem_cau_xml(p_xml)
        n_chot = len(self.cau_da_chot())
        if not (n_csv == n_xml == n_chot):
            raise TepKhongKhop(f"CSV {n_csv} câu, XML {n_xml} câu, đã chốt {n_chot} câu - không khớp.")
        self._ghi_lich_su(thu_muc, n_csv, p_csv, p_xml)
        return {"csv": p_csv, "xml": p_xml, "so_cau": n_csv,
                "diem": sum(self._dung(q, pa) or 0 for q, pa, _ in self.cau_da_chot()),
                "so_cau_de": len(self.dap_an)}

    def _ghi_lich_su(self, thu_muc, so_cau, p_csv, p_xml):
        path = os.path.join(thu_muc, LICH_SU)
        moi = not os.path.exists(path)
        with open(path, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            if moi:
                w.writerow(["thoi_diem", "ma_de", "ma_thi_sinh", "anh",
                            "so_cau", "dinh_dang", "tep"])
            t = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            for fmt, p in (("CSV", p_csv), ("Moodle XML", p_xml)):
                w.writerow([t, self.ma_de, self.ma_thi_sinh, os.path.basename(self.anh),
                            so_cau, fmt, os.path.basename(p)])
