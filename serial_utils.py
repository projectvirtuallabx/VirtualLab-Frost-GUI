"""USB serial port discovery for ESP32-class devices."""

from __future__ import annotations

from serial.tools import list_ports

# Common USB-UART bridges used by ESP32 dev boards
ESP32_VID_PIDS: set[tuple[int, int | None]] = {
    (0x10C4, 0xEA60),  # Silicon Labs CP210x
    (0x10C4, None),
    (0x1A86, 0x7523),  # WCH CH340
    (0x1A86, 0x55D4),
    (0x1A86, None),
    (0x0403, 0x6001),  # FTDI
    (0x0403, None),
    (0x303A, None),     # Espressif native USB
}

_IGNORE_DEVICE_SUBSTRINGS = (
    "bluetooth",
    "debug-console",
    "modem",
    "iphone",
    "android",
)


def _is_ignored_port(port) -> bool:
    dev = (port.device or "").lower()
    desc = (port.description or "").lower()
    combined = f"{dev} {desc}"
    return any(s in combined for s in _IGNORE_DEVICE_SUBSTRINGS)


def _matches_esp32_vid_pid(port) -> bool:
    vid, pid = port.vid, port.pid
    if vid is None:
        return False
    for ev, ep in ESP32_VID_PIDS:
        if vid == ev and (ep is None or ep == pid):
            return True
    return False


def esp32_serial_candidates() -> list[str]:
    """Return serial paths likely to be an ESP32, best match first. Never guesses blindly."""
    ports = [p for p in list_ports.comports() if not _is_ignored_port(p)]
    if not ports:
        return []

    def score(p) -> int:
        if _matches_esp32_vid_pid(p):
            s = 120
        else:
            s = 0
        blob = f"{p.description or ''} {p.hwid or ''}".upper()
        for kw, val in (
            ("ESPRESSIF", 130),
            ("ESP32", 130),
            ("CP210", 100),
            ("SILICON", 95),
            ("CH340", 100),
            ("CH341", 100),
            ("CH343", 100),
            ("CH910", 90),
            ("WCH", 85),
            ("FTDI", 80),
            ("UART BRIDGE", 75),
            ("USB SERIAL", 40),
        ):
            if kw in blob:
                s = max(s, val)
        dev = p.device or ""
        if dev.startswith("/dev/cu.") or dev.startswith("/dev/ttyACM"):
            s += 8
        if dev.startswith("/dev/tty.") and not dev.startswith("/dev/cu."):
            s -= 4
        return s

    ranked = sorted(ports, key=lambda p: (-score(p), p.device))
    # Require a confident match — do not treat random USB/Bluetooth ports as ESP32
    return [p.device for p in ranked if score(p) >= 70]
