"""Dev server entry: python -m backend [--host H] [--port N] [--db-path P]"""

from __future__ import annotations

import argparse
import multiprocessing

import uvicorn

from backend.app import create_app


def main() -> None:
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(prog="beastmatch-server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db-path", default=None, help="SQLite path (default: platformdirs user data dir)")
    args = parser.parse_args()
    uvicorn.run(create_app(args.db_path), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
