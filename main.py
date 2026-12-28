#!/usr/bin/env python3
"""USB MultiBoot Studio — Pure Desktop GUI Launcher."""

from __future__ import annotations

import sys

from usb_studio.gui.app import launch_gui


def main() -> int:
    return launch_gui(demo=("--demo" in sys.argv[1:]))


if __name__ == "__main__":
    raise SystemExit(main())
