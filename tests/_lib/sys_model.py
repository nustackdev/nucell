"""A system with the cells of ``/sys``, for the tests of each of them and of all three."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nucell.cell import set_content
from nucell.run import Here, run, runs_of
from nucell_std.state import state
from nucell_std.sys.ctl import CTL, attempts, start, status, ticket
from nucell_std.sys.ctl.shapes import kept


if TYPE_CHECKING:
    from collections.abc import Iterator


__all__ = ["AT_ONCE", "LONG", "Sys", "gated"]


#: Args of ``ctl``: waits that take no time.
AT_ONCE = "args = {'shortest': 0, 'longest': 0}"
#: Waits that nobody sees the end of.
LONG = "args = {'shortest': 60, 'longest': 60}"


class _Gate(nu.Shape):
    """Lets the programs of a cell go on, one for each time it was opened."""

    opened = kv.IntRef.slot()


def gated(then: nu.Nu | None = None) -> nu.Nu:
    """A program that ends once the gate of its cell was opened for this run."""
    opened = state(_Gate).opened
    enough = kv.atomic(opened.fallback(0)) >= runs_of(Here.cell).count()
    waits = nu.WaitUntil(kv.atomic(opened.on_change()), enough)
    return waits if then is None else waits >> then


class Sys:
    """The system, and what the tests ask of it. ``added`` adds the cells of ``/sys``."""

    def __init__(self, parents, added: nu.Nu, waits: str = AT_ONCE) -> None:
        self.parents, self.does, self.went = parents, parents.does, parents.went
        self.until = parents.until
        self.lasts = 0
        self.read(added)
        self.read(set_content(CTL, "nucell_std.sys.ctl", "0.1.0", waits))

    def read(self, term: nu.Nu) -> object:
        return self.parents.cells.run_sync(term)

    async def do(self, term: nu.Nu) -> None:
        await self.parents.cells.run(term)

    # --- open and closed ---

    @contextmanager
    def opens(self) -> Iterator[asyncio.Task]:
        """The system is open: ``ctl`` runs."""
        with self.parents.meanwhile(run(CTL)) as task:
            yield task

    async def closes(self, task: asyncio.Task) -> None:
        """End what ``opens`` began, and wait until it has."""
        task.cancel()
        await asyncio.wait([task])

    # --- tickets ---

    def status(self, cell: str) -> str | None:
        return self.read(status(cell).fallback(None))

    def tried(self, cell: str, *fields: str) -> list:
        """One field of each attempt, or a tuple of several."""
        rows = [[row.get(field) for field in fields] for row in self.read(attempts(cell))]
        return [row[0] if len(row) == 1 else tuple(row) for row in rows]

    def asks(self, cell: str) -> int:
        """How often ``cell`` was asked for."""
        return self.read(kv.atomic(ticket(cell).asked.fallback(0)))

    def wanted(self) -> list[str]:
        wanted = kept().wanted
        return self.read(kv.atomic(nu.If(wanted.exists(), nu.list(wanted.keys()), [])))

    # --- waiting for something ---

    async def is_(self, cell: str, status: str) -> None:
        await self.until(lambda: self.status(cell) == status)

    async def asked(self, cell: str, times: int) -> None:
        await self.until(lambda: self.asks(cell) == times)

    async def open(self, cell: str, times: int = 1) -> None:
        """Let as many runs of a ``gated`` cell end."""
        opened = state(_Gate, cell).opened
        await self.do(kv.atomic(opened.set(opened.fallback(0) + times)))

    async def caught_up(self) -> None:
        """Wait until ``ctl`` has heard all that was asked before this."""
        self.lasts += 1
        last = self.does(f"last{self.lasts}", nu.Noop())
        await self.do(start(last))
        await self.is_(last, "done")
