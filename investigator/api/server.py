"""Runnable loopback-only uvicorn entry point for the optional web API."""

import argparse
from collections.abc import Sequence

import uvicorn

from investigator.api.app import create_app
from investigator.api.security import validate_bind_host


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="investigator-api")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--db-path", default=None)
    parser.add_argument("--static-dir", default=None)
    parser.add_argument(
        "--enable-http-host-execution",
        action="store_true",
        help="explicitly permit host_opt_in verification execution over HTTP",
    )
    args = parser.parse_args(argv)
    host = validate_bind_host(args.host)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    app = create_app(
        db_path=args.db_path,
        enable_http_host_execution=args.enable_http_host_execution,
        static_dir=args.static_dir,
    )
    uvicorn.run(app, host=host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
