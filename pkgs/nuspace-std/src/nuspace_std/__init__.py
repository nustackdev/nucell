"""Batteries for nuspace: what a cell can have beside its program.

One import, then dot-access::

    import nuspace_std

    nuspace_std.state.state(Counter)      nuspace_std.pool.pool(stores)

- ``state``: what a cell keeps between its runs.
- ``entity``: collections of typed items that cells keep, and a search over them.
- ``blob``: bytes too big for a kv store.
- ``pool``: worker processes that a program sends work to.
- ``capture``: what a program printed, kept by run.
- ``presets``: rules for the everyday cases, by class.
- ``orchestration``: terms for a cell that runs other cells.
- ``sys``: the cells that keep a space going.

Each fabric is complete by itself: what you bind, and the terms that use it. Nothing is
bound for you, so a space has the ones you put around it and no others. They
load on first use. The core, ``nuspace``, knows none of them.
"""

from __future__ import annotations

from importlib import import_module
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _version
from typing import TYPE_CHECKING


try:
    __version__ = _version("nuspace-std")
except PackageNotFoundError:
    __version__ = "0.0.0+dev"
del _version, PackageNotFoundError

if TYPE_CHECKING:
    from types import ModuleType

    from . import blob, capture, entity, orchestration, pool, presets, state, sys


__all__ = ["blob", "capture", "entity", "orchestration", "pool", "presets", "state", "sys"]


def __getattr__(name: str) -> ModuleType:
    if name not in __all__:
        msg = f"module {__name__!r} has no attribute {name!r}"
        raise AttributeError(msg)
    # Kept by the import system as an attribute here, so this runs once for each.
    return import_module(f".{name}", __name__)


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
