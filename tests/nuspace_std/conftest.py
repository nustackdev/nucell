"""A space for the tests of ``nuspace_std``, as the core has it."""

from __future__ import annotations

import pytest
from cell_model import open_cells
from run_model import Runs
from virtuals import Navigator
from virtuals.codecs import BinaryCodec, NoOpCodec
from virtuals.observers.mem import InMemoryObserver
from virtuals.publishers.mem import InMemoryPublisher
from virtuals.storages.mem import InMemoryStorage
from virtuals.storages.sqlite import SQLiteStorage
from virtuals.tkv.transport import InMemoryTransport

from nu.core.reactive import ObserverProtocol
from nuspace.cell import edit
from nuspace.run import Run, runs_of
from nuspace.store import ROOT
from nuspace_std.state import State


@pytest.fixture
def cells(tmp_path):
    """An empty space, in memory."""
    with open_cells("memory", tmp_path) as cells:
        yield cells


@pytest.fixture
def runs(cells):
    """``cells``, to run some of them."""
    cells.held["log"] = []
    return Runs(cells)


class Planes(Runs):
    """``Runs`` with a ``State`` store, that also tells how the runs of a cell went."""

    def does(self, name, term, parent=ROOT, cls=()):
        cell = super().does(name, term, parent)
        self.cells.run_sync(edit(cell, cls=list(cls)))
        return cell

    def ids(self, cell):
        """The ids of the runs of ``cell``, in order."""
        return self.cells.run_sync(runs_of(cell).to_list())

    def exits(self, cell):
        """How each run of ``cell`` ended, ``None`` for one that is going."""
        return [self.cells.run_sync(Run(id).exit.fallback(None)) for id in self.ids(cell)]

    async def went(self, cell, *exits):
        """Wait until the runs of ``cell`` ended like this."""
        await self.until(lambda: self.exits(cell) == list(exits))


@pytest.fixture
def planes(request, tmp_path):
    """``runs`` for cells that run others. In memory, or in the files ``space.db`` and ``state.db``."""
    kind = getattr(request, "param", "memory")
    transport = InMemoryTransport()
    with (
        open_cells(kind, tmp_path) as cells,
        InMemoryPublisher(transport=transport) as publisher,
        InMemoryObserver(transport) as observer,
        InMemoryStorage(codec=NoOpCodec(), publisher=publisher)
        if kind == "memory"
        else SQLiteStorage(str(tmp_path / "state.db"), BinaryCodec(), publisher) as storage,
    ):
        cells.held["log"] = []
        ctx = cells.ctx.bind(Navigator, Navigator(storage), State)
        cells.ctx = ctx.bind(ObserverProtocol, observer, State)
        yield Planes(cells)
