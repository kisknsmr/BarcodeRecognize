import sys
import threading
import os
from datetime import datetime
import cv2
import numpy as np
import tkinter as tk
from tkinter import filedialog, messagebox
import customtkinter as ctk
from pyzbar.pyzbar import decode
from pylibdmtx.pylibdmtx import decode as dm_decode
from PIL import Image, ImageTk, ImageGrab
import pyperclip
import qrcode
import barcode
from barcode.writer import ImageWriter

# ==========================================
#  CONST (設定・モード名)
# ==========================================
DEBUG_MODE = False

# モード名称定義
MODE_PHOENIX = "不死鳥モード"  # 旧来のシンプルかつ堅実な方式
MODE_SHANGRILA = "桃源郷モード"  # 新しい全能・強力な方式

# デフォルトの選択モード
DEFAULT_MODE = MODE_SHANGRILA


def log_debug(message):
    if DEBUG_MODE:
        timestamp = datetime.now().strftime("%H:%M:%S")
        print(f"[{timestamp}] [DEBUG] {message}")


# ==========================================
#  エンジニアリング部 (検知ロジック)
# ==========================================

# --- 1. 不死鳥モード (Phoenix Mode) ---
# 以前のシンプルで軽量なロジック。特定環境で安定している場合などに使用。
def detect_phoenix(image, stop_flag, progress_callback=None):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    methods = [
        ("Gray", lambda: gray),
        ("Blur", lambda: cv2.GaussianBlur(gray, (5, 5), 0)),
        ("Threshold(160)", lambda: cv2.threshold(gray, 160, 255, cv2.THRESH_BINARY)[1]),
        ("Morphology", lambda: cv2.morphologyEx(cv2.threshold(gray, 150, 255, cv2.THRESH_BINARY)[1], cv2.MORPH_CLOSE,
                                                np.ones((3, 3), np.uint8))),
        ("Equalize", lambda: cv2.equalizeHist(gray)),
        ("Sharpen", lambda: cv2.filter2D(gray, -1, np.array([[0, -1, 0], [-1, 5, -1], [0, -1, 0]])))
    ]

    total = len(methods)
    for i, (name, func) in enumerate(methods):
        if stop_flag.is_set(): return None
        if progress_callback: progress_callback(i, total, name)

        try:
            processed = func()
            decoded = decode(processed)
            if decoded: return decoded

            dmtx = dm_decode(processed, timeout=100)
            if dmtx:
                results = []
                for d in dmtx:
                    obj = type('DecodedObject', (object,), {})()
                    obj.type = 'DATAMATRIX';
                    obj.data = d.data
                    results.append(obj)
                return results
        except:
            continue
    return None


# --- 2. 桃源郷モード (Shangri-La Mode) ---
# 提示された新しい強力なロジック。OpenCV検出器や回転、多段階処理を含む。
def detect_shangrila(image, stop_flag, progress_callback=None):
    if image is None: return None

    # BGR to Gray
    if len(image.shape) == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    else:
        gray = image.copy()

    # OpenCV Barcode Detector (利用可能な場合)
    cv2_detector = None
    if hasattr(cv2, 'barcode') and hasattr(cv2.barcode, 'BarcodeDetector'):
        try:
            cv2_detector = cv2.barcode.BarcodeDetector()
        except:
            pass

    methods = [
        ("Original", lambda: gray),
        ("Pyzbar Direct", lambda: gray),
        ("Scale x2", lambda: cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)),
        ("Scale x3", lambda: cv2.resize(gray, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)),
        ("CLAHE", lambda: cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(gray)),
        ("Otsu Binary", lambda: cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]),
        ("Adaptive Gaussian",
         lambda: cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)),
        ("Sharpen", lambda: cv2.filter2D(gray, -1, np.array([[-1, -1, -1], [-1, 9, -1], [-1, -1, -1]]))),
        ("Denoise+Binary",
         lambda: cv2.threshold(cv2.fastNlMeansDenoising(gray), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]),
        ("Inverted", lambda: cv2.bitwise_not(gray)),
        ("Rotate 90", lambda: cv2.rotate(gray, cv2.ROTATE_90_CLOCKWISE)),
        ("Rotate 180", lambda: cv2.rotate(gray, cv2.ROTATE_180)),
        ("Rotate 270", lambda: cv2.rotate(gray, cv2.ROTATE_90_COUNTERCLOCKWISE)),
    ]

    total = len(methods)
    for i, (name, func) in enumerate(methods):
        if stop_flag.is_set(): return None
        if progress_callback: progress_callback(i, total, name)

        try:
            processed = func()

            # A. pyzbar
            decoded = decode(processed)
            if decoded: return decoded

            # B. DataMatrix
            try:
                dmtx = dm_decode(processed, timeout=100, max_count=10)
                if dmtx:
                    results = []
                    for d in dmtx:
                        obj = type('DecodedObject', (object,), {})()
                        obj.type = 'DATAMATRIX';
                        obj.data = d.data
                        results.append(obj)
                    return results
            except:
                pass

            # C. OpenCV Detector
            if cv2_detector:
                try:
                    retval, decoded_info, decoded_type, points = cv2_detector.detectAndDecode(processed)
                    if retval and decoded_info:
                        results = []
                        for info, dtype in zip(decoded_info, decoded_type if decoded_type else []):
                            if info:
                                obj = type('DecodedObject', (object,), {})()
                                obj.type = dtype if dtype else 'BARCODE'
                                obj.data = info.encode('utf-8')
                                results.append(obj)
                        if results: return results
                except:
                    pass

        except:
            continue
    return None


# ==========================================
#  UI Application
# ==========================================
class BarcodeScannerPro(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Barcode Pro - Dual Engine")
        self.geometry("1150x950")
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        # フォント
        self.font_ui = ("Meiryo UI", 14)
        self.font_bold = ("Meiryo UI", 14, "bold")
        self.font_mono = ("Consolas", 14)

        self.stop_flag = threading.Event()
        self.current_image = None
        self.generated_image = None
        self.detection_mode = tk.StringVar(value=DEFAULT_MODE)  # モード保持用

        self.setup_layout()

    def setup_layout(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # サイドバー
        self.sidebar = ctk.CTkFrame(self, width=260, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")

        ctk.CTkLabel(self.sidebar, text="BARCODE\nPRO", font=("Impact", 30), text_color=("#1f538d", "#64b5f6")).pack(
            pady=(30, 10))

        # モード切替タブ
        self.mode_frame = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.mode_frame.pack(fill="x", pady=10)

        btn_style = {"height": 45, "font": self.font_bold, "corner_radius": 6}
        self.btn_tab_scan = ctk.CTkButton(self.mode_frame, text="🔍 スキャン", command=self.show_scan_view,
                                          fg_color="#1f538d", **btn_style)
        self.btn_tab_scan.pack(pady=5, padx=20, fill="x")
        self.btn_tab_gen = ctk.CTkButton(self.mode_frame, text="🛠️ 作成", command=self.show_gen_view,
                                         fg_color="transparent", border_width=2, text_color=("gray10", "gray90"),
                                         **btn_style)
        self.btn_tab_gen.pack(pady=5, padx=20, fill="x")

        # --- スキャン設定 (エンジン切替) ---
        self.scan_opts = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.scan_opts.pack(fill="x", pady=10)

        ctk.CTkLabel(self.scan_opts, text="解析エンジン選択", font=("Meiryo UI", 12, "bold"), text_color="gray").pack(
            anchor="w", padx=25)
        self.engine_switch = ctk.CTkSegmentedButton(self.scan_opts, values=[MODE_PHOENIX, MODE_SHANGRILA],
                                                    variable=self.detection_mode, font=("Meiryo UI", 12))
        self.engine_switch.pack(pady=5, padx=20, fill="x")

        # アクションボタン
        self.scan_actions = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.scan_actions.pack(fill="x", pady=10)

        ctk.CTkButton(self.scan_actions, text="📂 画像を開く", command=self.load_image, **btn_style).pack(pady=5,
                                                                                                         padx=20,
                                                                                                         fill="x")
        ctk.CTkButton(self.scan_actions, text="📋 貼付 (Ctrl+V)", command=self.paste_image, fg_color="#555555",
                      hover_color="#333333", **btn_style).pack(pady=5, padx=20, fill="x")
        self.btn_cancel = ctk.CTkButton(self.scan_actions, text="⛔ 解析停止", command=self.cancel_processing,
                                        fg_color="#c62828", state="disabled", **btn_style)
        self.btn_cancel.pack(pady=5, padx=20, fill="x")

        # 下部メニュー
        self.bottom_menu = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.bottom_menu.pack(side="bottom", fill="x", pady=20)
        ctk.CTkButton(self.bottom_menu, text="❓ 対応表", command=self.show_help, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90")).pack(pady=5, padx=20, fill="x")
        ctk.CTkOptionMenu(self.bottom_menu, values=["System", "Light", "Dark"], command=ctk.set_appearance_mode).pack(
            pady=5, padx=20, fill="x")

        # メインエリア
        self.main_area = ctk.CTkFrame(self, fg_color="transparent")
        self.main_area.grid(row=0, column=1, padx=20, pady=20, sticky="nsew")

        # --- View: スキャン ---
        self.view_scan = ctk.CTkFrame(self.main_area, fg_color="transparent")
        self.view_scan.pack(fill="both", expand=True)

        self.preview_frame = ctk.CTkFrame(self.view_scan, fg_color=("white", "#2b2b2b"))
        self.preview_frame.pack(fill="both", expand=True, pady=(0, 15))
        self.status_label = ctk.CTkLabel(self.preview_frame, text="Ready to Scan", font=("Meiryo UI", 18, "bold"))
        self.status_label.pack(pady=(15, 5))
        self.canvas = tk.Canvas(self.preview_frame, bg="#f0f0f0", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True, padx=20, pady=10)
        self.progressbar = ctk.CTkProgressBar(self.preview_frame, width=400)
        self.progressbar.pack(pady=(0, 15))
        self.progressbar.set(0)

        self.res_frame = ctk.CTkFrame(self.view_scan)
        self.res_frame.pack(fill="x")
        self.scan_text = ctk.CTkTextbox(self.res_frame, font=self.font_mono, height=100)
        self.scan_text.pack(fill="x", padx=15, pady=5)
        ctk.CTkButton(self.res_frame, text="結果をコピー", command=self.copy_scan_result, font=self.font_bold,
                      height=40).pack(pady=10)

        # --- View: 作成 ---
        self.view_gen = ctk.CTkFrame(self.main_area, fg_color="transparent")

        self.gen_panel = ctk.CTkFrame(self.view_gen, border_width=2, border_color="#2e7d32")
        self.gen_panel.pack(fill="x", pady=(0, 20))

        opts = ctk.CTkFrame(self.gen_panel, fg_color="transparent")
        opts.pack(pady=10)
        ctk.CTkLabel(opts, text="種別:", font=self.font_bold).pack(side="left", padx=10)
        self.code_menu = ctk.CTkOptionMenu(opts,
                                           values=["QR Code", "JAN-13", "Code 128", "Code 39", "ITF", "UPC-A", "NW-7"],
                                           command=self.on_code_change)
        self.code_menu.pack(side="left", padx=10)
        self.chk_digit = ctk.CTkCheckBox(opts, text="Check Digit付与", font=self.font_ui)
        self.chk_digit.pack(side="left", padx=20);
        self.chk_digit.pack_forget()

        ctk.CTkLabel(self.gen_panel, text="データ入力:", font=self.font_bold).pack(anchor="w", padx=30)
        self.gen_input = ctk.CTkTextbox(self.gen_panel, font=self.font_mono, height=80, border_width=1)
        self.gen_input.pack(fill="x", padx=30, pady=5);
        self.gen_input.insert("1.0", "TEST12345")

        btns = ctk.CTkFrame(self.gen_panel, fg_color="transparent")
        btns.pack(pady=15)
        ctk.CTkButton(btns, text="プレビュー生成", command=self.generate_preview, font=self.font_bold,
                      fg_color="#1976d2").pack(side="left", padx=10)
        self.btn_save = ctk.CTkButton(btns, text="画像を保存", command=self.save_image, font=self.font_bold,
                                      fg_color="#2e7d32", state="disabled")
        self.btn_save.pack(side="left", padx=10)

        self.gen_prev_frame = ctk.CTkFrame(self.view_gen, fg_color=("white", "#2b2b2b"))
        self.gen_prev_frame.pack(fill="both", expand=True)
        self.gen_canvas = tk.Canvas(self.gen_prev_frame, bg="#f0f0f0", highlightthickness=0)
        self.gen_canvas.pack(fill="both", expand=True, padx=20, pady=20)

        self.bind("<Control-v>", lambda e: self.paste_image())

    # --- ロジック ---
    def show_scan_view(self):
        self.view_gen.pack_forget()
        self.view_scan.pack(fill="both", expand=True)
        self.btn_tab_scan.configure(fg_color="#1f538d", border_width=0)
        self.btn_tab_gen.configure(fg_color="transparent", border_width=2, text_color=("gray10", "gray90"))
        self.scan_opts.pack(fill="x", pady=10, after=self.mode_frame)  # スキャン設定表示
        self.scan_actions.pack(fill="x", pady=10, after=self.scan_opts)

    def show_gen_view(self):
        self.view_scan.pack_forget()
        self.view_gen.pack(fill="both", expand=True)
        self.btn_tab_scan.configure(fg_color="transparent", border_width=2, text_color=("gray10", "gray90"))
        self.btn_tab_gen.configure(fg_color="#2e7d32", border_width=0, text_color="white")
        self.scan_opts.pack_forget()  # スキャン設定隠す
        self.scan_actions.pack_forget()

    def on_code_change(self, c):
        if c == "Code 39":
            self.chk_digit.pack(side="left", padx=20)
        else:
            self.chk_digit.pack_forget()

    def load_image(self):
        self.show_scan_view()
        p = filedialog.askopenfilename(filetypes=[("Img", "*.png;*.jpg;*.jpeg;*.bmp")])
        if p:
            n = np.fromfile(p, np.uint8)
            self.current_image = cv2.imdecode(n, cv2.IMREAD_COLOR)
            self.display_scan(self.current_image)
            self.start_scan()

    def paste_image(self):
        self.show_scan_view()
        img = ImageGrab.grabclipboard()
        if isinstance(img, Image.Image):
            self.current_image = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
            self.display_scan(self.current_image)
            self.start_scan()

    def display_scan(self, img):
        h, w = img.shape[:2]
        cw, ch = 650, 380
        s = min(cw / w, ch / h) * 0.9
        nw, nh = int(w * s), int(h * s)
        i = cv2.cvtColor(cv2.resize(img, (nw, nh)), cv2.COLOR_BGR2RGB)
        itk = ImageTk.PhotoImage(Image.fromarray(i))
        self.canvas.delete("all")
        self.canvas.create_image(325, 190, anchor="center", image=itk)
        self.canvas.image = itk

    def start_scan(self):
        self.stop_flag.clear()
        self.scan_text.delete("1.0", "end")
        self.btn_cancel.configure(state="normal")
        threading.Thread(target=self.scan_thread, daemon=True).start()

    def scan_thread(self):
        mode = self.detection_mode.get()
        engine = detect_shangrila if mode == MODE_SHANGRILA else detect_phoenix

        def cb(step, total, name=""):
            self.after(0, lambda: [self.progressbar.set((step + 1) / total), self.status_label.configure(
                text=f"{mode}解析中... {int(((step + 1) / total) * 100)}%")])

        res = engine(self.current_image, self.stop_flag, cb)
        self.after(0, self.finish_scan, res)

    def finish_scan(self, res):
        self.btn_cancel.configure(state="disabled")
        self.progressbar.set(1)
        if res:
            self.status_label.configure(text=f"検出成功 ({len(res)}件)", text_color="#2e7d32")
            for o in res:
                try:
                    d = o.data.decode("utf-8")
                except:
                    d = str(o.data)
                self.scan_text.insert("end", f"[{o.type}] {d}\n")
        else:
            self.status_label.configure(text="検出失敗", text_color="#c62828")

    def cancel_processing(self):
        self.stop_flag.set()

    def generate_preview(self):
        d = self.gen_input.get("1.0", "end-1c").strip()
        t = self.code_menu.get()
        if not d: return
        try:
            if t == "QR Code":
                qr = qrcode.QRCode(border=2);
                qr.add_data(d);
                qr.make()
                ip = qr.make_image(fill_color="black", back_color="white").convert('RGB')
            else:
                m = {"JAN-13": "ean13", "Code 128": "code128", "Code 39": "code39", "UPC-A": "upca", "ITF": "itf",
                     "NW-7": "codabar"}
                bc = barcode.get_barcode_class(m.get(t.split(" ")[0], "code128"))
                opts = {'write_text': True, 'module_height': 10, 'module_width': 0.4, 'background': 'white'}
                if "Code 39" in t:
                    co = bc(d, writer=ImageWriter(), add_checksum=bool(self.chk_digit.get()))
                else:
                    co = bc(d, writer=ImageWriter())
                ip = co.render(writer_options=opts)

            self.generated_image = ip
            cw, ch = self.gen_canvas.winfo_width(), self.gen_canvas.winfo_height()
            iw, ih = ip.size
            s = min(cw / iw, ch / ih) * 0.8
            ir = ip.resize((int(iw * s), int(ih * s)), Image.Resampling.LANCZOS)
            itk = ImageTk.PhotoImage(ir)
            self.gen_canvas.delete("all")
            self.gen_canvas.create_image(cw // 2, ch // 2, anchor="center", image=itk)
            self.gen_canvas.image = itk
            self.btn_save.configure(state="normal")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def save_image(self):
        p = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG", "*.png")])
        if p and self.generated_image: self.generated_image.save(p); messagebox.showinfo("Saved", p)

    def copy_scan_result(self):
        t = self.scan_text.get("1.0", "end-1c")
        if t: pyperclip.copy(t); messagebox.showinfo("Copied", "Copied to clipboard")

    def show_help(self):
        messagebox.showinfo("About",
                            f"Barcode Pro\n\n【{MODE_PHOENIX}】\nシンプルで高速。従来の安定したロジック。\n\n【{MODE_SHANGRILA}】\n最強の認識力。回転・汚れ・ピンボケに対応。")


if __name__ == "__main__":
    app = BarcodeScannerPro()
    app.mainloop()