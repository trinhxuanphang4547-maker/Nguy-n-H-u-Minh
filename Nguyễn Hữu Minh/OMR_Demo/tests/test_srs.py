# -*- coding: utf-8 -*-
"""
test_srs.py  --  Kiểm thử tự động theo cột "Kiểm tra" của SRS-TTTN-V1
====================================================================
Mỗi lớp test ứng với một yêu cầu (FR/NFR). Chạy từ thư mục OMR_Demo:

    python -m unittest discover -s tests -v

Bộ ảnh mẫu (input/anh_mau_mo_phong/) được sinh lại trước khi test. Nhóm "Mô phỏng ảnh điện thoại"
tạo thêm ảnh 12 MP từ BẢN IN A4, đặt trên nền bàn có vật tối, có bóng đổ, nén JPEG,
xoay theo EXIF và chụp ngược - để thử các tình huống của ảnh chụp thật.
"""
import csv
import io
import os
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

import cv2                                   # noqa: E402
import numpy as np                           # noqa: E402

import sheet_config as cfg                   # noqa: E402
from generate_sheet import build_print_a4    # noqa: E402
from io_utils import MAU_DIR, imwrite_u    # noqa: E402
from luot_cham import LuotCham, XuatBiChan   # noqa: E402
from make_test_photo import (CASES, ANSWER_KEY, BLANK_QUESTIONS,  # noqa: E402
                             expected_states, generate_all, MA_DE_MAU)
from omr_grader import (cham_phieu, ChuaChonMaDe, CHAC, TRONG,  # noqa: E402
                        KHONG_CHAC)

_CACHE = {}


def grade(name):
    if name not in _CACHE:
        _CACHE[name] = cham_phieu(os.path.join(MAU_DIR, name), MA_DE_MAU, save_debug=False)
    return _CACHE[name]


def setUpModule():
    import contextlib
    with contextlib.redirect_stdout(io.StringIO()):
        generate_all()


def states(res):
    return {q: (d["trang_thai"], d["phuong_an"]) for q, d in res["questions"].items()}


# ---------------------------------------------------------------------------
class FR01_NhanAnh(unittest.TestCase):
    """FR-01: nhận ảnh của một mã đề, TỪ CHỐI khi chưa chọn mã đề."""
    img = os.path.join(MAU_DIR, "01_phieu_chuan_thang.jpg")

    def test_tu_choi_khi_chua_chon_ma_de(self):
        for ma in ("", "   ", None):
            with self.assertRaises(ChuaChonMaDe):
                cham_phieu(self.img, ma, save_debug=False)

    def test_tu_choi_ma_de_khong_ton_tai(self):
        with self.assertRaises(ChuaChonMaDe):
            cham_phieu(self.img, "DE99", save_debug=False)

    def test_nhan_anh_khi_co_ma_de(self):
        res = cham_phieu(self.img, MA_DE_MAU, save_debug=False)
        self.assertEqual(res["ma_de"], MA_DE_MAU)
        self.assertEqual(len(res["questions"]), cfg.NUM_QUESTIONS)


class FR02_CanChinh(unittest.TestCase):
    """FR-02: ảnh nghiêng trong bộ mẫu vẫn xác định được vùng phiếu."""

    def test_anh_nghieng(self):
        for name in ("02_phieu_nghieng.jpg", "05_phieu_nghieng_thieu_sang_to_mo.jpg"):
            res = grade(name)
            self.assertEqual(len(res["markers"]), 4, name)
            self.assertEqual(states(res), expected_states(name), name)


class FR03_DocO(unittest.TestCase):
    """FR-03: mỗi câu có một phương án hoặc cờ không chắc (hoặc trống)."""

    def test_moi_cau_co_ket_qua(self):
        for name in CASES:
            for q, d in grade(name)["questions"].items():
                if d["trang_thai"] == CHAC:
                    self.assertIn(d["phuong_an"], cfg.OPTIONS)
                else:
                    self.assertIn(d["trang_thai"], (TRONG, KHONG_CHAC))
                    self.assertIsNone(d["phuong_an"])

    def test_dung_tat_ca_anh_mau(self):
        for name in CASES:
            self.assertEqual(states(grade(name)), expected_states(name), name)

    def test_to_2_o_la_khong_chac(self):
        st = states(grade("06_phieu_to_2_o.jpg"))
        self.assertEqual(st[3][0], KHONG_CHAC)
        self.assertEqual(st[14][0], KHONG_CHAC)


class FR04_ToMo(unittest.TestCase):
    """FR-04: ô tô mờ bị đánh dấu KHÔNG CHẮC, không bị chốt thành phương án."""

    def test_phieu_to_mo_toan_bo(self):
        for q, (t, pa) in states(grade("04_phieu_to_mo.jpg")).items():
            if q in BLANK_QUESTIONS:
                self.assertEqual(t, TRONG)
            else:
                self.assertEqual(t, KHONG_CHAC, f"cau {q}")
                self.assertIsNone(pa)

    def test_goi_y_dung_o_da_to(self):
        res = grade("04_phieu_to_mo.jpg")
        for q, d in res["questions"].items():
            if q not in BLANK_QUESTIONS:
                self.assertEqual(d["goi_y"], ANSWER_KEY[q], f"cau {q}")


class FR05_ThieuSang(unittest.TestCase):
    """FR-05: ảnh thiếu sáng vẫn ra kết quả từng câu; không bỏ phiếu mà không báo."""

    def test_anh_thieu_sang(self):
        for name in ("03_phieu_thieu_sang.jpg", "05_phieu_nghieng_thieu_sang_to_mo.jpg"):
            self.assertEqual(states(grade(name)), expected_states(name), name)

    def test_anh_qua_toi_bao_loi_ro_rang(self):
        img = cv2.imread(os.path.join(MAU_DIR, "03_phieu_thieu_sang.jpg")) \
            if False else cv2.imdecode(np.fromfile(
                os.path.join(MAU_DIR, "03_phieu_thieu_sang.jpg"), np.uint8), 1)
        den = (img * 0.02).astype(np.uint8)            # gần như đen hoàn toàn
        d = tempfile.mkdtemp()
        try:
            p = os.path.join(d, "toi.jpg")
            imwrite_u(p, den)
            with self.assertRaises(RuntimeError) as cm:
                cham_phieu(p, MA_DE_MAU, save_debug=False)
            self.assertIn("đỉnh", str(cm.exception))
        finally:
            shutil.rmtree(d)


class FR06_XacNhan(unittest.TestCase):
    """FR-06: còn ô không chắc thì lệnh xuất bị chặn đến khi xác nhận hoặc bỏ câu."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.lc = LuotCham(grade("05_phieu_nghieng_thieu_sang_to_mo.jpg"), "TS001")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_bi_chan_khi_con_cau_khong_chac(self):
        self.assertEqual(self.lc.cau_chua_xac_nhan(), [5, 11, 18])
        with self.assertRaises(XuatBiChan):
            self.lc.xuat(self.tmp)
        self.assertEqual(os.listdir(self.tmp), [])      # không ghi tệp nào

    def test_van_chan_khi_moi_xac_nhan_mot_phan(self):
        self.lc.xac_nhan(5, "A")
        self.lc.xac_nhan(11, "D")
        with self.assertRaises(XuatBiChan):
            self.lc.xuat(self.tmp)

    def test_xuat_duoc_sau_khi_xac_nhan_hoac_bo(self):
        self.lc.xac_nhan(5, "A")
        self.lc.xac_nhan(11, "D")
        self.lc.bo_cau(18)
        out = self.lc.xuat(self.tmp)
        self.assertEqual(out["so_cau"], 18)             # 20 - câu 10 trống - câu 18 bỏ

    def test_chan_khi_thieu_ma_thi_sinh(self):
        lc = LuotCham(grade("01_phieu_chuan_thang.jpg"), "")
        with self.assertRaises(XuatBiChan):
            lc.xuat(self.tmp)

    def test_phuong_an_xac_nhan_phai_hop_le(self):
        with self.assertRaises(ValueError):
            self.lc.xac_nhan(5, "E")


class FR07_FR08_NFR04_Xuat(unittest.TestCase):
    """FR-07 CSV, FR-08 Moodle XML, NFR-04 hai tệp khớp số câu."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        lc = LuotCham(grade("05_phieu_nghieng_thieu_sang_to_mo.jpg"), "TS001")
        lc.xac_nhan(5, "A")
        lc.xac_nhan(11, "B")                            # người chấm chọn khác gợi ý
        lc.bo_cau(18)
        cls.lc, cls.out = lc, lc.xuat(cls.tmp)
        with open(cls.out["csv"], encoding="utf-8-sig", newline="") as f:
            cls.rows = list(csv.DictReader(f))
        cls.xml = ET.parse(cls.out["xml"]).getroot()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_csv_co_ma_ts_ma_de_phuong_an(self):
        self.assertTrue(self.rows)
        for r in self.rows:
            self.assertEqual(r["ma_thi_sinh"], "TS001")
            self.assertEqual(r["ma_de"], MA_DE_MAU)
            self.assertIn(r["phuong_an"], cfg.OPTIONS)
        cau = {int(r["cau"]): r for r in self.rows}
        self.assertNotIn(10, cau)                       # câu trống không xuất
        self.assertNotIn(18, cau)                       # câu bị bỏ không xuất
        self.assertEqual(cau[11]["phuong_an"], "B")     # theo xác nhận của người chấm
        self.assertEqual(cau[11]["nguon"], "nguoi_cham")
        self.assertEqual(cau[1]["nguon"], "may_doc")

    def test_xml_mo_duoc_dung_cau_truc_moodle(self):
        self.assertEqual(self.xml.tag, "results")
        for r in self.xml.findall("result"):
            for tag in ("assignment", "student", "score"):
                self.assertIsNotNone(r.find(tag), tag)
            self.assertTrue(re.match(r"^DE01-C\d\d$", r.find("assignment").text))

    def test_nfr04_so_cau_khop(self):
        self.assertEqual(len(self.rows), len(self.xml.findall("result")))
        self.assertEqual(len(self.rows), self.out["so_cau"])
        csv_cau = sorted(int(r["cau"]) for r in self.rows)
        xml_cau = sorted(int(r.find("assignment").text[-2:]) for r in self.xml.findall("result"))
        self.assertEqual(csv_cau, xml_cau)

    def test_dr04_ghi_lich_su_luot_xuat(self):
        with open(os.path.join(self.tmp, "lich_su_xuat.csv"), encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual({r["dinh_dang"] for r in rows}, {"CSV", "Moodle XML"})
        self.assertEqual({r["so_cau"] for r in rows}, {str(self.out["so_cau"])})


class NFR02_KhongGhiLMS(unittest.TestCase):
    """NFR-02: mã nguồn không chứa địa chỉ Moodle / không gọi mạng."""

    def test_khong_co_dia_chi_hay_thu_vien_mang(self):
        app = os.path.join(ROOT, "app")
        cam = re.compile(r"https?://|requests|urllib\.request|http\.client|socket")
        for f in os.listdir(app):
            if f.endswith(".py"):
                with open(os.path.join(app, f), encoding="utf-8") as fh:
                    self.assertIsNone(cam.search(fh.read()), f)


# ---------------------------------------------------------------------------
# Mô phỏng ảnh điện thoại (chuẩn bị cho ảnh chụp thật tuần 7)
# ---------------------------------------------------------------------------
def _phone_photo(seed=1, faint_q=(), upside_down=False, size=(4032, 3024)):
    """Tô bản in A4, đặt lên nền bàn có vật tối, nghiêng, bóng đổ, ảnh 12 MP."""
    rng = np.random.default_rng(seed)
    page = build_print_a4()
    H, W = page.shape[:2]
    k = min((W - 40) / cfg.PAGE_W, (H - 40) / cfg.PAGE_H)
    ox, oy = (W - int(round(cfg.PAGE_W * k))) // 2, (H - int(round(cfg.PAGE_H * k))) // 2
    for q, a in ANSWER_KEY.items():
        if q in BLANK_QUESTIONS:
            continue
        x, y = cfg.get_bubble_centers()[q][cfg.OPTIONS.index(a)]
        g = 170 if q in faint_q else 40
        for _ in range(60):
            dx, dy = rng.normal(0, 4.5 * k / 3, 2)
            cv2.circle(page, (int(ox + (x + dx) * k), int(oy + (y + dy) * k)),
                       int(4 * k), (g, g, g), -1)
    if upside_down:
        page = cv2.rotate(page, cv2.ROTATE_180)
    ph, pw = size[1], size[0]                       # ảnh dọc 3024 x 4032
    bg = np.full((pw, ph, 3), (95, 120, 150), np.uint8)
    bg = cv2.add(bg, rng.integers(0, 25, bg.shape, dtype=np.uint8))
    cv2.rectangle(bg, (30, 40), (420, 520), (25, 25, 25), -1)        # điện thoại đặt cạnh
    cv2.circle(bg, (ph - 250, pw - 300), 180, (30, 30, 40), -1)      # cốc cà phê
    s = 0.78 * min(ph / W, pw / H)
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    cx, cy = ph / 2, pw / 2
    w2, h2 = W * s / 2, H * s / 2
    dst = np.float32([[cx - w2 + 140, cy - h2 + 60], [cx + w2 - 60, cy - h2 + 160],
                      [cx + w2 - 10, cy + h2 - 40], [cx - w2 + 40, cy + h2 - 120]])
    M = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(page, M, (ph, pw))
    mask = cv2.warpPerspective(np.full((H, W), 255, np.uint8), M, (ph, pw))
    out = np.where(mask[..., None] > 0, warped, bg)
    yy, xx = np.mgrid[0:pw, 0:ph]                    # bóng đổ chéo + đèn vàng
    shade = np.clip(0.45 + 0.6 * (xx / ph) * 0.6 + 0.4 * (yy / pw), 0.35, 1.0)
    out = (out.astype(np.float32) * shade[..., None] * np.float32([0.8, 0.95, 1.0])).astype(np.uint8)
    out = cv2.GaussianBlur(out, (5, 5), 0)
    return out


class MoPhongAnhDienThoai(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def _save_jpg(self, img, name, exif_orientation=None):
        from PIL import Image
        p = os.path.join(self.tmp, name)
        im = Image.fromarray(img[:, :, ::-1])
        if exif_orientation:
            ex = Image.Exif()
            ex[0x0112] = exif_orientation
            im.save(p, quality=82, exif=ex)
        else:
            im.save(p, quality=82)
        return p

    def _expect(self, res, faint_q=()):
        for q, d in res["questions"].items():
            if q in BLANK_QUESTIONS:
                self.assertEqual(d["trang_thai"], TRONG, f"cau {q}")
            elif q in faint_q:
                self.assertEqual(d["trang_thai"], KHONG_CHAC, f"cau {q}")
            else:
                self.assertEqual((d["trang_thai"], d["phuong_an"]), (CHAC, ANSWER_KEY[q]), f"cau {q}")

    def test_anh_12MP_nen_ban_bong_do(self):
        p = self._save_jpg(_phone_photo(faint_q=(7, 16)), "dt_1.jpg")
        self._expect(cham_phieu(p, MA_DE_MAU, save_debug=False), faint_q=(7, 16))

    def test_anh_luu_ngang_kem_exif_xoay(self):
        img = _phone_photo(seed=2)
        p = self._save_jpg(cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE), "dt_2.jpg",
                           exif_orientation=6)    # điện thoại: "xoay 90° khi hiển thị"
        self._expect(cham_phieu(p, MA_DE_MAU, save_debug=False))

    def test_anh_toi_khong_chot_sai(self):
        """Tối dần: đọc được thì không chốt sai; quá tối thì BÁO LỖI rõ (FR-05)."""
        for alpha in (0.5, 0.3, 0.15):
            img = cv2.convertScaleAbs(_phone_photo(seed=4, faint_q=(6,)), alpha=alpha)
            p = self._save_jpg(img, f"toi_{alpha}.jpg")
            try:
                res = cham_phieu(p, MA_DE_MAU, save_debug=False)
            except RuntimeError as e:
                self.assertIn("chụp lại", str(e))
                continue
            for q, d in res["questions"].items():
                if d["trang_thai"] == CHAC:
                    self.assertNotEqual(q, 6)
                    self.assertEqual(d["phuong_an"], ANSWER_KEY[q], f"sang {alpha} cau {q}")

    def test_phieu_chup_nguoc(self):
        p = self._save_jpg(_phone_photo(seed=3, upside_down=True), "dt_3.jpg")
        res = cham_phieu(p, MA_DE_MAU, save_debug=False)
        self.assertTrue(res["rotated_180"])
        self._expect(res)


class AnhChupThat(unittest.TestCase):
    """Ảnh chụp thật trong anh_that/anh/<dieu_kien>/ (bỏ qua nếu chưa có ảnh).
    Yêu cầu: KHÔNG có câu nào tự chốt sai; ảnh nào đọc được thì phải tìm đủ 4 đỉnh."""

    def test_khong_chot_sai_tren_anh_that(self):
        import danh_gia_anh_that as dg
        anh = [os.path.join(g, f) for g, _, fs in os.walk(dg.ANH_DIR) for f in fs
               if f.lower().endswith(dg.EXTS)]
        if not anh or not os.path.exists(dg.PHIEU_TO):
            self.skipTest("chưa có ảnh thật")
        phieu = dg.doc_phieu_to()
        for p in anh:
            ma = os.path.basename(p).split("_")[0]
            if ma not in phieu:
                continue
            ma_de, exp = phieu[ma]
            try:
                res = cham_phieu(p, ma_de, save_debug=False)
            except RuntimeError:
                continue                     # báo "chụp lại" rõ ràng: chấp nhận (FR-05)
            for q, d in res["questions"].items():
                if d["trang_thai"] == CHAC:
                    with self.subTest(anh=os.path.basename(p), cau=q):
                        self.assertEqual((d["trang_thai"], d["phuong_an"]), exp[q])


if __name__ == "__main__":
    unittest.main(verbosity=2)
