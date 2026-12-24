"""PyInstaller console entry point for the ``jms`` CLI executable."""

from __future__ import annotations

import multiprocessing
import sys


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if stream is None or not hasattr(stream, 'reconfigure'):
            continue
        try:
            if stream.isatty():
                stream.reconfigure(errors='replace')
            else:
                stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


def main() -> None:
    multiprocessing.freeze_support()
    from jm_view_server import runtime

    if runtime.dispatch_internal(sys.argv[1:]):
        return

    _configure_stdio()

    from jm_view_server.cli import main as cli_main

    cli_main()


if __name__ == '__main__':
    main()
