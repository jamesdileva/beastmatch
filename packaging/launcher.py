"""PyInstaller launcher spike (Sprint 0/1): free port + browser + uvicorn.

Run unfrozen:  python packaging/launcher.py [--no-browser] [--port N]
Frozen:        dist/beastmatch/beastmatch.exe [--no-browser]
DB location:   $BEASTMATCH_DB_PATH or platformdirs user-data dir (not in bundle).
"""

from __future__ import annotations

import argparse
import multiprocessing
import socket
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

if not getattr(sys, "frozen", False):
    # script-dir is sys.path[0] when run by path; repo root holds backend/
    _root = str(Path(__file__).resolve().parent.parent)
    if _root not in sys.path:
        sys.path.insert(0, _root)

from backend.app import create_app


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def main() -> None:
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(prog="beastmatch")
    parser.add_argument("--port", type=int, default=0, help="0 = pick a free port")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--db-path", default=None)
    args = parser.parse_args()

    port = args.port or free_port()
    url = f"http://127.0.0.1:{port}"
    print(f"Beastmatch listening on {url}", flush=True)
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(args.db_path), host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    main()
