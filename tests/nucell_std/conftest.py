"""A system for the tests of ``nucell_std``, as the core has it."""

from __future__ import annotations

from contextlib import contextmanager

import pytest
from cell_model import open_cells
from run_model import Runs as Running
from virtuals import Navigator
from virtuals.codecs import BinaryCodec, NoOpCodec
from virtuals.observers.mem import InMemoryObserver
from virtuals.publishers.mem import InMemoryPublisher
from virtuals.storages.mem import InMemoryStorage
from virtuals.storages.sqlite import SQLiteStorage
from virtuals.tkv.transport import InMemoryTransport

from nu.core.reactive import ObserverProtocol
from nucell.cell import Cell
from nucell.run import Run, Runs
from nucell.store import ROOT
from nucell_std.state import State


@pytest.fixture
def cells(tmp_path):
    """An empty system, in memory."""
    with open_cells("memory", tmp_path) as cells:
        yield cells


@pytest.fixture
def runs(cells):
    """``cells``, to run some of them."""
    cells.held["log"] = []
    return Running(cells)


class Parents(Running):
    """``Runs`` with a ``State`` store, that also tells how the runs of a cell went."""

    def does(self, name, term, parent=ROOT, cls=()):
        cell = super().does(name, term, parent)
        self.cells.run_sync(Cell.from_id(cell).set_class(list(cls)))
        return cell

    def ids(self, cell):
        """The ids of the runs of ``cell``, in order."""
        return self.cells.run_sync(Runs.by_cell(cell).to_list())

    def exits(self, cell):
        """How each run of ``cell`` ended, ``None`` for one that is going."""
        return [self.cells.run_sync(Run.from_id(id).exit.fallback(None)) for id in self.ids(cell)]

    async def went(self, cell, *exits):
        """Wait until the runs of ``cell`` ended like this."""
        await self.until(lambda: self.exits(cell) == list(exits))


@contextmanager
def open_parents(kind, tmp_path):
    """A system with a ``State``, in memory, or in the files ``store.db`` and ``state.db``."""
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
        parents = Parents(cells)
        #: Of the ``State`` store.
        parents.codec = storage.codec
        yield parents


@pytest.fixture
def parents(request, tmp_path):
    """``runs`` for cells that run others. On memory, or on what the test asks for."""
    with open_parents(getattr(request, "param", "memory"), tmp_path) as parents:
        yield parents


@pytest.fixture
def opened(tmp_path):
    """Opens the system that is in files, as often as a test wants."""
    return lambda: open_parents("sqlite", tmp_path)
