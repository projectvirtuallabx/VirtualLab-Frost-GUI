"""Frost Aura v2.0 — shared configuration and theme constants."""

# UI palette (light dashboard)
C_BG = "#f4f5f7"
C_TEXT = "#4f4f5b"
C_SUBTEXT = "#8f8f9b"
C_DANGER = "#e05a6d"
C_SUCCESS = "#48b38c"
C_ACCENT1 = "#de8b65"

# Bottle / sensors
DEFAULT_PLACE_WEIGHT_G = 500
SPARKLINE_MAX = 60
LOG_MAX_LINES = 200

# Camera
CAMERA_INDEX = 0
CAMERA_FPS_TARGET = 30

# ESP32 serial
ESP32_SERIAL_BAUD = 115200
ESP32_SERIAL_PORT = ""  # e.g. "/dev/cu.usbserial-1101" or "COM3" to force a port

# ESP32 → PC: sync bytes then 19-byte payload (matches _build_frame layout)
ESP32_TELEM_SYNC = bytes((0xFC, 0xFE))
ESP32_TELEM_LOG_MIN_INTERVAL_S = 5.0
ESP32_TELEM_STALE_AFTER_S = 20.0
