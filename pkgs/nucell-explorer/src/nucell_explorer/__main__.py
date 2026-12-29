"""``python -m nucell_explorer <path of a sqlite store>``: look into it in the browser."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import nu

from .serving import open_store, run, serve, trouble


def main() -> None:
    """Open the store that is named, or say why not."""
    parser = argparse.ArgumentParser(
        prog="python -m nucell_explorer",
        description="Look into a nucell store in the browser. Nothing is ever written to it.",
        epilog="To try it on a store full of cells and runs: python -m nucell_explorer.demo",
    )
    parser.add_argument("path", type=Path, help="a sqlite store of nucell")
    parser.add_argument("--redis", help="hear changes over this one, as redis://localhost:6379")
    parser.add_argument("--channel", default="nu", help="the channel_prefix of who writes to it")
    parser.add_argument(
        "--host", default="127.0.0.1", help="there is no login, so mind who can reach it"
    )
    parser.add_argument("--port", type=int, help="else the first free one from 8080")
    parser.add_argument("--no-browser", action="store_true", help="open no tab")
    given = parser.parse_args()
    if (why := trouble(given.path)) is not None:
        sys.exit(why)
    explorer = serve(host=given.host, port=given.port, open_browser=not given.no_browser)
    run(nu.With(open_store(given.path, given.redis, given.channel), body=explorer))


if __name__ == "__main__":
    main()
