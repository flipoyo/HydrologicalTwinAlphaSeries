"""``python -m HydrologicalTwinAlphaSeries.remote --config htas-server.toml``.

Ring: L0. Reads the server config, builds and loads the one client **before**
opening the socket, then serves with uvicorn (one worker). A failed build logs
the error and exits with status 1: there is never a half-ready server.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence

from .. import __version__
from .config import DEFAULT_CONFIG_FILE, build_client, load_server_config

logger = logging.getLogger("HydrologicalTwinAlphaSeries.remote")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m HydrologicalTwinAlphaSeries.remote",
        description="Serve one preloaded HydrologicalTwinClient over HTTP.",
    )
    parser.add_argument(
        "--config", default=DEFAULT_CONFIG_FILE, metavar="FILE",
        help=f"server config (default ./{DEFAULT_CONFIG_FILE})",
    )
    parser.add_argument("--host", help="override [server] host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, help="override [server] port (default 8000)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    try:
        cfg = load_server_config(args.config)
        logger.info("loading project %s from %s ...", cfg.project_name, cfg.out_caw)
        client = build_client(cfg)
    except Exception:
        logger.exception("could not build the twin from %s; not serving", args.config)
        return 1
    logger.info("twin loaded (HTAS %s); work root %s", __version__, cfg.work_root)

    # Server libraries are imported only once the twin is ready.
    import uvicorn  # noqa: PLC0415

    from .app import create_app  # noqa: PLC0415

    app = create_app(client, cfg.work_root, cfg.project_name)
    uvicorn.run(app, host=args.host or cfg.host, port=args.port or cfg.port, workers=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
