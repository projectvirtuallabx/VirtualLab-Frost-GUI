"""Optional ESP32 firmware flash fallback when serial open fails."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Optional, Tuple


def resolve_firmware_bundle(project_root: Path) -> Tuple[Optional[Path], str]:
    """
    Locate a firmware bundle under project_root/firmware/.
    Expected: firmware.bin or a merged factory image.
    """
    fw_dir = project_root / "firmware"
    if not fw_dir.is_dir():
        return None, "no firmware/ directory"

    for name in ("firmware.bin", "frost_aura.bin", "factory.bin"):
        candidate = fw_dir / name
        if candidate.is_file():
            return candidate, ""

    bins = sorted(fw_dir.glob("*.bin"))
    if bins:
        return bins[0], ""

    return None, "no .bin file in firmware/"


def flash_esp32(port: str, firmware_path: Path) -> Tuple[bool, str, bool]:
    """
    Flash firmware with esptool if available.
    Returns (ok, message, needs_boot).
    """
    esptool = shutil.which("esptool") or shutil.which("esptool.py")
    if not esptool:
        return False, "esptool not installed (pip install esptool)", False

    cmd = [
        esptool,
        "--chip",
        "esp32",
        "--port",
        port,
        "--baud",
        "460800",
        "write_flash",
        "0x10000",
        str(firmware_path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return False, "esptool timed out", False
    except OSError as ex:
        return False, str(ex), False

    out = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode != 0:
        needs_boot = "boot" in out.lower() or "timed out" in out.lower()
        return False, out.strip() or f"esptool exit {proc.returncode}", needs_boot
    return True, "Firmware flashed successfully", False
