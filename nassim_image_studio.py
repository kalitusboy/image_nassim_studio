#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Nassim Image Studio
أداة قص وتعديل وتجهيز وطباعة الصور الشخصية والعامة،
مع دعم تصحيح المنظور لبطاقات التعريف المصوّرة بكاميرا.

المطور: Nassim Hamiti
البريد: nas.hamiti89@gmail.com

المتطلبات:
    pip install Pillow reportlab numpy

التشغيل:
    python nassim_image_studio.py
"""

import os
import sys
import math
import tempfile
import platform
import subprocess
import uuid
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from PIL import Image, ImageTk, ImageOps, ImageEnhance, ImageFilter

try:
    from reportlab.pdfgen import canvas as pdf_canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.lib.units import mm
    HAS_REPORTLAB = True
except ImportError:
    HAS_REPORTLAB = False

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


APP_NAME = "Nassim Image Studio"
DEVELOPER = "Nassim Hamiti"
EMAIL = "nas.hamiti89@gmail.com"

PRESETS = {
    "حر (بدون نسبة)": None,
    "بطاقة تعريف ID-1 (85.6×54 مم)": (85.6, 54),
    "بطاقة عمودية (54×85.6 مم)": (54, 85.6),
    "صورة شخصية 35×45 مم": (35, 45),
    "صورة أفقية 45×35 مم": (45, 35),
    "3×4 سم": (30, 40),
    "4×6 سم": (40, 60),
    "10×15 سم": (100, 150),
    "13×18 سم": (130, 180),
    "مربع 1×1": (1, 1),
}


class UserCancelled(Exception):
    """Raised when the user declines an operation (e.g. quality warning)."""


def positive_float(value, label):
    try:
        number = float(str(value).replace(",", ".").strip())
        if not math.isfinite(number) or number <= 0:
            raise ValueError
        return number
    except (TypeError, ValueError):
        raise ValueError(f"أدخل قيمة صحيحة وموجبة في خانة {label}.")


def to_rgb(image):
    """Convert any Pillow image mode to RGB, compositing transparency on white."""
    image = ImageOps.exif_transpose(image)
    if image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        background.alpha_composite(rgba)
        return background.convert("RGB")
    return image.convert("RGB")


def perspective_coeffs(dst_quad, src_quad):
    """
    Compute Pillow PERSPECTIVE transform coefficients that map the output
    rectangle (dst_quad) onto the clicked quadrilateral on the source image
    (src_quad).  Returns an 8-tuple (a,b,c,d,e,f,g,h) such that:
        x_src = (a*x_dst + b*y_dst + c) / (g*x_dst + h*y_dst + 1)
        y_src = (d*x_dst + e*y_dst + f) / (g*x_dst + h*y_dst + 1)
    """
    if not HAS_NUMPY:
        raise RuntimeError("تصحيح المنظور يتطلب تثبيت numpy: pip install numpy")
    A, B = [], []
    for (px, py), (u, v) in zip(dst_quad, src_quad):
        # x equation: a*px + b*py + c - u*g*px - u*h*py = u
        A.append([px, py, 1, 0, 0, 0, -u * px, -u * py])
        # y equation: d*px + e*py + f - v*g*px - v*h*py = v
        A.append([0, 0, 0, px, py, 1, -v * px, -v * py])
        B.extend([u, v])
    A = np.array(A, dtype=float)
    B = np.array(B, dtype=float)
    return np.linalg.solve(A, B)


class NassimImageStudio:
    def __init__(self, root):
        self.root = root
        self.root.title(f"{APP_NAME} — {DEVELOPER}")
        self.root.geometry("1180x820")
        self.root.minsize(920, 700)
        self.root.configure(bg="#eef2f7")

        self.original_image = None
        self.working_image = None
        self.display_photo = None
        self.image_path = None
        self.crop_start = None
        self.crop_rect = None
        self.crop_box_canvas = None
        self.image_bounds = (0, 0, 0, 0)
        self.scale = 1.0
        self.undo_stack = []
        self.preview_job = None

        # تصحيح المنظور
        self.perspective_mode = False
        self.perspective_points = []

        self.bw_var = tk.BooleanVar(value=False)
        self.auto_contrast_var = tk.BooleanVar(value=False)
        self.brightness_var = tk.DoubleVar(value=1.0)
        self.contrast_var = tk.DoubleVar(value=1.0)
        self.sharpness_var = tk.DoubleVar(value=1.0)
        self.crop_preset_var = tk.StringVar(value="حر (بدون نسبة)")
        self.width_var = tk.StringVar(value="10")
        self.height_var = tk.StringVar(value="15")
        self.dpi_var = tk.StringVar(value="300")
        self.print_mode_var = tk.StringVar(value="single")
        self.copies_var = tk.StringVar(value="4")
        self.margin_var = tk.StringVar(value="8")
        self.spacing_var = tk.StringVar(value="4")
        self.bleed_var = tk.StringVar(value="0")
        self.cutmarks_var = tk.BooleanVar(value=True)
        self.paper_var = tk.StringVar(value="A4")
        self.status_var = tk.StringVar(value="جاهز — افتح صورة للبدء")

        self._setup_style()
        self._build_ui()
        self._bind_shortcuts()

    def _setup_style(self):
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background="#eef2f7")
        style.configure("TLabel", background="#eef2f7", foreground="#243247", font=("Arial", 10))
        style.configure("TLabelframe", background="#eef2f7", foreground="#243247")
        style.configure("TLabelframe.Label", background="#eef2f7", foreground="#1d4ed8",
                        font=("Arial", 10, "bold"))
        style.configure("TButton", font=("Arial", 10), padding=6)
        style.configure("Accent.TButton", background="#2563eb", foreground="white")
        style.map("Accent.TButton", background=[("active", "#1d4ed8")])
        style.configure("Horizontal.TScale", background="#eef2f7")

    def _build_ui(self):
        header = tk.Frame(self.root, bg="#17243a", height=68)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text=APP_NAME, bg="#17243a", fg="white",
                 font=("Arial", 19, "bold")).pack(side=tk.LEFT, padx=20, pady=14)
        tk.Label(header, text="قص • تعديل • تجهيز • طباعة", bg="#17243a", fg="#cbd5e1",
                 font=("Arial", 10)).pack(side=tk.RIGHT, padx=20)

        toolbar = ttk.Frame(self.root, padding=(12, 9))
        toolbar.pack(fill=tk.X)
        self._button(toolbar, "📂 فتح صورة", self.open_image, "Accent.TButton")
        self._button(toolbar, "↶ تراجع", self.undo)
        self._button(toolbar, "↻ تدوير 90°", self.rotate)
        self._button(toolbar, "✂ تطبيق القص", self.apply_crop)
        self._button(toolbar, "🔲 تصحيح المنظور", self.start_perspective)
        self._button(toolbar, "إعادة للأصل", self.reset_image)
        self._button(toolbar, "حفظ الصورة", self.save_image)
        self._button(toolbar, "تصدير PDF", self.export_pdf)
        self._button(toolbar, "طباعة", self.print_output)

        body = ttk.Frame(self.root, padding=(12, 0, 12, 8))
        body.pack(fill=tk.BOTH, expand=True)

        left = ttk.Frame(body, width=295)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        left.pack_propagate(False)

        crop_box = ttk.LabelFrame(left, text="القص والمقاس", padding=10)
        crop_box.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(crop_box, text="نسبة / مقاس القص").pack(anchor="w")
        preset = ttk.Combobox(crop_box, textvariable=self.crop_preset_var,
                              values=list(PRESETS.keys()), state="readonly")
        preset.pack(fill=tk.X, pady=(4, 8))
        preset.bind("<<ComboboxSelected>>", self._on_preset_changed)

        ttk.Label(crop_box, text="مقاس الصورة للطباعة (سم)").pack(anchor="w")
        dimensions = ttk.Frame(crop_box)
        dimensions.pack(fill=tk.X, pady=5)
        ttk.Label(dimensions, text="العرض").pack(side=tk.LEFT)
        ttk.Entry(dimensions, textvariable=self.width_var, width=7, justify="center").pack(side=tk.LEFT, padx=5)
        ttk.Label(dimensions, text="الارتفاع").pack(side=tk.LEFT)
        ttk.Entry(dimensions, textvariable=self.height_var, width=7, justify="center").pack(side=tk.LEFT, padx=5)
        ttk.Label(crop_box, text="دقة الطباعة (DPI)").pack(anchor="w", pady=(5, 0))
        ttk.Entry(crop_box, textvariable=self.dpi_var, width=10).pack(anchor="w", pady=4)
        ttk.Label(crop_box, text="اسحب بالماوس على الصورة لتحديد القص.").pack(anchor="w", pady=(5, 0))

        edit_box = ttk.LabelFrame(left, text="تحسين الصورة", padding=10)
        edit_box.pack(fill=tk.X, pady=(0, 8))
        ttk.Checkbutton(edit_box, text="أبيض وأسود (تأثير سكانر)", variable=self.bw_var,
                        command=self.refresh_preview).pack(anchor="w")
        ttk.Checkbutton(edit_box, text="تحسين التباين تلقائياً", variable=self.auto_contrast_var,
                        command=self.refresh_preview).pack(anchor="w", pady=(2, 6))
        self._slider(edit_box, "السطوع", self.brightness_var, 0.3, 2.0)
        self._slider(edit_box, "التباين", self.contrast_var, 0.3, 2.0)
        self._slider(edit_box, "الحدة", self.sharpness_var, 0.0, 3.0)
        ttk.Button(edit_box, text="إعادة إعدادات التعديل", command=self.reset_adjustments).pack(fill=tk.X, pady=(7, 0))

        print_box = ttk.LabelFrame(left, text="إعداد ورقة الطباعة", padding=10)
        print_box.pack(fill=tk.X)
        ttk.Label(print_box, text="طريقة الطباعة").pack(anchor="w")
        ttk.Radiobutton(print_box, text="صورة واحدة بالمقاس المحدد", variable=self.print_mode_var,
                        value="single").pack(anchor="w")
        ttk.Radiobutton(print_box, text="عدة صور على ورقة A4", variable=self.print_mode_var,
                        value="sheet").pack(anchor="w")
        ttk.Label(print_box, text="عدد الصور في الورقة (تقريبي حسب المساحة)").pack(anchor="w", pady=(6, 0))
        ttk.Entry(print_box, textvariable=self.copies_var).pack(fill=tk.X, pady=3)
        ttk.Label(print_box, text="هامش الورقة (مم)").pack(anchor="w")
        ttk.Entry(print_box, textvariable=self.margin_var).pack(fill=tk.X, pady=3)
        ttk.Label(print_box, text="المسافة بين الصور (مم)").pack(anchor="w")
        ttk.Entry(print_box, textvariable=self.spacing_var).pack(fill=tk.X, pady=3)

        bleed_row = ttk.Frame(print_box)
        bleed_row.pack(fill=tk.X, pady=(3, 0))
        ttk.Label(bleed_row, text="قص إضافي (مم):").pack(side=tk.LEFT)
        ttk.Entry(bleed_row, textvariable=self.bleed_var, width=5, justify="center").pack(side=tk.LEFT, padx=4)
        ttk.Checkbutton(bleed_row, text="علامات قطع",
                        variable=self.cutmarks_var).pack(side=tk.LEFT, padx=4)

        ttk.Label(print_box, text="ورق الطباعة: A4 عمودي").pack(anchor="w", pady=(5, 0))

        right = ttk.Frame(body)
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        self.canvas = tk.Canvas(right, bg="#202b3c", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<ButtonPress-1>", self.on_mouse_down)
        self.canvas.bind("<B1-Motion>", self.on_mouse_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_mouse_up)
        self.canvas.bind("<Configure>", self.on_canvas_resize)

        footer = tk.Frame(self.root, bg="#e2e8f0", height=34)
        footer.pack(fill=tk.X, side=tk.BOTTOM)
        footer.pack_propagate(False)
        tk.Label(footer, textvariable=self.status_var, bg="#e2e8f0", fg="#334155",
                 font=("Arial", 9), anchor="w").pack(side=tk.LEFT, padx=12, fill=tk.X, expand=True)
        tk.Label(footer, text=f"{DEVELOPER}  |  {EMAIL}", bg="#e2e8f0", fg="#475569",
                 font=("Arial", 9)).pack(side=tk.RIGHT, padx=12)

    def _button(self, parent, text, command, style=None):
        btn = ttk.Button(parent, text=text, command=command, style=style or "TButton")
        btn.pack(side=tk.LEFT, padx=2)
        return btn

    def _slider(self, parent, label, variable, low, high):
        row = ttk.Frame(parent)
        row.pack(fill=tk.X, pady=3)
        ttk.Label(row, text=label, width=8).pack(side=tk.LEFT)
        value_label = ttk.Label(row, text=f"{variable.get():.1f}", width=4)
        value_label.pack(side=tk.RIGHT)
        scale = ttk.Scale(row, from_=low, to=high, variable=variable, orient=tk.HORIZONTAL,
                          command=lambda v, lbl=value_label: self._slider_changed(lbl, v))
        scale.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        scale.bind("<ButtonRelease-1>", lambda e: self.refresh_preview())

    @staticmethod
    def _slider_changed(label, value):
        label.configure(text=f"{float(value):.1f}")

    def _bind_shortcuts(self):
        self.root.bind("<Control-o>", lambda e: self.open_image())
        self.root.bind("<Control-s>", lambda e: self.save_image())
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<Escape>", lambda e: self._on_escape())
        self.root.bind("<Button-3>", lambda e: self.cancel_perspective())

    def _on_escape(self):
        if self.perspective_mode:
            self.cancel_perspective()
        else:
            self.clear_crop()

    def _status(self, text):
        self.status_var.set(text)

    # ------------------------------------------------------------------
    # تغيير الـ preset يملأ المقاس تلقائياً حتى يتوافق مع نسبة القص
    # ------------------------------------------------------------------
    def _on_preset_changed(self, event=None):
        preset = PRESETS.get(self.crop_preset_var.get())
        if preset:
            self.width_var.set(f"{preset[0] / 10:g}")
            self.height_var.set(f"{preset[1] / 10:g}")
            self.clear_crop()
            self.refresh_preview()
            self._status(
                f"المقاس: {preset[0]:g}×{preset[1]:g} مم — اسحب على الصورة لتحديد القص."
            )
        else:
            self._status("اسحب بالماوس لتحديد منطقة القص.")

    # ------------------------------------------------------------------
    # معالجة الصور
    # ------------------------------------------------------------------
    def open_image(self):
        path = filedialog.askopenfilename(
            title="اختر صورة",
            filetypes=[("ملفات الصور", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp"),
                       ("كل الملفات", "*.*")]
        )
        if not path:
            return
        try:
            with Image.open(path) as source:
                image = to_rgb(source)
            self.original_image = image.copy()
            self.working_image = image.copy()
            self.image_path = path
            self.undo_stack.clear()
            self.perspective_mode = False
            self.perspective_points = []
            self.reset_adjustments(quiet=True)
            self.clear_crop()
            self.refresh_preview()
            self._status(f"تم تحميل {Path(path).name} — {image.width}×{image.height} بكسل")
        except Exception as exc:
            messagebox.showerror("تعذر فتح الصورة", str(exc))

    def _push_undo(self):
        if self.working_image is not None:
            self.undo_stack.append(self.working_image.copy())
            if len(self.undo_stack) > 15:
                self.undo_stack.pop(0)

    def undo(self):
        if not self.undo_stack:
            self._status("لا توجد عملية سابقة للتراجع عنها.")
            return
        self.working_image = self.undo_stack.pop()
        self.perspective_mode = False
        self.perspective_points = []
        self.clear_crop()
        self.refresh_preview()
        self._status("تم التراجع عن آخر عملية.")

    def reset_image(self):
        if self.original_image is None:
            return
        self._push_undo()
        self.working_image = self.original_image.copy()
        self.perspective_mode = False
        self.perspective_points = []
        self.reset_adjustments(quiet=True)
        self.clear_crop()
        self.refresh_preview()
        self._status("تمت إعادة الصورة إلى الأصل.")

    def reset_adjustments(self, quiet=False):
        self.bw_var.set(False)
        self.auto_contrast_var.set(False)
        self.brightness_var.set(1.0)
        self.contrast_var.set(1.0)
        self.sharpness_var.set(1.0)
        if not quiet:
            self.refresh_preview()

    def rotate(self):
        if self.working_image is None:
            return
        self._push_undo()
        self.working_image = self.working_image.rotate(90, expand=True)
        self.clear_crop()
        self.refresh_preview()
        self._status("تم تدوير الصورة 90 درجة.")

    def process_image(self):
        if self.working_image is None:
            return None
        img = self.working_image.copy()
        img = ImageEnhance.Brightness(img).enhance(float(self.brightness_var.get()))
        img = ImageEnhance.Contrast(img).enhance(float(self.contrast_var.get()))
        img = ImageEnhance.Sharpness(img).enhance(float(self.sharpness_var.get()))
        if self.auto_contrast_var.get():
            img = ImageOps.autocontrast(img, cutoff=1)
        if self.bw_var.get():
            gray = ImageOps.grayscale(img)
            img = ImageOps.autocontrast(gray, cutoff=2).convert("RGB")
        return img

    # ------------------------------------------------------------------
    # المعاينة
    # ------------------------------------------------------------------
    def refresh_preview(self):
        if self.working_image is None:
            self.canvas.delete("all")
            return
        if self.preview_job:
            self.root.after_cancel(self.preview_job)
        self.preview_job = self.root.after(80, self._render_preview)

    def _render_preview(self):
        self.preview_job = None
        if self.working_image is None:
            return
        try:
            image = self.process_image()
            self.canvas.update_idletasks()
            cw = max(self.canvas.winfo_width(), 100)
            ch = max(self.canvas.winfo_height(), 100)
            iw, ih = image.size
            scale = min((cw - 50) / iw, (ch - 50) / ih, 1.0)
            scale = max(scale, 0.001)
            dw, dh = max(1, int(iw * scale)), max(1, int(ih * scale))
            display = image.resize((dw, dh), Image.Resampling.LANCZOS)
            self.display_photo = ImageTk.PhotoImage(display)
            x, y = (cw - dw) // 2, (ch - dh) // 2
            self.image_bounds = (x, y, x + dw, y + dh)
            self.scale = scale
            self.canvas.delete("all")
            self.canvas.create_image(x, y, anchor=tk.NW, image=self.display_photo)
            self.canvas.create_rectangle(x, y, x + dw, y + dh, outline="#93c5fd", width=1)

            # إعادة رسم نقاط المنظور إذا كان الوضع نشطاً
            if self.perspective_mode and self.perspective_points:
                for idx, (px, py) in enumerate(self.perspective_points, 1):
                    self.canvas.create_oval(px - 6, py - 6, px + 6, py + 6,
                                            outline="#f59e0b", width=2, tags="perspective")
                    self.canvas.create_text(px, py - 14, text=str(idx),
                                            fill="#f59e0b",
                                            font=("Arial", 11, "bold"),
                                            tags="perspective")

            self._status(f"معاينة: {iw}×{ih} بكسل | الطباعة: {self.width_var.get()}×{self.height_var.get()} سم")
        except Exception as exc:
            self._status(f"خطأ في المعاينة: {exc}")

    def on_canvas_resize(self, event):
        if self.working_image is not None:
            self.refresh_preview()

    # ------------------------------------------------------------------
    # الماوس — يتفرّع بين وضع القص ووضع المنظور
    # ------------------------------------------------------------------
    def on_mouse_down(self, event):
        if self.working_image is None:
            return
        if self.perspective_mode:
            self._on_perspective_click(event)
            return
        x1, y1, x2, y2 = self.image_bounds
        if not (x1 <= event.x <= x2 and y1 <= event.y <= y2):
            return
        self.crop_start = (event.x, event.y)
        if self.crop_rect:
            self.canvas.delete(self.crop_rect)
            self.crop_rect = None

    def _constrained_crop_endpoint(self, start_x, start_y, end_x, end_y):
        bx1, by1, bx2, by2 = self.image_bounds
        x = min(max(end_x, bx1), bx2)
        y = min(max(end_y, by1), by2)
        preset = PRESETS.get(self.crop_preset_var.get())
        if preset:
            ratio = preset[0] / preset[1]
            dx, dy = x - start_x, y - start_y
            sign_x = 1 if dx >= 0 else -1
            sign_y = 1 if dy >= 0 else -1
            width, height = abs(dx), abs(dy)
            if width / max(height, 1) > ratio:
                width = height * ratio
            else:
                height = width / ratio
            x = start_x + sign_x * width
            y = start_y + sign_y * height
            # Keep the fixed-ratio selection within the displayed image.
            if x < bx1 or x > bx2:
                width = min(width, abs((bx1 if x < bx1 else bx2) - start_x))
                height = width / ratio
                x = start_x + sign_x * width
                y = start_y + sign_y * height
            if y < by1 or y > by2:
                height = min(height, abs((by1 if y < by1 else by2) - start_y))
                width = height * ratio
                x = start_x + sign_x * width
                y = start_y + sign_y * height
        return x, y

    def on_mouse_drag(self, event):
        if self.perspective_mode or self.crop_start is None:
            return
        sx, sy = self.crop_start
        x, y = self._constrained_crop_endpoint(sx, sy, event.x, event.y)
        if self.crop_rect:
            self.canvas.delete(self.crop_rect)
        self.crop_rect = self.canvas.create_rectangle(sx, sy, x, y, outline="#22c55e",
                                                       width=2, dash=(5, 3))

    def on_mouse_up(self, event):
        if self.perspective_mode:
            return
        if self.crop_start is None or self.working_image is None:
            return
        sx, sy = self.crop_start
        ex, ey = self._constrained_crop_endpoint(sx, sy, event.x, event.y)
        self.crop_start = None
        bx1, by1, bx2, by2 = self.image_bounds
        x1, x2 = sorted((sx, ex))
        y1, y2 = sorted((sy, ey))
        if x2 - x1 < 4 or y2 - y1 < 4:
            self.clear_crop()
            return
        scale = self.scale
        left = max(0, min(self.working_image.width, round((x1 - bx1) / scale)))
        top = max(0, min(self.working_image.height, round((y1 - by1) / scale)))
        right = max(0, min(self.working_image.width, round((x2 - bx1) / scale)))
        bottom = max(0, min(self.working_image.height, round((y2 - by1) / scale)))
        if right <= left or bottom <= top:
            self.clear_crop()
            return
        self.crop_box_canvas = (left, top, right, bottom)
        self._status(f"منطقة القص: {right-left}×{bottom-top} بكسل — اضغط تطبيق القص.")

    def clear_crop(self):
        self.crop_start = None
        self.crop_box_canvas = None
        if self.crop_rect:
            self.canvas.delete(self.crop_rect)
            self.crop_rect = None

    def apply_crop(self):
        if self.working_image is None or not self.crop_box_canvas:
            messagebox.showinfo("القص", "حدد منطقة القص بالماوس أولاً.")
            return
        self._push_undo()
        self.working_image = self.working_image.crop(self.crop_box_canvas)
        self.clear_crop()
        self.refresh_preview()
        self._status(f"تم القص — {self.working_image.width}×{self.working_image.height} بكسل.")

    # ------------------------------------------------------------------
    # تصحيح المنظور
    # ------------------------------------------------------------------
    def start_perspective(self):
        if self.working_image is None:
            messagebox.showinfo("تصحيح المنظور", "افتح صورة أولاً.")
            return
        if not HAS_NUMPY:
            messagebox.showerror(
                "تصحيح المنظور",
                "هذه الخاصية تتطلب تثبيت numpy:\n\npip install numpy"
            )
            return
        self.clear_crop()
        self.perspective_mode = True
        self.perspective_points = []
        self.canvas.delete("perspective")
        self.canvas.configure(cursor="tcross")
        self._status("انقر الزوايا الأربع: ↖ أعلى-يسار ← ↗ أعلى-يمين ← ↘ أسفل-يمين ← ↙ أسفل-يسار "
                     "(زر أيمن أو Esc للإلغاء)")

    def cancel_perspective(self):
        if not self.perspective_mode:
            return
        self.perspective_mode = False
        self.perspective_points = []
        self.canvas.delete("perspective")
        self.canvas.configure(cursor="crosshair")
        self._status("أُلغي تصحيح المنظور.")

    def _on_perspective_click(self, event):
        bx1, by1, bx2, by2 = self.image_bounds
        if not (bx1 <= event.x <= bx2 and by1 <= event.y <= by2):
            return
        self.perspective_points.append((event.x, event.y))
        idx = len(self.perspective_points)
        self.canvas.create_oval(event.x - 6, event.y - 6, event.x + 6, event.y + 6,
                                outline="#f59e0b", width=2, tags="perspective")
        self.canvas.create_text(event.x, event.y - 14, text=str(idx),
                                fill="#f59e0b", font=("Arial", 11, "bold"),
                                tags="perspective")
        if idx == 4:
            self.perspective_mode = False
            self.root.after(30, self._apply_perspective)
        else:
            self._status(f"الزاوية {idx}/4 — تابع النقر...")

    def _apply_perspective(self):
        if len(self.perspective_points) != 4:
            return
        self.canvas.configure(cursor="crosshair")

        # تحويل إحداثيات الـ canvas إلى إحداثيات الصورة الأصلية
        bx1, by1, _, _ = self.image_bounds
        scale = self.scale
        src_quad = [((px - bx1) / scale, (py - by1) / scale)
                    for px, py in self.perspective_points]

        # تحديد المقاس الناتج
        preset = PRESETS.get(self.crop_preset_var.get())
        if preset:
            try:
                dpi = positive_float(self.dpi_var.get(), "DPI")
            except ValueError as exc:
                messagebox.showerror("خطأ", str(exc))
                self.cancel_perspective()
                return
            out_w = max(1, round(preset[0] / 25.4 * dpi))
            out_h = max(1, round(preset[1] / 25.4 * dpi))
        else:
            xs = [p[0] for p in src_quad]
            ys = [p[1] for p in src_quad]
            out_w = max(1, round(max(xs) - min(xs)))
            out_h = max(1, round(max(ys) - min(ys)))

        dst_quad = [(0, 0), (out_w, 0), (out_w, out_h), (0, out_h)]
        try:
            coeffs = perspective_coeffs(dst_quad, src_quad)
            self._push_undo()
            self.working_image = self.working_image.transform(
                (out_w, out_h), Image.PERSPECTIVE, coeffs,
                resample=Image.Resampling.BICUBIC,
                fillcolor=(255, 255, 255)
            )
            self.canvas.delete("perspective")
            self.perspective_points = []
            self.clear_crop()
            self.refresh_preview()
            self._status(f"تم تصحيح المنظور — {out_w}×{out_h} بكسل.")
        except np.linalg.LinAlgError:
            messagebox.showerror("خطأ", "النقاط المحددة لا تصلح (ربما على استقامة واحدة). أعد المحاولة.")
            self.perspective_points = []
            self.canvas.delete("perspective")
        except Exception as exc:
            messagebox.showerror("خطأ في تصحيح المنظور", str(exc))
            self.perspective_points = []
            self.canvas.delete("perspective")

    # ------------------------------------------------------------------
    # تجهيز مخرجات الطباعة
    # ------------------------------------------------------------------
    def _target_pixels(self, image, width_cm, height_cm, dpi):
        target_w = max(1, round(width_cm / 2.54 * dpi))
        target_h = max(1, round(height_cm / 2.54 * dpi))
        fitted = ImageOps.fit(image, (target_w, target_h), method=Image.Resampling.LANCZOS,
                              centering=(0.5, 0.5))
        return fitted

    def _get_processed_for_output(self):
        if self.working_image is None:
            raise ValueError("افتح صورة أولاً.")
        image = self.process_image()
        dpi = positive_float(self.dpi_var.get(), "DPI")
        if dpi < 30 or dpi > 1200:
            raise ValueError("قيمة DPI يجب أن تكون بين 30 و1200.")
        return image, dpi

    def _quality_warning(self, image, width_cm, height_cm, dpi):
        """Return a warning string if the source image is too small for the target print."""
        target_w = round(width_cm / 2.54 * dpi)
        target_h = round(height_cm / 2.54 * dpi)
        if image.width < target_w or image.height < target_h:
            ratio = min(image.width / max(target_w, 1),
                        image.height / max(target_h, 1)) * 100
            return (
                f"⚠ دقة الصورة الحالية ({image.width}×{image.height} بكسل)\n"
                f"أقل من المطلوب للطباعة الحادة ({target_w}×{target_h} بكسل)\n"
                f"عند {dpi:g} DPI — جودة الطباعة ستكون حوالي {ratio:.0f}%.\n\n"
                "هل تريد المتابعة على أي حال؟"
            )
        return None

    def _single_pdf(self, image, path, width_cm, height_cm, dpi):
        if not HAS_REPORTLAB:
            target = self._target_pixels(image, width_cm, height_cm, dpi)
            target.save(path, "PDF", resolution=dpi)
            return
        target = self._target_pixels(image, width_cm, height_cm, dpi)
        page_w, page_h = width_cm * 10 * mm, height_cm * 10 * mm
        pdf = pdf_canvas.Canvas(path, pagesize=(page_w, page_h))
        pdf.drawImage(ImageReader(target), 0, 0, width=page_w, height=page_h)
        pdf.save()

    def _draw_cut_marks(self, pdf, x, y, w, h, length=2.5 * mm):
        """Draw L-shaped crop marks at the four corners of the image rectangle."""
        pdf.saveState()
        pdf.setStrokeColorRGB(0.35, 0.35, 0.35)
        pdf.setLineWidth(0.2)
        for cx, cy, dx, dy in [
            (x, y, -1, -1), (x + w, y, 1, -1),
            (x, y + h, -1, 1), (x + w, y + h, 1, 1),
        ]:
            pdf.line(cx, cy, cx + dx * length, cy)
            pdf.line(cx, cy, cx, cy + dy * length)
        pdf.restoreState()

    def _sheet_pdf(self, image, path, copies, margin_mm, spacing_mm, dpi,
                   bleed_mm=0.0, cutmarks=True):
        if not HAS_REPORTLAB:
            raise RuntimeError("تخطيط عدة صور على ورقة A4 يتطلب تثبيت ReportLab: pip install reportlab")
        page_w, page_h = A4
        margin = margin_mm * mm
        spacing = spacing_mm * mm
        photo_w_cm = positive_float(self.width_var.get(), "عرض الصورة")
        photo_h_cm = positive_float(self.height_var.get(), "ارتفاع الصورة")
        bleed_cm = max(0.0, float(bleed_mm)) / 10.0
        cell_w_cm = photo_w_cm + 2 * bleed_cm
        cell_h_cm = photo_h_cm + 2 * bleed_cm

        photo_w, photo_h = photo_w_cm * 10 * mm, photo_h_cm * 10 * mm
        bleed = bleed_cm * 10 * mm
        cell_w, cell_h = cell_w_cm * 10 * mm, cell_h_cm * 10 * mm

        if cell_w + 2 * margin > page_w or cell_h + 2 * margin > page_h:
            raise ValueError("مقاس الصورة أكبر من المساحة المتاحة في ورقة A4.")

        cols = max(1, int((page_w - 2 * margin + spacing) // (cell_w + spacing)))
        rows = max(1, int((page_h - 2 * margin + spacing) // (cell_h + spacing)))
        capacity = cols * rows
        if capacity < 1:
            raise ValueError("لا يمكن وضع الصورة بالمقاس الحالي على ورقة A4.")

        if copies > capacity:
            messagebox.showinfo(
                "سعة الورقة",
                f"الورقة تتسع لـ {capacity} صورة فقط بالمقاس الحالي.\n"
                f"سيتم وضع {capacity} صورة."
            )
        count = min(copies, capacity)

        # نُجهّز الصورة بحجم الخلية (بما فيها هامش القص) حتى يغطي القص الحواف
        target = self._target_pixels(image, cell_w_cm, cell_h_cm, dpi)
        pdf = pdf_canvas.Canvas(path, pagesize=A4)
        for index in range(count):
            row, col = divmod(index, cols)
            x = margin + col * (cell_w + spacing)
            y = page_h - margin - (row + 1) * cell_h - row * spacing
            pdf.drawImage(ImageReader(target), x, y, width=cell_w, height=cell_h)
            if cutmarks:
                self._draw_cut_marks(pdf, x + bleed, y + bleed, photo_w, photo_h)
        pdf.save()
        return count, capacity

    def _make_pdf(self, path):
        image, dpi = self._get_processed_for_output()

        # فحص جودة قبل المتابعة
        try:
            w_check = positive_float(self.width_var.get(), "العرض")
            h_check = positive_float(self.height_var.get(), "الارتفاع")
            warning = self._quality_warning(image, w_check, h_check, dpi)
            if warning and not messagebox.askyesno("تحذير جودة الطباعة", warning):
                raise UserCancelled()
        except ValueError:
            pass  # التحقق التفصيلي يتم لاحقاً

        mode = self.print_mode_var.get()
        if mode == "single":
            w = positive_float(self.width_var.get(), "العرض")
            h = positive_float(self.height_var.get(), "الارتفاع")
            self._single_pdf(image, path, w, h, dpi)
            return f"صفحة بمقاس {w:g}×{h:g} سم، بدقة {dpi:g} DPI."

        copies = int(positive_float(self.copies_var.get(), "عدد الصور"))
        if copies > 100:
            raise ValueError("الحد الأقصى لعدد الصور هو 100.")
        margin = float(self.margin_var.get().replace(",", "."))
        spacing = float(self.spacing_var.get().replace(",", "."))
        bleed = float(self.bleed_var.get().replace(",", "."))
        if margin < 0 or spacing < 0 or bleed < 0:
            raise ValueError("الهامش والمسافة والقص الإضافي لا يمكن أن تكون سالبة.")

        count, capacity = self._sheet_pdf(
            image, path, copies, margin, spacing, dpi, bleed,
            self.cutmarks_var.get()
        )
        return (f"ورقة A4: تم وضع {count} صورة من أصل {copies} مطلوبة "
                f"(السعة القصوى {capacity})، بدقة {dpi:g} DPI.")

    # ------------------------------------------------------------------
    # التصدير والحفظ والطباعة
    # ------------------------------------------------------------------
    def export_pdf(self):
        if self.working_image is None:
            messagebox.showinfo("تصدير PDF", "افتح صورة أولاً.")
            return
        path = filedialog.asksaveasfilename(title="تصدير ملف PDF", defaultextension=".pdf",
                                            filetypes=[("PDF", "*.pdf")])
        if not path:
            return
        try:
            description = self._make_pdf(path)
            self._status(f"تم إنشاء PDF: {Path(path).name}")
            messagebox.showinfo("تم التصدير", f"تم إنشاء الملف بنجاح.\n{description}\n\n{path}")
        except UserCancelled:
            self._status("أُلغيت العملية.")
        except Exception as exc:
            messagebox.showerror("خطأ في PDF", str(exc))

    def save_image(self):
        if self.working_image is None:
            messagebox.showinfo("حفظ", "افتح صورة أولاً.")
            return
        path = filedialog.asksaveasfilename(
            title="حفظ الصورة", defaultextension=".jpg",
            filetypes=[("JPEG", "*.jpg"), ("PNG", "*.png"), ("TIFF", "*.tif")]
        )
        if not path:
            return
        try:
            image, dpi = self._get_processed_for_output()
            ext = Path(path).suffix.lower()
            if ext in (".jpg", ".jpeg"):
                image.save(path, "JPEG", quality=95, optimize=True, dpi=(dpi, dpi))
            elif ext in (".tif", ".tiff"):
                image.save(path, "TIFF", dpi=(dpi, dpi))
            else:
                image.save(path, "PNG", optimize=True, dpi=(dpi, dpi))
            self._status(f"تم حفظ الصورة: {Path(path).name}")
            messagebox.showinfo("تم الحفظ", f"تم حفظ الصورة بنجاح:\n{path}")
        except Exception as exc:
            messagebox.showerror("خطأ في الحفظ", str(exc))

    def print_output(self):
        if self.working_image is None:
            messagebox.showinfo("الطباعة", "افتح صورة أولاً.")
            return
        try:
            fd, pdf_path = tempfile.mkstemp(prefix="nassim_print_", suffix=".pdf")
            os.close(fd)
            description = self._make_pdf(pdf_path)
            system = platform.system()
            if system == "Windows":
                os.startfile(pdf_path, "print")
            elif system == "Darwin":
                subprocess.Popen(["lp", pdf_path])
            else:
                result = subprocess.run(["lp", pdf_path], check=False, timeout=15,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                if result.returncode != 0:
                    subprocess.Popen(["xdg-open", pdf_path])
            self._status(f"تم تجهيز ملف الطباعة: {description}")
            messagebox.showinfo("ملف الطباعة جاهز",
                                f"تم إنشاء PDF وإرساله إلى خدمة الطباعة أو فتحه.\n\n{description}\n\n{pdf_path}\n\n"
                                "في نافذة الطباعة تأكد من اختيار Actual Size / الحجم الفعلي أو 100%، "
                                "وألغِ خيار Fit to page إذا كان يؤثر في المقاس.")
        except UserCancelled:
            self._status("أُلغيت عملية الطباعة.")
        except FileNotFoundError:
            messagebox.showerror("تعذر الطباعة", "لم يتم العثور على برنامج/خدمة الطباعة في النظام.")
        except Exception as exc:
            messagebox.showerror("خطأ في الطباعة", str(exc))


def main():
    if not HAS_REPORTLAB:
        print("ملاحظة: ReportLab غير مثبتة. ثبّتها لدعم تخطيط A4 متعدد الصور:")
        print("    pip install reportlab")
    if not HAS_NUMPY:
        print("ملاحظة: numpy غير مثبتة. ثبّتها لتفعيل تصحيح المنظور:")
        print("    pip install numpy")
    root = tk.Tk()
    app = NassimImageStudio(root)
    root.mainloop()


if __name__ == "__main__":
    main()