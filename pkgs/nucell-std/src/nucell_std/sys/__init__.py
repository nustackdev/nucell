"""The cells that keep a system going, under ``/sys``. Ordinary cells, made of ``orchestration``.

- ``ctl``: what should run, and does it?
- ``cron``: is it time?
- ``reactions``: did something change?

One module per cell, loaded on first use. Only ``ctl`` runs cells, the other two
ask it to. ``init_sys`` adds all three.
"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    from collections.abc import Callable
    from types import ModuleType

    import nu

    from . import cron, ctl, reactions
    from .init import init_sys


__all__ = ["cron", "ctl", "init_sys", "reactions"]


def __getattr__(name: str) -> ModuleType | Callable[[], nu.Nu]:
    if name not in __all__:
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)
    if name == "init_sys":
        return import_module(".init", __name__).init_sys
    return import_module(f".{name}", __name__)


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
