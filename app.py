import datetime
import struct
import threading
import time
from collections import deque
from typing import Optional

import customtkinter as ctk

from config import (
    C_BG,
    C_TEXT,
    C_SUBTEXT,
    C_DANGER,
    C_SUCCESS,
    C_ACCENT1,
    SPARKLINE_MAX,
    DEFAULT_PLACE_WEIGHT_G,
    ESP32_TELEM_STALE_AFTER_S,
)
from camera import CameraMixin
from telemetry import TelemetryMixin
from ui import UiMixin


class FrostAuraApp(CameraMixin, TelemetryMixin, UiMixin, ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Frost Aura v2.0")
        self.configure(fg_color=C_BG)
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        self.minsize(900, 520)
        self.protocol("WM_DELETE_WINDOW", self._on_quit)
        self._fullscreen = False
        self.bind("<F11>", self._toggle_fullscreen)
        self.bind("<Escape>", self._exit_fullscreen)

        self.running = True
        self.mic_on = False
        self.cam_on = True
        self.bottle_present = False
        self.weight = 0.0
        self.temperature = 4.0
        self.pressured_weight = 0.0
        self._start_time = time.time()

        self._temp_history = deque(maxlen=SPARKLINE_MAX)

        self.cap = None
        self.frame = None
        self.lock = threading.Lock()
        self._camera_error = ""

        self._esp32_ser = None
        self._esp32_port_name = None
        self._esp32_serial_lock = threading.Lock()
        self._esp32_telemetry_time = 0.0
        self._esp32_last_emit_time = 0.0
        self._esp32_humidity_pct = None
        self._esp32_connect_in_progress = False

        self._cam_disp_w = 640
        self._cam_disp_h = 360
        self._last_cam_viewport_geom = None

        self._mic_stream = None
        self._mic_backend_name: Optional[str] = None
        self._mic_device_name: Optional[str] = None
        self._speaker_device_name: Optional[str] = None
        self._mic_last_audio_ts = 0.0
        self._seq = 0
        self._quitting = False
        self._esp32_reader_thread: threading.Thread | None = None

        self._build_ui()
        self._cam_canvas_message("⏳  Initialising camera …", C_SUBTEXT, 18)

        self.after(50, self._apply_initial_window_layout)
        self._update_camera()
        self._update_temperature()
        self._update_uptime()

        # Show UI first; heavy I/O starts after the window is visible
        self.after(100, self._deferred_start_camera)
        self.after(250, self._deferred_start_esp32)

    def _deferred_start_esp32(self):
        if not self.running:
            return
        self._init_esp32_serial()
        if self._esp32_reader_thread is None or not self._esp32_reader_thread.is_alive():
            self._esp32_reader_thread = threading.Thread(
                target=self._esp32_serial_reader_loop, daemon=True, name="ESP32Reader"
            )
            self._esp32_reader_thread.start()
        self.after(1500, self._esp32_reconnect_tick)

    def _apply_initial_window_layout(self):
        self.update_idletasks()
        try:
            self.state("zoomed")
        except Exception:
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            margin = 48
            w = max(self.minsize()[0], sw - 8)
            h = max(self.minsize()[1], sh - margin)
            self.geometry(f"{w}x{h}+0+0")

    def _toggle_fullscreen(self, event=None):
        self._fullscreen = not self._fullscreen
        self.attributes("-fullscreen", self._fullscreen)

    def _exit_fullscreen(self, event=None):
        if self._fullscreen:
            self._fullscreen = False
            self.attributes("-fullscreen", False)

    def _build_frame(self, demand_code: int = 0xFF, mic_code: int = 0xFF, cam_code: int = 0xFF) -> bytes:
        frame = bytearray(19)
        frame[0] = demand_code & 0xFF
        frame[1] = mic_code & 0xFF
        frame[2] = cam_code & 0xFF
        temp_val = max(0, int(self.temperature * 10))
        frame[3:5] = struct.pack(">H", temp_val)
        pw = max(0, int(self.pressured_weight))
        frame[5:7] = struct.pack(">H", pw)
        mw = max(0, int(self.weight))
        frame[7:9] = struct.pack(">H", mw)
        frame[9] = 0x00
        frame[10] = 0x00
        return bytes(frame)

    def _emit(self, frame: bytes, label: str, annotation: dict):
        self._seq += 1
        if hasattr(self, "_seq_label"):
            self._seq_label.configure(text=f"SEQ #{self._seq}")
        self.log_widget.log_frame(label, frame, annotation)

    def _status(self, msg: str):
        self._status_bar_label.configure(text=msg)

    def _toggle_mic(self):
        if not self.mic_on:
            started = self._start_mic_capture()
            if not started:
                self.mic_on = False
                self.mic_toggle_btn.configure(text="MIC  OFF", fg_color=C_DANGER, hover_color=self._lighten(C_DANGER))
                self._mic_badge.set_state("OFF", C_DANGER, pulse=False)
                self._status("Mic capture failed — check microphone permissions/device")
                frame = self._build_frame(mic_code=0x01)
                self._emit(frame, "Mic Toggle", {"note": f"Mic failed to start at {datetime.datetime.now():%H:%M:%S}"})
                return
            self.mic_on = True
            self.mic_toggle_btn.configure(text="MIC  ON", fg_color=C_SUCCESS, hover_color=self._lighten(C_SUCCESS))
            self._mic_badge.set_state("ON", C_SUCCESS, pulse=True)
            if self._mic_device_name:
                if self._speaker_device_name:
                    self._status(f"Mic monitor: {self._mic_device_name} -> {self._speaker_device_name}")
                else:
                    self._status(f"Microphone active ({self._mic_device_name})")
            resp_code = 0x00
        else:
            self._stop_mic_capture()
            self.mic_on = False
            self.mic_toggle_btn.configure(text="MIC  OFF", fg_color=C_DANGER, hover_color=self._lighten(C_DANGER))
            self._mic_badge.set_state("OFF", C_DANGER, pulse=False)
            self._status("Microphone stopped")
            resp_code = 0x01
        frame = self._build_frame(mic_code=resp_code)
        self._emit(frame, "Mic Toggle", {"note": f"Mic toggled {'ON' if self.mic_on else 'OFF'} at {datetime.datetime.now():%H:%M:%S}"})

    def _start_mic_capture(self) -> bool:
        try:
            import sounddevice as sd
        except Exception:
            self._mic_backend_name = None
            self._mic_device_name = None
            self._speaker_device_name = None
            return False

        try:
            devices = sd.query_devices()
            input_index = None
            output_index = None
            for idx, dev in enumerate(devices):
                if input_index is None and int(dev.get("max_input_channels", 0)) > 0:
                    input_index = idx
                if output_index is None and int(dev.get("max_output_channels", 0)) > 0:
                    output_index = idx
                if input_index is not None and output_index is not None:
                    break
            if input_index is None or output_index is None:
                self._mic_backend_name = "sounddevice"
                self._mic_device_name = None
                self._speaker_device_name = None
                return False

            selected_in = devices[input_index]
            selected_out = devices[output_index]
            in_rate = int(selected_in.get("default_samplerate") or 44100)
            out_rate = int(selected_out.get("default_samplerate") or 44100)
            preferred_rates = [in_rate, out_rate, 48000, 44100]
            samplerates = []
            for r in preferred_rates:
                if r > 0 and r not in samplerates:
                    samplerates.append(r)

            stream = None
            last_error = None
            for samplerate in samplerates:
                try:
                    def _duplex_callback(indata, outdata, frames, time_info, status):
                        _ = (frames, time_info, status)
                        self._mic_last_audio_ts = time.time()
                        outdata[:] = indata

                    stream = sd.Stream(
                        device=(input_index, output_index),
                        channels=(1, 1),
                        samplerate=samplerate,
                        callback=_duplex_callback,
                        dtype="float32",
                    )
                    stream.start()
                    break
                except Exception as ex:
                    last_error = ex
                    stream = None

            if stream is None:
                _ = last_error
                self._mic_stream = None
                self._mic_backend_name = "sounddevice"
                self._mic_device_name = None
                self._speaker_device_name = None
                return False

            self._mic_stream = stream
            self._mic_backend_name = "sounddevice"
            self._mic_device_name = str(selected_in.get("name") or f"input #{input_index}")
            self._speaker_device_name = str(selected_out.get("name") or f"output #{output_index}")
            return True
        except Exception:
            self._mic_stream = None
            self._mic_backend_name = "sounddevice"
            self._mic_device_name = None
            self._speaker_device_name = None
            return False

    def _stop_mic_capture(self):
        stream = self._mic_stream
        self._mic_stream = None
        self._speaker_device_name = None
        if stream is None:
            return
        try:
            stream.stop()
        except Exception:
            pass
        try:
            stream.close()
        except Exception:
            pass

    def _toggle_cam(self):
        self.cam_on = not self.cam_on
        if self.cam_on:
            ok = self._open_camera()
            self.cam_toggle_btn.configure(text="CAM  ON", fg_color=C_SUCCESS, hover_color=self._lighten(C_SUCCESS))
            self._cam_badge.set_state("ON", C_SUCCESS, pulse=True)
            self._detect_label.configure(text="Camera active" if ok else "Camera open failed")
            self._status("Camera stream started" if ok else (self._camera_error or "Camera failed to open"))
            resp_code = 0x00
        else:
            with self.lock:
                self.frame = None
                cap = self.cap
                self.cap = None
            if cap is not None:
                try:
                    cap.release()
                except (AttributeError, OSError):
                    pass
            self.cam_toggle_btn.configure(text="CAM  OFF", fg_color=C_DANGER, hover_color=self._lighten(C_DANGER))
            self._cam_badge.set_state("OFF", C_DANGER, pulse=False)
            self._detect_label.configure(text="Camera offline")
            self._status("Camera stream stopped")
            resp_code = 0x01
        frame = self._build_frame(cam_code=resp_code)
        self._emit(frame, "Camera Toggle", {"note": f"Camera {'enabled' if self.cam_on else 'disabled'} at {datetime.datetime.now():%H:%M:%S}"})

    def _place_bottle(self):
        self.bottle_present = True
        self.weight = float(DEFAULT_PLACE_WEIGHT_G)
        self.pressured_weight = self.weight
        self._weight_current_label.configure(text=f"{self.weight:.0f} g", text_color=C_TEXT)
        self.place_btn.configure(state="disabled")
        self.remove_btn.configure(state="normal")
        self._status(f"Bottle placed  |  {self.weight:.0f} g")
        self._esp32_servo_send("1")
        frame = self._build_frame(demand_code=0x00)
        self._emit(frame, "Place Bottle", {"note": f"weight={self.weight:.0f} g"})

    def _remove_bottle(self):
        self.bottle_present = False
        prev_weight = self.weight
        self.weight = 0.0
        self.pressured_weight = 0.0
        self._weight_current_label.configure(text="0 g", text_color=C_SUBTEXT)
        self.place_btn.configure(state="normal")
        self.remove_btn.configure(state="disabled")
        self._status(f"Bottle removed  |  was {prev_weight:.0f} g")
        self._esp32_servo_send("0")
        frame = self._build_frame(demand_code=0x01)
        self._emit(frame, "Remove Bottle", {"note": f"prev weight={prev_weight:.0f} g"})

    def _update_temperature(self):
        now = time.time()
        has_telemetry = self._esp32_telemetry_time > 0.0
        if has_telemetry:
            age_s = now - self._esp32_telemetry_time
            stale = age_s > ESP32_TELEM_STALE_AFTER_S
            if stale:
                self.big_temp_label.configure(text="--.-°C", text_color=C_SUBTEXT)
                self._temp_source_label.configure(text="Sensor offline", text_color=C_DANGER)
            else:
                colour = C_DANGER if self.temperature >= 8.0 else C_ACCENT1
                self.big_temp_label.configure(text=f"{self.temperature:.1f}°C", text_color=colour)
                self._temp_source_label.configure(text="DHT11 on ESP32 (real sensor over USB telemetry)", text_color=C_SUCCESS)
        else:
            self.big_temp_label.configure(text="--.-°C", text_color=C_SUBTEXT)
            self._temp_source_label.configure(text="Sensor offline", text_color=C_SUBTEXT)
        self.after(2000, self._update_temperature)

    def _update_uptime(self):
        now = datetime.datetime.now()
        self._clock_label.configure(text=now.strftime("%H:%M:%S"))
        elapsed = int(time.time() - self._start_time)
        h, r = divmod(elapsed, 3600)
        m, s = divmod(r, 60)
        self._uptime_label.configure(text=f"Uptime  {h:02d}:{m:02d}:{s:02d}")
        self.after(1000, self._update_uptime)

    def _on_quit(self):
        if self._quitting:
            return
        self._quitting = True
        self.running = False
        self._stop_mic_capture()

        cap = self.cap
        self.cap = None
        with self.lock:
            self.frame = None
        if cap is not None:
            try:
                if cap.isOpened():
                    cap.release()
            except (OSError, AttributeError, Exception):
                pass

        with self._esp32_serial_lock:
            ser = self._esp32_ser
            self._esp32_ser = None
            self._esp32_port_name = None
        if ser is not None:
            try:
                if ser.is_open:
                    ser.close()
            except (OSError, AttributeError, Exception):
                pass

        cam_thread = getattr(self, "_camera_thread", None)
        if cam_thread is not None and cam_thread.is_alive():
            cam_thread.join(timeout=1.0)

        esp_thread = self._esp32_reader_thread
        if esp_thread is not None and esp_thread.is_alive():
            esp_thread.join(timeout=0.5)

        try:
            self.destroy()
        except Exception:
            pass
