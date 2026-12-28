#!/usr/bin/env python3
"""MULTIBOOTER — Pure Desktop GUI Launcher."""

from __future__ import annotations

import ctypes
import platform
import sys

from usb_studio.gui.app import launch_gui


def _enable_windows_dpi_awareness() -> None:
    if platform.system() != "Windows":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def main() -> int:
    _enable_windows_dpi_awareness()
    return launch_gui(demo=("--demo" in sys.argv[1:]))


if __name__ == "__main__":
    raise SystemExit(main())
