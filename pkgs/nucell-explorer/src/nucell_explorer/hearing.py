"""What the explorer can hear of the store it is on, and how often it looks by itself."""

from __future__ import annotations

from typing import TYPE_CHECKING

from virtuals import Navigator

import nu
from nu.core.reactive import ObserverProtocol
from nu.lang import ScalarQuery
from nucell.store import Store


if TYPE_CHECKING:
    from collections.abc import Callable

    from nu.lang.runtime import Runtime


__all__ = ["OFTEN", "RARELY", "Hearing", "Hears"]


#: Seconds between two looks where changes of others are not heard.
OFTEN = 5.0

#: Where all is heard. Only for a notice that got lost.
RARELY = 60.0


class Hearing(nu.Shape):
    """What was found out, for all views of a tab."""

    #: ``all``, ``process`` or ``nothing``, see :class:`Hears`.
    what = nu.StrRef.slot()
    #: Seconds between two looks at what is shown.
    every = nu.FloatRef.slot()


class Hears(ScalarQuery):
    """Whose changes of the store are heard here.

    Yields:
        ``nothing``: the store is open to read only, and tells nobody else. ``process``: what
        this process changes. ``all``: what any process does.
    """

    def _compile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        return lambda rt: self._read(rt)

    def _acompile(self, nid: int, children: tuple[Callable, ...]) -> Callable:
        async def athunk(rt: Runtime) -> str:
            return self._read(rt)

        return athunk

    @staticmethod
    def _read(rt: Runtime) -> str:
        if "InMemory" not in type(rt.ctx.get(ObserverProtocol, Store)).__name__:
            return "all"
        return "nothing" if rt.ctx.get(Navigator, Store).storage.read_only else "process"
