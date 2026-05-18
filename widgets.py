"""Custom widgets for Frost Aura v2.0."""

from __future__ import annotations

import datetime
import struct

import customtkinter as ctk

from config import C_SUBTEXT, C_TEXT, LOG_MAX_LINES


class FrameLogWidget(ctk.CTkFrame):
    """Scrollable telemetry frame log with hex breakdown."""

    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self._line_groups = 0
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 4))
        hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            hdr,
            text="FRAME LOG",
            font=("Segoe UI", 14, "bold"),
            text_color=C_TEXT,
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(
            hdr,
            text="Clear",
            width=56,
            height=24,
            font=("Segoe UI", 11),
            fg_color="#ececf2",
            hover_color="#dbdce4",
            text_color=C_SUBTEXT,
            command=self._clear,
        ).grid(row=0, column=1, sticky="e")

        self._text = ctk.CTkTextbox(
            self,
            wrap="none",
            font=("Consolas", 11),
            text_color=C_TEXT,
            fg_color="#f0f1f5",
            scrollbar_button_color="#d5d7df",
        )
        self._text.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self._text.configure(state="disabled")

    def _clear(self):
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        self._text.configure(state="disabled")
        self._line_groups = 0

    def log_frame(self, label: str, frame: bytes, annotation: dict | None = None):
        annotation = annotation or {}
        self._text.configure(state="normal")
        ts = datetime.datetime.now().strftime("%H:%M:%S")

        self._text.insert("end", f"\n[{ts}] {label}\n")
        hex_str = " ".join(f"{b:02X}" for b in frame)
        self._text.insert("end", f"  Raw: {hex_str}\n")

        if len(frame) >= 9:
            d = frame[0]
            d_desc = "Place bottle" if d == 0x00 else ("Remove bottle" if d == 0x01 else "n/a")
            self._text.insert("end", f"  B1 Demand      {d:02X}  {d_desc}\n")

            m = frame[1]
            m_desc = "Mic on" if m == 0x00 else ("Mic off" if m == 0x01 else "n/a")
            self._text.insert("end", f"  B2 Mic         {m:02X}  {m_desc}\n")

            c = frame[2]
            c_desc = "Cam on" if c == 0x00 else ("Cam off" if c == 0x01 else "n/a")
            self._text.insert("end", f"  B3 Cam         {c:02X}  {c_desc}\n")

            temp_raw = struct.unpack(">H", frame[3:5])[0]
            self._text.insert("end", f"  B4-5 Temp      {temp_raw / 10:.1f} °C\n")

            pw = struct.unpack(">H", frame[5:7])[0]
            mw = struct.unpack(">H", frame[7:9])[0]
            self._text.insert("end", f"  B6-7 Weight    {pw} g (demand)\n")
            self._text.insert("end", f"  B8-9 Weight    {mw} g (measured)\n")

        note = annotation.get("note")
        if note:
            self._text.insert("end", f"  Note: {note}\n")

        self._line_groups += 1
        if self._line_groups > LOG_MAX_LINES // 8:
            self._text.delete("1.0", "12.0")
            self._line_groups = max(0, self._line_groups - 1)

        self._text.see("end")
        self._text.configure(state="disabled")
