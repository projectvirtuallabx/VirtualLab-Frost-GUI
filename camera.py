"""OpenCV camera capture and 16:9 canvas rendering for Frost Aura."""

from __future__ import annotations

import threading
import time

from PIL import Image, ImageTk

from config import CAMERA_FPS_TARGET, CAMERA_INDEX, C_SUBTEXT

try:
    import cv2

    OPENCV_AVAILABLE = True
except ImportError:
    OPENCV_AVAILABLE = False


class CameraMixin:
    _camera_thread: threading.Thread | None = None

    def _open_camera_device(self) -> bool:
        """Open capture device (safe to call off the UI thread)."""
        if not OPENCV_AVAILABLE:
            self._camera_error = "opencv-python not installed"
            return False

        if self.cap is not None:
            try:
                self.cap.release()
            except (AttributeError, OSError, cv2.error):
                pass
            self.cap = None

        try:
            cap = cv2.VideoCapture(CAMERA_INDEX)
            if not cap.isOpened():
                self._camera_error = "No camera found (index 0)"
                return False
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            cap.set(cv2.CAP_PROP_FPS, 30)
            self.cap = cap
            self._camera_error = ""
            return True
        except (cv2.error, OSError) as ex:
            self._camera_error = str(ex)
            return False

    def _open_camera(self) -> bool:
        ok = self._open_camera_device()
        if ok and hasattr(self, "_detect_label"):
            self._detect_label.configure(text="Camera active")
        return ok

    def _deferred_start_camera(self):
        """Background camera open so the window appears immediately."""

        def worker():
            ok = self._open_camera_device()
            if self.running:
                self.after(0, lambda o=ok: self._on_camera_device_ready(o))

        threading.Thread(target=worker, daemon=True, name="CameraOpen").start()

    def _on_camera_device_ready(self, ok: bool):
        if not self.running:
            return
        if ok:
            self._detect_label.configure(text="Camera active")
            self._status("Camera ready")
        else:
            self._cam_canvas_message(
                f"⏳  {self._camera_error or 'Camera unavailable'}",
                C_SUBTEXT,
                16,
            )
        self._start_camera_thread()

    def _start_camera_thread(self):
        if self._camera_thread is not None and self._camera_thread.is_alive():
            return
        self._camera_thread = threading.Thread(target=self._camera_loop, daemon=True, name="CameraThread")
        self._camera_thread.start()

    def _camera_loop(self):
        interval = 1.0 / max(1, CAMERA_FPS_TARGET)
        while self.running:
            if not self.cam_on:
                time.sleep(0.05)
                continue
            cap = self.cap
            if cap is None or not cap.isOpened():
                time.sleep(0.1)
                continue
            try:
                ret, frame = cap.read()
            except (cv2.error, OSError):
                ret = False
            if ret:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                with self.lock:
                    self.frame = rgb
            else:
                with self.lock:
                    self.frame = None
            time.sleep(interval)

    def _scale_cover(self, frame_rgb, tw: int, th: int):
        """object-fit: cover — fill tw×th, crop overflow, no letterboxing."""
        fh, fw = frame_rgb.shape[:2]
        if fw < 1 or fh < 1 or tw < 1 or th < 1:
            return frame_rgb
        scale = max(tw / fw, th / fh)
        nw = max(1, int(round(fw * scale)))
        nh = max(1, int(round(fh * scale)))
        interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
        resized = cv2.resize(frame_rgb, (nw, nh), interpolation=interp)
        x0 = max(0, (nw - tw) // 2)
        y0 = max(0, (nh - th) // 2)
        cropped = resized[y0 : y0 + th, x0 : x0 + tw]
        if cropped.shape[0] != th or cropped.shape[1] != tw:
            cropped = cv2.resize(cropped, (tw, th), interpolation=cv2.INTER_AREA)
        return cropped

    def _sync_cam_canvas_geometry(self):
        """Size and center the canvas to the fixed 16:9 viewport (no grey bars)."""
        tw = max(64, int(self._cam_disp_w or 640))
        th = max(36, int(self._cam_disp_h or 360))
        holder = self._cam_holder
        holder.update_idletasks()
        hw = max(tw, holder.winfo_width())
        hh = max(th, holder.winfo_height())
        x = max(0, (hw - tw) // 2)
        y = max(0, (hh - th) // 2)
        self._cam_canvas.place(x=x, y=y, width=tw, height=th)
        self._cam_canvas.configure(width=tw, height=th)
        return tw, th

    def _cam_canvas_message(self, text: str, color: str, font_size: int = 16):
        tw, th = self._sync_cam_canvas_geometry()
        c = self._cam_canvas
        c.delete("all")
        c.create_rectangle(0, 0, tw, th, fill="#d4d7df", outline="")
        c.create_text(tw // 2, th // 2, text=text, fill=color, font=("Segoe UI", font_size))
        self._cam_canvas_photo = None

    def _update_camera(self):
        if not self.running:
            return

        if not self.cam_on:
            self._cam_canvas_message("◼  Camera OFF", C_SUBTEXT, 20)
            self.after(200, self._update_camera)
            return

        with self.lock:
            frame = None if self.frame is None else self.frame.copy()

        tw, th = self._sync_cam_canvas_geometry()

        if frame is None or not OPENCV_AVAILABLE:
            msg = self._camera_error or "Waiting for camera…"
            self._cam_canvas_message(f"⏳  {msg}", C_SUBTEXT, 16)
            self.after(200, self._update_camera)
            return

        cropped = self._scale_cover(frame, tw, th)
        img = Image.fromarray(cropped)
        photo = ImageTk.PhotoImage(image=img)
        c = self._cam_canvas
        c.delete("all")
        c.create_image(0, 0, anchor="nw", image=photo)
        self._cam_canvas_photo = photo

        now = time.time()
        self._fps_counter += 1
        elapsed = now - self._fps_last_ts
        if elapsed >= 1.0:
            fps = self._fps_counter / elapsed
            self._fps_label.configure(text=f"FPS: {fps:.1f}")
            self._fps_counter = 0
            self._fps_last_ts = now

        self.after(33, self._update_camera)
