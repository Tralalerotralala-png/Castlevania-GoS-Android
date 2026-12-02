"""Entry point for the portable Windows GUI (or a local source checkout)."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="GoSRecomp Android Setup")
    parser.add_argument("image", nargs="?", type=Path, help="Original game IPA; it is never executed")
    parser.add_argument("--self-test", action="store_true", help="Check the desktop runtime without game data")
    parser.add_argument("--self-test-report", type=Path, help="Write a sanitized runtime check result")
    args = parser.parse_args()
    from gos_setup.pixel_art import enable_windows_dpi_awareness
    enable_windows_dpi_awareness()
    from gos_setup.gui import create_window, self_test
    if args.self_test:
        return self_test(args.self_test_report)
    if args.self_test_report:
        parser.error("--self-test-report requires --self-test")
    window = create_window()
    if args.image:
        window.set_image(args.image)
    window.root.mainloop()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        # Windowed builds have no terminal. Avoid showing a raw stack trace with
        # private paths; details are available from the maintainer's source run.
        if not getattr(sys, "frozen", False):
            raise
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "Setup could not start. Extract the entire portable ZIP and try again.\n\nError type: " + type(exc).__name__, "GoSRecomp Setup", 0x10)
        raise SystemExit(1)
