import time
import struct
import threading
from typing import Optional
from pathlib import Path

import serial

from config import (
    ESP32_SERIAL_BAUD,
    ESP32_SERIAL_PORT,
    ESP32_TELEM_SYNC,
    ESP32_TELEM_LOG_MIN_INTERVAL_S,
    ESP32_TELEM_STALE_AFTER_S,
    C_SUCCESS,
    C_DANGER,
    C_ACCENT1,
)
from serial_utils import esp32_serial_candidates
from esp32_flasher import resolve_firmware_bundle, flash_esp32


class TelemetryMixin:
    def _ensure_esp32_ready_async(self):
        if getattr(self, "_esp32_connect_in_progress", False):
            return
        self._esp32_connect_in_progress = True
        t = threading.Thread(target=self._esp32_connect_worker, daemon=True)
        t.start()

    def _esp32_connect_worker(self):
        try:
            forced_port = ESP32_SERIAL_PORT.strip() if ESP32_SERIAL_PORT else ""
            ports = [forced_port] if forced_port else esp32_serial_candidates()
            if not ports:
                self.after(0, lambda: self._status("ESP32 not detected. Check USB cable and drivers."))
                self.after(0, lambda: self._update_esp32_ui(False, None))
                return

            # Prefer direct serial connection first (non-destructive, legacy behavior).
            for port in ports:
                if self._open_serial_on_port(port):
                    return

            # Only flash as fallback when ports are detected but serial open failed.
            project_root = Path(__file__).resolve().parent
            bundle, bundle_err = resolve_firmware_bundle(project_root)
            if bundle is None:
                self.after(
                    0,
                    lambda m=bundle_err: self._status(
                        f"Could not open serial; flash skipped ({m})"
                    ),
                )
                self.after(0, lambda: self._update_esp32_ui(False, None))
                return

            self.after(0, lambda: self._status("ESP32 detected but serial open failed. Trying firmware flash..."))
            for port in ports:
                self.after(0, lambda p=port: self._status(f"ESP32 detected on {p}. Flashing firmware..."))
                ok, msg, needs_boot = flash_esp32(port, bundle)
                if not ok:
                    if needs_boot:
                        self.after(0, lambda p=port: self._status(f"Press BOOT on {p} and reconnect."))
                    else:
                        self.after(0, lambda m=msg: self._status(m))
                    continue

                self.after(0, lambda m=msg: self._status(m))
                time.sleep(1.0)
                if self._open_serial_on_port(port):
                    return

            self.after(0, lambda: self._status("ESP32 flash/connect failed. Try BOOT button, then reconnect."))
            self.after(0, lambda: self._update_esp32_ui(False, None))
        finally:
            self._esp32_connect_in_progress = False

    def _open_serial_on_port(self, pdev: str) -> bool:
        if "bluetooth" in pdev.lower():
            return False
        with self._esp32_serial_lock:
            try:
                if self._esp32_ser:
                    self._esp32_ser.close()
            except (serial.SerialException, OSError):
                pass
            self._esp32_ser = None
            self._esp32_port_name = None

            try:
                ser = serial.Serial(pdev, ESP32_SERIAL_BAUD, timeout=0.2)
                ser.reset_input_buffer()
                self._esp32_ser = ser
                self._esp32_port_name = pdev
            except (serial.SerialException, OSError):
                return False

        self.after(0, lambda p=pdev: self._update_esp32_ui(True, p))
        self.after(0, lambda p=pdev: self._status(f"ESP32 connected on {p}."))
        return True

    def _update_esp32_ui(self, connected: bool, port: Optional[str]):
        if not hasattr(self, "_esp32_label"):
            return
        if connected and port:
            self._esp32_label.configure(text=f"ESP32: connected  ({port})", text_color=C_SUCCESS)
        else:
            self._esp32_label.configure(
                text="ESP32: not connected — USB + drivers, or set ESP32_SERIAL_PORT",
                text_color=C_DANGER,
            )

    def _init_esp32_serial(self):
        with self._esp32_serial_lock:
            if self._esp32_ser and self._esp32_ser.is_open:
                return
        self._ensure_esp32_ready_async()

    def _drop_esp32_serial(self):
        with self._esp32_serial_lock:
            ser = self._esp32_ser
            self._esp32_ser = None
            self._esp32_port_name = None
        if ser and ser.is_open:
            try:
                ser.close()
            except (serial.SerialException, OSError):
                pass
        self._update_esp32_ui(False, None)

    def _esp32_serial_reader_loop(self):
        buf = bytearray()
        sync = ESP32_TELEM_SYNC
        while self.running:
            chunk = b""
            with self._esp32_serial_lock:
                ser = self._esp32_ser
                if ser is not None and ser.is_open:
                    try:
                        chunk = ser.read(512)
                    except (serial.SerialException, OSError):
                        try:
                            ser.close()
                        except (serial.SerialException, OSError):
                            pass
                        self._esp32_ser = None
                        self.after(0, lambda: self._update_esp32_ui(False, None))
            if not chunk:
                time.sleep(0.05)
                continue
            buf.extend(chunk)
            while True:
                i = buf.find(sync)
                if i < 0:
                    if len(buf) > 4096:
                        del buf[:-200]
                    break
                del buf[:i]
                if len(buf) < 21:
                    break
                if buf[0] != sync[0] or buf[1] != sync[1]:
                    del buf[:1]
                    continue
                frame = bytes(buf[2:21])
                del buf[:21]
                self.after(0, lambda f=frame: self._ingest_esp32_telemetry(f))

    def _ingest_esp32_telemetry(self, frame: bytes):
        if len(frame) != 19:
            return
        raw = struct.unpack(">H", frame[3:5])[0]
        t_c = raw / 10.0
        if t_c < -10.0 or t_c > 60.0:
            return
        self._esp32_telemetry_time = time.time()
        self.temperature = max(-5.0, min(50.0, t_c))
        h = frame[9]
        self._esp32_humidity_pct = int(h) if 0 <= h <= 100 else None

        self._temp_history.append(self.temperature)
        self._sparkline.push(self.temperature)
        colour = C_DANGER if self.temperature >= 8.0 else C_ACCENT1
        self.big_temp_label.configure(text=f"{self.temperature:.1f}°C", text_color=colour)

        now = time.time()
        if now - self._esp32_last_emit_time >= ESP32_TELEM_LOG_MIN_INTERVAL_S:
            self._esp32_last_emit_time = now
            note = f"DHT11 @ ESP32 GPIO4  |  {self.temperature:.1f}°C"
            if self._esp32_humidity_pct is not None:
                note += f"  RH {self._esp32_humidity_pct}%"
            self._emit(frame, "ESP32 telemetry", {"note": note})

    def _esp32_reconnect_tick(self):
        if not self.running:
            return
        now = time.time()
        stale_for = now - self._esp32_telemetry_time if self._esp32_telemetry_time else 0.0
        if self._esp32_ser and self._esp32_ser.is_open and stale_for > (ESP32_TELEM_STALE_AFTER_S + 5.0):
            self._status("ESP32 telemetry stale — reconnecting serial…")
            self._drop_esp32_serial()
        if not self._esp32_ser or not self._esp32_ser.is_open:
            self._init_esp32_serial()
        self.after(3000, self._esp32_reconnect_tick)

    def _esp32_servo_send(self, ch: str):
        with self._esp32_serial_lock:
            ser = self._esp32_ser
            if not ser or not ser.is_open:
                self._status("⚠  ESP32 not connected — servo command skipped")
                return
            try:
                ser.write(ch.encode("ascii"))
            except (serial.SerialException, OSError):
                try:
                    ser.close()
                except (serial.SerialException, OSError):
                    pass
                self._esp32_ser = None
                self._update_esp32_ui(False, None)
                self._status("⚠  ESP32 serial error — will retry USB")
