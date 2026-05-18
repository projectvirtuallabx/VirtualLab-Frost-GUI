import tkinter as tk
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from widgets import FrameLogWidget


class UiMixin:
    _BG = "#f4f5f7"
    _CARD = "#fbfbfd"
    _EDGE = "#ececf1"
    _TEXT = "#4f4f5b"
    _SUB = "#8f8f9b"
    _GREEN = "#48b38c"
    _RED = "#e05a6d"
    _BLUE = "#5d90e7"
    _BTN_RADIUS = 12
    _BTN_HEIGHT = 44
    _CONTROL_COL_MINSIZE = 380

    class _NoopBadge:
        def set_state(self, text: str, color: str, pulse: bool = True):
            _ = (text, color, pulse)

    class _NoopSparkline:
        def push(self, value: float):
            _ = value

    def _load_logo_image(self):
        logo_candidates = [
            Path(__file__).resolve().parent / "assets" / "logo3.png",
        ]
        for p in logo_candidates:
            try:
                if p.exists():
                    img = Image.open(p)
                    return ctk.CTkImage(light_image=img, dark_image=img, size=(34, 34))
            except Exception:
                continue
        return None

    def _layout_cam_viewport(self, event):
        if event.widget is not self._cam_holder:
            return
        w, h = event.width, event.height
        if w < 24 or h < 24:
            return
        tw = w
        th = int(round(tw * 9 / 16))
        if th > h:
            th = h
            tw = int(round(th * 16 / 9))
        geom = (tw, th)
        if geom == self._last_cam_viewport_geom:
            return
        self._last_cam_viewport_geom = geom
        self._cam_disp_w = tw
        self._cam_disp_h = th
        if getattr(self, "_cam_res_label", None) is not None:
            self._cam_res_label.configure(text=f"{tw}x{th} (16:9)")
        if hasattr(self, "_cam_canvas") and hasattr(self, "_sync_cam_canvas_geometry"):
            self._sync_cam_canvas_geometry()

    def _build_ui(self):
        root = ctk.CTkFrame(self, fg_color=self._BG, corner_radius=0)
        root.grid(row=0, column=0, sticky="nsew")
        root.grid_rowconfigure(1, weight=1)
        root.grid_columnconfigure(0, weight=1)
        self._build_header(root)

        body = ctk.CTkFrame(root, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 10))
        body.grid_rowconfigure(0, weight=11)
        body.grid_rowconfigure(1, weight=10)
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=0, minsize=self._CONTROL_COL_MINSIZE)

        self._build_camera_panel(body)
        self._build_frame_log(body)
        self._build_control_panel(body)

    def _build_header(self, parent):
        hdr = ctk.CTkFrame(parent, fg_color=self._BG, corner_radius=0, height=86)
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_propagate(False)
        hdr.grid_columnconfigure(1, weight=1)

        left = ctk.CTkFrame(hdr, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w", padx=(14, 8), pady=8)
        self._logo_image = self._load_logo_image()
        if self._logo_image is not None:
            ctk.CTkLabel(left, text="", image=self._logo_image).pack(side="left")
        else:
            ctk.CTkLabel(left, text="FROST", font=("Segoe UI", 24, "bold"), text_color=self._TEXT).pack(side="left")

        right = ctk.CTkFrame(hdr, fg_color="transparent")
        right.grid(row=0, column=2, sticky="e", padx=(0, 14), pady=8)
        self._clock_label = ctk.CTkLabel(right, text="--:--:--", font=("Segoe UI", 30, "bold"), text_color=self._TEXT)
        self._clock_label.grid(row=0, column=0, sticky="e")
        self._uptime_label = ctk.CTkLabel(right, text="Uptime: 00:00:00", font=("Segoe UI", 12), text_color=self._SUB)
        self._uptime_label.grid(row=1, column=0, sticky="e")
        ctk.CTkButton(
            right,
            text="EXIT",
            command=self._on_quit,
            fg_color=self._RED,
            hover_color="#d64d62",
            font=("Segoe UI", 13, "bold"),
            width=108,
            height=38,
            corner_radius=10,
        ).grid(row=0, column=1, rowspan=2, padx=(14, 0))

    def _build_camera_panel(self, parent):
        panel = ctk.CTkFrame(parent, fg_color=self._CARD, corner_radius=14, border_color=self._EDGE, border_width=1)
        panel.grid(row=0, column=0, sticky="nsew", padx=(0, 10), pady=(0, 8))
        panel.grid_rowconfigure(1, weight=1)
        panel.grid_columnconfigure(0, weight=1)

        tbar = ctk.CTkFrame(panel, fg_color="transparent")
        tbar.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 4))
        tbar.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(tbar, text="CAMERA VIEW", font=("Segoe UI", 14, "bold"), text_color=self._TEXT).grid(
            row=0, column=0, sticky="w"
        )
        self._cam_res_label = ctk.CTkLabel(tbar, text="(16:9)", font=("Consolas", 10), text_color=self._SUB)
        self._cam_res_label.grid(row=0, column=1, sticky="e")

        self._cam_holder = ctk.CTkFrame(panel, fg_color="transparent")
        self._cam_holder.grid(row=1, column=0, sticky="nsew", padx=8, pady=0)
        self._cam_holder.bind("<Configure>", self._layout_cam_viewport)
        self._cam_canvas = tk.Canvas(self._cam_holder, bg="#d4d7df", highlightthickness=0, bd=0)
        self._cam_canvas_photo = None

        footer = ctk.CTkFrame(panel, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", padx=10, pady=(2, 6))
        footer.grid_columnconfigure(1, weight=1)
        self._fps_label = ctk.CTkLabel(footer, text="FPS: --", font=("Consolas", 10), text_color=self._SUB)
        self._fps_label.grid(row=0, column=0, sticky="w")
        self._detect_label = ctk.CTkLabel(footer, text="No detection active", font=("Consolas", 10), text_color=self._SUB)
        self._detect_label.grid(row=0, column=1, sticky="e")

        self._cam_badge = self._NoopBadge()
        self._fps_counter = 0
        import time as _t

        self._fps_last_ts = _t.time()

    def _build_frame_log(self, parent):
        self.log_widget = FrameLogWidget(parent, fg_color=self._CARD, corner_radius=14, border_color=self._EDGE, border_width=1)
        self.log_widget.grid(row=1, column=0, sticky="nsew", padx=(0, 10), pady=0)

    def _section_label(self, parent, text, row):
        f = ctk.CTkFrame(parent, fg_color="transparent")
        f.grid(row=row, column=0, sticky="ew", padx=10, pady=(8, 2))
        ctk.CTkLabel(f, text=text, font=("Segoe UI", 14, "bold"), text_color=self._TEXT).grid(row=0, column=0, sticky="w")

    def _make_toggle_btn(self, parent, text, color, command):
        return ctk.CTkButton(
            parent,
            text=text,
            command=command,
            fg_color=color,
            hover_color=self._lighten(color),
            text_color="#ffffff",
            font=("Segoe UI", 15, "bold"),
            corner_radius=self._BTN_RADIUS,
            height=self._BTN_HEIGHT,
        )

    @staticmethod
    def _lighten(hex_color: str, amount=28) -> str:
        hex_color = hex_color.lstrip("#")
        r, g, b = (int(hex_color[i : i + 2], 16) for i in (0, 2, 4))
        r = min(255, r + amount)
        g = min(255, g + amount)
        b = min(255, b + amount)
        return f"#{r:02x}{g:02x}{b:02x}"

    def _build_control_panel(self, parent):
        ctrl = ctk.CTkScrollableFrame(
            parent,
            fg_color=self._CARD,
            corner_radius=14,
            border_color=self._EDGE,
            border_width=1,
            scrollbar_button_color="#d5d7df",
            scrollbar_button_hover_color="#c3c6d1",
        )
        ctrl.grid(row=0, column=1, rowspan=2, sticky="nsew", padx=0, pady=0)
        ctrl.grid_columnconfigure(0, weight=1)

        self._section_label(ctrl, "MICROPHONE", row=0)
        mic_row = ctk.CTkFrame(ctrl, fg_color="transparent")
        mic_row.grid(row=1, column=0, sticky="ew", padx=14, pady=(2, 0))
        mic_row.grid_columnconfigure(0, weight=1)
        self.mic_toggle_btn = self._make_toggle_btn(mic_row, text="MIC OFF", color=self._RED, command=self._toggle_mic)
        self.mic_toggle_btn.grid(row=0, column=0, sticky="ew")
        self._mic_badge = self._NoopBadge()

        self._section_label(ctrl, "CAMERA", row=2)
        cam_row = ctk.CTkFrame(ctrl, fg_color="transparent")
        cam_row.grid(row=3, column=0, sticky="ew", padx=14, pady=(2, 0))
        cam_row.grid_columnconfigure(0, weight=1)
        self.cam_toggle_btn = self._make_toggle_btn(cam_row, text="CAM ON", color=self._GREEN, command=self._toggle_cam)
        self.cam_toggle_btn.grid(row=0, column=0, sticky="ew")

        self._section_label(ctrl, "BOTTLE CONTROL", row=4)
        bottle_frame = ctk.CTkFrame(ctrl, fg_color="transparent")
        bottle_frame.grid(row=5, column=0, sticky="ew", padx=14, pady=(2, 0))
        bottle_frame.grid_columnconfigure((0, 1), weight=1)
        self.place_btn = ctk.CTkButton(
            bottle_frame,
            text="Place",
            command=self._place_bottle,
            fg_color=self._BLUE,
            hover_color=self._lighten(self._BLUE),
            text_color="#ffffff",
            font=("Segoe UI", 15, "bold"),
            corner_radius=self._BTN_RADIUS,
            height=self._BTN_HEIGHT,
        )
        self.place_btn.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        self.remove_btn = ctk.CTkButton(
            bottle_frame,
            text="Remove",
            command=self._remove_bottle,
            state="disabled",
            fg_color="#ececf2",
            hover_color="#dbdce4",
            text_color=self._RED,
            font=("Segoe UI", 15, "bold"),
            corner_radius=self._BTN_RADIUS,
            height=self._BTN_HEIGHT,
        )
        self.remove_btn.grid(row=0, column=1, sticky="ew", padx=(4, 0))

        self._section_label(ctrl, "WEIGHT", row=6)
        weight_card = ctk.CTkFrame(ctrl, fg_color="#f4f4f8", corner_radius=12, border_color=self._EDGE, border_width=1)
        weight_card.grid(row=7, column=0, sticky="ew", padx=14, pady=(4, 0))
        weight_card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(weight_card, text="Measured", font=("Segoe UI", 12), text_color=self._SUB).grid(
            row=0, column=0, padx=12, pady=(10, 0), sticky="w"
        )
        self._weight_current_label = ctk.CTkLabel(weight_card, text="0 g", font=("Segoe UI", 30, "bold"), text_color=self._TEXT)
        self._weight_current_label.grid(row=1, column=0, padx=12, pady=(2, 10), sticky="w")

        self._section_label(ctrl, "TEMPERATURE", row=8)
        temp_wrap = ctk.CTkFrame(ctrl, fg_color="#f4f4f8", corner_radius=12, border_color=self._EDGE, border_width=1)
        temp_wrap.grid(row=9, column=0, sticky="ew", padx=14, pady=(4, 8))
        temp_wrap.grid_columnconfigure(0, weight=1)
        self.big_temp_label = ctk.CTkLabel(temp_wrap, text="--.-°C", font=("Segoe UI", 44, "bold"), text_color="#de8b65")
        self.big_temp_label.grid(row=0, column=0, pady=(10, 2))
        self._temp_source_label = ctk.CTkLabel(temp_wrap, text="Sensor offline", font=("Segoe UI", 11), text_color=self._SUB)
        self._temp_source_label.grid(row=1, column=0, pady=(0, 12))
        self._sparkline = self._NoopSparkline()

        sbar = ctk.CTkFrame(ctrl, fg_color="#f4f4f8", corner_radius=10, border_color=self._EDGE, border_width=1)
        sbar.grid(row=10, column=0, sticky="ew", padx=8, pady=(0, 10))
        sbar.grid_columnconfigure(0, weight=1)
        self._esp32_label = ctk.CTkLabel(sbar, text="ESP32: scanning...", font=("Consolas", 10), text_color=self._SUB)
        self._esp32_label.grid(row=0, column=0, columnspan=2, padx=10, pady=(6, 0), sticky="w")
        self._status_bar_label = ctk.CTkLabel(sbar, text="System ready", font=("Consolas", 10), text_color=self._SUB)
        self._status_bar_label.grid(row=1, column=0, padx=10, pady=(2, 6), sticky="w")
        self._seq_label = ctk.CTkLabel(sbar, text="SEQ #0", font=("Consolas", 10), text_color=self._SUB)
        self._seq_label.grid(row=1, column=1, padx=10, pady=(2, 6), sticky="e")
