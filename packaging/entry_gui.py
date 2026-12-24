"""PyInstaller windowed entry point for the ``jm-view-server`` desktop executable."""

from __future__ import annotations

import multiprocessing
import sys


def main() -> None:
    multiprocessing.freeze_support()
    from jm_view_server import runtime

    if runtime.dispatch_internal(sys.argv[1:]):
        return

    from jm_view_server.desktop.logs import setup_logging

    setup_logging(console=False)

    from jm_view_server.desktop.launcher import run_gui

    raise SystemExit(run_gui(sys.argv[1:]))


if __name__ == '__main__':
    main()
