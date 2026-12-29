"""Opening a store from outside, and serving the explorer on it."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING

from virtuals.tkv.storage import StorageError

import nu
import nustd.kv as kv
from nucell.store import FORMAT, Store
from nustd import ui

from .app import explorer
from .pages import format_of


if TYPE_CHECKING:
    from pathlib import Path


__all__ = ["open_store", "run", "serve", "trouble"]


def open_store(path: Path, redis: str | None = None, channel: str = "nu") -> nu.Nu:
    """What binds the sqlite store at ``path``, to read only.

    Args:
        path: The file. It has to be there.
        redis: The address of the Redis that hears what changes in it. ``None`` for none.
        channel: The ``channel_prefix`` that who writes to the store has.
    """
    given = {"read_only": True, "tags": (Store,)}
    if redis is None:
        return kv.sqlite_navigator(str(path), **given)
    return kv.sqlite_navigator_redis(str(path), redis_url=redis, channel_prefix=channel, **given)


def trouble(path: Path) -> str | None:
    """Why the explorer can't show what is at ``path``. ``None`` when it can."""
    if path.is_dir():
        return f"{path} is a folder. The explorer opens a sqlite store, which is a file."
    if not path.exists():
        return f"There is nothing at {path}."
    try:
        found, _ = nu.run(nu.With(open_store(path), body=format_of()))
    except StorageError:
        return f"{path} is no store: it is no sqlite file, or has other tables."
    if found == 0:
        return f"{path} is a store, but not of nucell."
    if found != FORMAT:
        return f"{path} has format {found}, and this explorer reads format {FORMAT}."
    return None


def serve(*, host: str = "127.0.0.1", port: int | None = None, open_browser: bool = True) -> nu.Nu:
    """The explorer on a server of its own. Goes in what binds the store. Never ends."""
    at = {} if port is None else {"port": port}
    return ui.serve(explorer(), host=host, open_browser=open_browser, uploads=False, **at)


def run(program: nu.Nu) -> None:
    """Run a program that never ends, until it is interrupted."""
    with suppress(KeyboardInterrupt):
        asyncio.run(nu.arun(program))
