# -*- coding: utf-8 -*-
"""
app_gui.py  --  APP CÓ GIAO DIỆN (Tkinter) - Nhóm 19, SRS-TTTN-V1
================================================================
Luồng dùng (đúng các giao diện IF-01..IF-04 trong SRS):
  IF-01  Chọn MÃ ĐỀ  ->  chọn ảnh phiếu  ->  "Chấm phiếu"
         (chưa chọn mã đề thì bị từ chối - FR-01)
  IF-02  Bảng kết quả từng câu: phương án đã đọc, hoặc cờ KHÔNG CHẮC (nền cam)
  IF-03  Nháy đúp một câu (hoặc nút "Xác nhận câu không chắc") để chốt A/B/C/D
         hoặc BỎ câu. Hộp xác nhận có ảnh phóng to đúng dòng câu đó.
  IF-04  "Xuất CSV + Moodle XML": bị CHẶN khi còn câu chưa xác nhận (FR-06),
         xuất xong tự kiểm tra 2 tệp khớp số câu (NFR-04).

Chạy:  python app_gui.py
"""
import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
from PIL import Image, ImageTk

import ma_de as md
import sheet_config as cfg
from io_utils import imread_u, imwrite_u, INPUT_DIR, MAU_DIR, OUTPUT_DIR, ensure_dirs
from luot_cham import LuotCham, XuatBiChan, TepKhongKhop
from omr_grader import cham_phieu, ChuaChonMaDe, CHAC, TRONG, KHONG_CHAC

PREVIEW_W = 430          # bề rộng tối đa khi hiển thị ảnh
FONT = ("Segoe UI", 10)
FONT_B = ("Segoe UI", 10, "bold")

# --- Bảng màu (chữ trắng trên mọi nền "bật" đều đạt độ tương phản >= 4.5:1) ---
C_BAR1 = "#22313f"          # nền hàng 1
C_BAR2 = "#2c3e50"          # nền hàng 2
C_BLUE = "#1f6fb2"
C_GREEN = "#1e8449"
C_ORANGE = "#ba4a00"
C_PURPLE = "#6c3483"
C_GRAY_BTN = "#566573"
C_OFF_BG = "#3d566e"        # nút đang tắt: nền xám xanh...
C_OFF_FG = "#c8d3dd"        # ...chữ sáng, vẫn đọc rõ


def shade(hex_color, f=0.82):
    """Làm tối một màu (dùng cho hiệu ứng rê chuột)."""
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r * f), int(g * f), int(b * f))


def cv2_to_tk(img_bgr, max_w=PREVIEW_W, max_h=None):
    """Chuyển ảnh OpenCV (BGR) -> ảnh Tkinter, co lại cho vừa khung."""
    h, w = img_bgr.shape[:2]
    scale = min(1.0, max_w / float(w))
    if max_h:
        scale = min(scale, max_h / float(h))
    if scale < 1.0:
        img_bgr = cv2.resize(img_bgr, (int(w * scale), int(h * scale)),
                             interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    return ImageTk.PhotoImage(Image.fromarray(rgb))


def crop_question(warp_bgr, q, zoom=2.2):
    """Cắt đúng dòng câu q trên ảnh đã nắn (để người chấm nhìn tận mắt)."""
    opts = cfg.get_bubble_centers()[q]
    x0 = int(opts[0][0] - 60)
    x1 = int(opts[-1][0] + 45)
    y = int(opts[0][1])
    crop = warp_bgr[max(0, y - 26): y + 26, max(0, x0): x1]
    return cv2.resize(crop, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)


class OMRApp:
    def __init__(self, root):
        self.root = root
        self.image_path = None
        self.result = None        # kết quả đọc ảnh của lần chấm gần nhất
        self.luot = None          # LuotCham (trạng thái xác nhận + xuất)
        self._imgs = {}           # giữ tham chiếu ảnh kẻo bị thu gom rác

        root.title("OMR - Cham phieu trac nghiem tu anh (Nhom 19 - SRS-TTTN-V1)")
        root.geometry("1100x820")
        root.configure(bg="#f2f2f2")
        self._set_window_icon()

        self._build_toolbar()
        self._build_image_area()
        self._build_result_area()
        self._set_status("Chon MA DE, roi chon mot anh phieu de bat dau.")

    def _set_window_icon(self):
        res_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources")
        ico = os.path.join(res_dir, "app_icon.ico")
        png = os.path.join(res_dir, "app_icon.png")
        try:
            if os.path.exists(ico):
                self.root.iconbitmap(ico)
        except Exception:
            pass
        try:
            if os.path.exists(png):
                self._app_icon = ImageTk.PhotoImage(Image.open(png))
                self.root.iconphoto(True, self._app_icon)
        except Exception:
            pass

    # ---------- dựng giao diện ----------
    def _btn(self, parent, text, cmd, color, enabled=True, font=FONT_B):
        """Nút phẳng có hiệu ứng rê chuột; màu lưu ở b.color để bật/tắt sau."""
        b = tk.Button(parent, text=text, command=cmd, font=font, padx=12, pady=5,
                      relief="flat", bd=0, highlightthickness=0,
                      disabledforeground=C_OFF_FG)
        b.color = color
        b.bind("<Enter>", lambda e: b.cget("state") == "normal"
               and b.config(bg=shade(b.color)))
        b.bind("<Leave>", lambda e: b.cget("state") == "normal"
               and b.config(bg=b.color))
        self._set_btn(b, enabled)
        return b

    @staticmethod
    def _set_btn(b, enabled, color=None, text=None):
        if color:
            b.color = color
        if text:
            b.config(text=text)
        if enabled:
            b.config(state="normal", bg=b.color, fg="white", cursor="hand2",
                     activebackground=shade(b.color, 0.7), activeforeground="white")
        else:
            b.config(state="disabled", bg=C_OFF_BG, cursor="arrow")

    def _build_toolbar(self):
        # Hàng 1: thông tin lượt chấm (mã đề, mã thí sinh) - IF-01
        bar = tk.Frame(self.root, bg=C_BAR1, pady=7)
        bar.pack(fill="x")
        tk.Label(bar, text="Mã đề:", bg=C_BAR1, fg="white",
                 font=FONT_B).pack(side="left", padx=(10, 4))
        self.var_de = tk.StringVar(value="")
        self.cb_de = ttk.Combobox(bar, textvariable=self.var_de, width=8,
                                  state="readonly", values=md.list_ma_de())
        self.cb_de.pack(side="left")
        self.cb_de.bind("<Button-1>", lambda e: self.cb_de.configure(values=md.list_ma_de()))

        tk.Label(bar, text="Mã thí sinh mẫu:", bg=C_BAR1, fg="white",
                 font=FONT_B).pack(side="left", padx=(16, 4))
        self.var_ts = tk.StringVar(value="")
        tk.Entry(bar, textvariable=self.var_ts, width=10, font=FONT).pack(side="left")

        self._btn(bar, "Tạo bộ ảnh mẫu để thử", self.make_sample, C_GRAY_BTN,
                  font=("Segoe UI", 9, "bold")).pack(side="left", padx=(16, 4))
        self.lbl_file = tk.Label(bar, text="(chưa chọn ảnh)", bg=C_BAR1,
                                 fg="#d6dee6", font=("Segoe UI", 9))
        self.lbl_file.pack(side="left", padx=8)

        # Hàng 2: 4 bước thao tác
        bar2 = tk.Frame(self.root, bg=C_BAR2, pady=7)
        bar2.pack(fill="x")
        self._btn(bar2, "1. Chọn ảnh...", self.pick_image, C_BLUE).pack(side="left", padx=(10, 5))
        self._btn(bar2, "2. CHẤM PHIẾU", self.run_grade, C_GREEN).pack(side="left", padx=5)
        self.btn_confirm = self._btn(bar2, "3. Xác nhận câu không chắc",
                                     self.confirm_next, C_ORANGE, enabled=False)
        self.btn_confirm.pack(side="left", padx=5)
        self.btn_export = self._btn(bar2, "4. Xuất CSV + Moodle XML",
                                    self.export_result, C_PURPLE, enabled=False)
        self.btn_export.pack(side="left", padx=5)

    def _build_image_area(self):
        area = tk.Frame(self.root, bg="#f2f2f2")
        area.pack(fill="both", expand=False, pady=4)

        left = tk.LabelFrame(area, text=" Ảnh gốc + 4 đỉnh phát hiện ",
                             bg="#f2f2f2", font=("Segoe UI", 9, "bold"))
        left.pack(side="left", expand=True, padx=10)
        self.canvas_in = tk.Label(left, bg="#dddddd", width=52, height=18)
        self.canvas_in.pack(padx=6, pady=6)

        right = tk.LabelFrame(area, text=" Ảnh nắn thẳng: xanh = đã chốt, cam = không chắc ",
                              bg="#f2f2f2", font=("Segoe UI", 9, "bold"))
        right.pack(side="left", expand=True, padx=10)
        self.canvas_out = tk.Label(right, bg="#dddddd", width=52, height=18)
        self.canvas_out.pack(padx=6, pady=6)

    def _build_result_area(self):
        wrap = tk.Frame(self.root, bg="#f2f2f2")
        wrap.pack(fill="both", expand=True, padx=10, pady=4)

        self.lbl_score = tk.Label(wrap, text="", bg="#f2f2f2", justify="left",
                                  font=("Segoe UI", 11, "bold"), fg="#2c3e50")
        self.lbl_score.pack(anchor="w")

        cols = ("cau", "may_doc", "trang_thai", "da_chot", "ghi_chu")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", height=9)
        for c, t, w, a in (("cau", "Câu", 50, "center"),
                           ("may_doc", "Máy đọc", 90, "center"),
                           ("trang_thai", "Trạng thái", 150, "w"),
                           ("da_chot", "Phương án đã chốt", 130, "center"),
                           ("ghi_chu", "Ghi chú", 420, "w")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor=a)
        self.tree.tag_configure("khong_chac", background="#fde3c8")
        self.tree.tag_configure("da_xac_nhan", background="#d5f5e3")
        self.tree.tag_configure("bo", background="#eeeeee", foreground="#777777")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", self._on_double_click)

        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        sb.pack(side="left", fill="y")
        self.tree.configure(yscrollcommand=sb.set)

        self.status = tk.Label(self.root, text="", bg=C_BAR2, fg="white",
                               anchor="w", font=("Segoe UI", 9), padx=10)
        self.status.pack(fill="x", side="bottom")

    def _set_status(self, msg):
        self.status.config(text=msg)
        self.root.update_idletasks()

    # ---------- hành động ----------
    def _show_input(self, path):
        self.image_path = path
        self.lbl_file.config(text=os.path.basename(path))
        img = imread_u(path)
        if img is not None:
            self._imgs["in"] = cv2_to_tk(img, max_h=330)
            self.canvas_in.config(image=self._imgs["in"], width=0, height=0)
        self.canvas_out.config(image="", width=52, height=18)
        self.result = self.luot = None
        self._clear_table()
        self.lbl_score.config(text="")
        self._refresh_buttons()

    def pick_image(self):
        start_dir = INPUT_DIR if os.path.isdir(INPUT_DIR) else os.getcwd()
        path = filedialog.askopenfilename(
            title="Chọn ảnh phiếu trả lời", initialdir=start_dir,
            filetypes=[("Ảnh", "*.jpg *.jpeg *.png *.bmp"), ("Tất cả", "*.*")])
        if not path:
            return
        self._show_input(path)
        self._set_status("Đã chọn ảnh. Bấm '2. CHẤM PHIẾU'.")

    def make_sample(self):
        """Sinh bộ ảnh mẫu + mã đề DE01 rồi nạp sẵn ảnh khó nhất."""
        self._set_status("Đang tạo bộ ảnh mẫu vào input/anh_mau_mo_phong/ ...")
        try:
            from make_test_photo import generate_all, MA_DE_MAU
            ensure_dirs()
            generate_all()
            self.cb_de.configure(values=md.list_ma_de())
            self.var_de.set(MA_DE_MAU)
            if not self.var_ts.get():
                self.var_ts.set("TS001")
            self._show_input(os.path.join(MAU_DIR, "05_phieu_nghieng_thieu_sang_to_mo.jpg"))
            self._set_status("Đã tạo 6 ảnh thử + mã đề DE01. Bấm '2. CHẤM PHIẾU'.")
        except Exception as e:
            messagebox.showerror("Lỗi", f"Không tạo được ảnh mẫu:\n{e}")

    def run_grade(self):
        if not self.image_path:
            messagebox.showwarning("Chưa có ảnh", "Hãy chọn ảnh phiếu trước (nút 1).")
            return
        self._set_status("Đang xử lý ảnh...")
        try:
            res = cham_phieu(self.image_path, self.var_de.get(), save_debug=True)
        except ChuaChonMaDe as e:                       # FR-01
            messagebox.showwarning("Chưa chọn mã đề", str(e))
            self._set_status("Từ chối: " + str(e))
            return
        except Exception as e:                          # FR-05: báo rõ, không im lặng
            messagebox.showerror("Không đọc được phiếu", str(e))
            self._set_status("Lỗi: " + str(e))
            return

        self.result = res
        self.luot = LuotCham(res, ma_thi_sinh=self.var_ts.get().strip())
        self._imgs["in"] = cv2_to_tk(res["vis_markers"], max_h=330)
        self._imgs["out"] = cv2_to_tk(res["vis_warped"], max_h=330)
        self.canvas_in.config(image=self._imgs["in"], width=0, height=0)
        self.canvas_out.config(image=self._imgs["out"], width=0, height=0)
        self._fill_table()
        n = res["so_khong_chac"]
        self._set_status(
            f"Đã chấm. {n} câu KHÔNG CHẮC cần xác nhận (nháy đúp dòng màu cam)."
            if n else "Đã chấm. Không có câu nào cần xác nhận - có thể xuất điểm.")

    # ---------- IF-03 / FR-06: xác nhận ----------
    def _on_double_click(self, event):
        item = self.tree.identify_row(event.y)
        if item and self.luot:
            self.open_confirm(int(item))

    def confirm_next(self):
        if not self.luot:
            return
        con = self.luot.cau_chua_xac_nhan()
        if not con:
            messagebox.showinfo("Đã xác nhận hết", "Không còn câu nào chưa xác nhận.")
            return
        self.open_confirm(con[0])

    def open_confirm(self, q):
        old = getattr(self, "_confirm_win", None)
        if old is not None and old.winfo_exists():
            old.destroy()
        c = self.luot.cau[q]
        d = self.result["questions"][q]
        win = tk.Toplevel(self.root)
        self._confirm_win = win
        win.title(f"Xác nhận câu {q}")
        win.transient(self.root)
        win.grab_set()
        win.resizable(False, False)

        tk.Label(win, text=f"Câu {q}", font=("Segoe UI", 14, "bold")).pack(pady=(10, 2))
        if c["trang_thai"] == KHONG_CHAC:
            info = f"Máy KHÔNG CHẮC: {c['ly_do']}.  Gợi ý: {c['goi_y']}"
        elif c["trang_thai"] == TRONG:
            info = "Máy đọc: câu bỏ trống"
        else:
            info = f"Máy đọc chắc chắn: {d['phuong_an']}  (có thể sửa nếu máy sai)"
        tk.Label(win, text=info, font=FONT, fg="#a04000").pack(padx=14)

        clean = cv2.cvtColor(self.result["warped"], cv2.COLOR_GRAY2BGR)
        self._imgs["crop"] = cv2_to_tk(crop_question(clean, q), max_w=520)
        tk.Label(win, image=self._imgs["crop"], relief="solid", bd=1).pack(padx=14, pady=8)
        dens = "   ".join(f"{k}: {v:.2f}" for k, v in d["contrast"].items())
        tk.Label(win, text="Độ đậm từng ô (0 = trắng, ~0.8 = tô đen):  " + dens,
                 font=("Segoe UI", 9), fg="#555").pack()

        row = tk.Frame(win)
        row.pack(pady=10)

        def chon(pa):
            if pa is None:
                self.luot.bo_cau(q)
            else:
                self.luot.xac_nhan(q, pa)
            win.destroy()
            self._fill_table(select=q)
            con = self.luot.cau_chua_xac_nhan()
            self._set_status(f"Câu {q}: " + (f"chốt {pa}" if pa else "BỎ câu")
                             + (f".  Còn {len(con)} câu chưa xác nhận." if con
                                else ".  Đã xác nhận hết - có thể xuất điểm."))

        for pa in cfg.OPTIONS:
            bg = C_GREEN if pa == (c["goi_y"] or d["phuong_an"]) else C_BLUE
            tk.Button(row, text=pa, width=4, font=("Segoe UI", 12, "bold"), bg=bg,
                      fg="white", relief="flat", command=lambda p=pa: chon(p)
                      ).pack(side="left", padx=4)
        tk.Button(row, text="Bỏ câu này", font=FONT_B, bg=C_GRAY_BTN, fg="white",
                  relief="flat", padx=8, command=lambda: chon(None)).pack(side="left", padx=(14, 4))
        tk.Button(row, text="Huỷ", font=FONT, relief="flat", padx=8,
                  command=win.destroy).pack(side="left", padx=4)
        win.bind("<Escape>", lambda e: win.destroy())
        for pa in cfg.OPTIONS:
            win.bind(pa.lower(), lambda e, p=pa: chon(p))

    # ---------- IF-04 / FR-07, FR-08: xuất ----------
    def export_result(self):
        if not self.luot:
            messagebox.showwarning("Chưa có kết quả", "Hãy chấm phiếu trước khi xuất.")
            return
        self.luot.ma_thi_sinh = self.var_ts.get().strip()
        ly_do = self.luot.ly_do_chan()
        if ly_do:                                         # FR-06: chặn xuất
            messagebox.showwarning("Chưa được xuất điểm",
                                   "Lệnh xuất bị chặn:\n\n- " + "\n- ".join(ly_do))
            self._set_status("Xuất bị chặn: " + ly_do[0])
            if self.luot.cau_chua_xac_nhan():
                self.confirm_next()
            return

        ensure_dirs()
        folder = filedialog.askdirectory(title="Chọn thư mục lưu tệp điểm",
                                         initialdir=OUTPUT_DIR)
        if not folder:
            return
        try:
            out = self.luot.xuat(folder)
        except (XuatBiChan, TepKhongKhop, OSError) as e:
            messagebox.showerror("Lỗi xuất", str(e))
            return
        base = self.luot.ten_tep()
        imwrite_u(os.path.join(folder, f"{base}__ket_qua_doc.jpg"), self.result["vis_warped"])
        self._set_status(f"Đã xuất {os.path.basename(out['csv'])} + "
                         f"{os.path.basename(out['xml'])} ({out['so_cau']} câu, khớp nhau).")
        messagebox.showinfo(
            "Xuất thành công",
            f"Đã lưu vào:\n{folder}\n\n"
            f"- {os.path.basename(out['csv'])}\n"
            f"- {os.path.basename(out['xml'])}\n"
            f"- {base}__ket_qua_doc.jpg\n\n"
            f"CSV và Moodle XML cùng có {out['so_cau']} câu đã chốt.\n"
            f"Điểm theo đáp án mẫu {self.luot.ma_de}: {out['diem']}/{out['so_cau_de']}")

    # ---------- bảng kết quả ----------
    def _clear_table(self):
        for i in self.tree.get_children():
            self.tree.delete(i)

    def _refresh_buttons(self):
        ok = self.luot is not None
        con = self.luot.cau_chua_xac_nhan() if ok else []
        self._set_btn(self.btn_confirm, bool(con),
                      text=f"3. Xác nhận ({len(con)} câu không chắc)" if con
                      else "3. Xác nhận câu không chắc")
        # Nút xuất vẫn bấm được khi còn câu không chắc để hiện lý do bị chặn (FR-06)
        if ok and con:
            self._set_btn(self.btn_export, True, color=shade(C_PURPLE, 0.75),
                          text=f"4. Xuất điểm (khoá: còn {len(con)} câu)")
        else:
            self._set_btn(self.btn_export, ok, color=C_PURPLE,
                          text="4. Xuất CSV + Moodle XML")

    def _fill_table(self, select=None):
        self._clear_table()
        lc = self.luot
        for q in range(1, cfg.NUM_QUESTIONS + 1):
            c = lc.cau[q]
            d = self.result["questions"][q]
            may = {CHAC: d["phuong_an"], TRONG: "(trống)", KHONG_CHAC: "?"}[d["trang_thai"]]
            if c["bo"]:
                tt, tag, chot = "Người chấm BỎ", "bo", "—"
            elif not c["da_xac_nhan"]:
                tt, tag, chot = "KHÔNG CHẮC", "khong_chac", "(chờ xác nhận)"
            elif c["nguon"] == "nguoi_cham":
                tt, tag, chot = "Đã xác nhận", "da_xac_nhan", c["phuong_an"]
            elif d["trang_thai"] == TRONG:
                tt, tag, chot = "Trống", "", "—"
            else:
                tt, tag, chot = "Chắc chắn", "", c["phuong_an"]
            note = d["ly_do"]
            if c["trang_thai"] == KHONG_CHAC:
                note = f"{note} - gợi ý {c['goi_y']} (nháy đúp để xác nhận)"
            self.tree.insert("", "end", iid=str(q), values=(q, may, tt, chot, note),
                             tags=(tag,) if tag else ())
        if select:
            self.tree.selection_set(str(select))
            self.tree.see(str(select))

        con = lc.cau_chua_xac_nhan()
        chot = lc.cau_da_chot()
        diem = sum(1 for q, pa, _ in chot if lc.dap_an.get(q) == pa)
        txt = (f"Mã đề {lc.ma_de}:  đã chốt {len(chot)}/{cfg.NUM_QUESTIONS} câu"
               f"  |  chưa xác nhận: {len(con)}"
               f"  |  điểm theo đáp án mẫu: {diem}/{len(lc.dap_an)}")
        if con:
            txt += "\n⚠ Còn câu KHÔNG CHẮC - chưa được xuất điểm (FR-06)."
        self.lbl_score.config(text=txt, fg="#a04000" if con else "#1e8449")
        self._refresh_buttons()


def enable_dpi_awareness():
    """Windows đặt tỉ lệ màn hình 125-150%: báo cho Windows biết app tự co giãn
    để chữ không bị mờ và bố cục không tràn."""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


if __name__ == "__main__":
    enable_dpi_awareness()
    root = tk.Tk()
    app = OMRApp(root)
    root.mainloop()
