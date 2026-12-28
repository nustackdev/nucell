"""What the tests of runs share.

- :class:`Runs`: a system whose cells are run.
- :class:`Past`: runs as dicts and lists, with their walks by definition, as :class:`~cell_model.Tree`.
- :func:`check_indexes`: whether what is found of runs without a scan is what a scan finds.
- :func:`begin_and_end`: random runs in a system, and their ``Past``.
"""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from cell_model import PATIENCE, Cells, Tree
from run_specs import GIVEN

from nucell.cell import Cell, add
from nucell.run import add as add_run
from nucell.run import end, run
from nucell.store import ROOT


if TYPE_CHECKING:
    import random
    from collections.abc import Callable, Iterator

    import nu


__all__ = ["Past", "Runs", "begin_and_end", "check_indexes", "content"]


def content(spec: str, args: str = "") -> dict[str, str]:
    """A content of the package ``running``, or of another when ``spec`` names it."""
    return {"spec": spec if "." in spec else f"running.{spec}", "version": "0.1.0", "args": args}


@dataclass
class Runs:
    """Makes cells, runs them, and tells what their programs said."""

    cells: Cells
    #: What ``meanwhile`` started last.
    task: asyncio.Task | None = None

    @property
    def said(self) -> list:
        """What was noted in ``Held.log`` so far."""
        return self.cells.held["log"]

    def cell(self, name: str, spec: str, args: str = "", parent: str = ROOT) -> str:
        """A new cell with a Spec of ``running``. Returns its id."""
        return self.cells.made(add, parent, name, **content(spec, args))

    def does(self, name: str, term: nu.Nu, parent: str = ROOT) -> str:
        """A new cell whose program is ``term``. Returns its id."""
        key = f"{len(GIVEN)}"
        GIVEN[key] = term
        return self.cell(name, "given", f"args = {{'key': {key!r}}}", parent)

    async def run(self, cell: str) -> list:
        """Run ``cell`` to its end. Returns what was said meanwhile."""
        before = len(self.said)
        await self.cells.run(run(Cell.from_id(cell)))
        return self.said[before:]

    async def until(self, holds: Callable[[], object]) -> None:
        """Wait until ``holds``. What runs meanwhile raises here when it fails."""

        async def look() -> None:
            while not holds():
                if self.task and self.task.done():
                    self.task.result()
                await asyncio.sleep(0.002)

        await asyncio.wait_for(look(), PATIENCE)

    @contextmanager
    def meanwhile(self, term: nu.Nu) -> Iterator[asyncio.Task]:
        """``term`` as a task, cancelled at the end if it is still going."""
        self.task = task = asyncio.create_task(self.cells.run(term))
        try:
            yield task
        finally:
            self.task = None
            task.cancel()


# --- the spec, by brute force ---


@dataclass
class Past(Tree):
    """Runs as plain data. ``cells`` has the ids of the runs here, in the order they began."""

    #: By run: its cell, its Spec or ``None``, and its state.
    records: dict[str, tuple[str, str | None, str]] = field(default_factory=dict)
    #: The runs that ended, in that order.
    ended: list[str] = field(default_factory=list)

    def tops(self) -> list[str]:
        return [id for id in self.records if self.parent(id) is None]

    def by_cell(self, cell: str) -> list[str]:
        return [id for id, record in self.records.items() if record[0] == cell]

    def by_spec(self, spec: str) -> list[str]:
        return [id for id, record in self.records.items() if record[1] == spec]

    def by_state(self, state: str) -> list[str]:
        order = self.records if state == "going" else self.ended
        return [id for id in order if self.records[id][2] == state]

    def __str__(self) -> str:
        def line(id: str, depth: int) -> list[str]:
            own = f"{'  ' * depth}{id} {self.records[id]}"
            return [own, *(row for kid in self.kids[id] for row in line(kid, depth + 1))]

        return "\n".join(row for top in self.tops() for row in line(top, 0))


def check_indexes(records: dict[str, dict], indexes: dict) -> None:
    """Check each index of runs against all ``records``. ``parent`` counts as right."""

    def rows(key: Callable[[dict], str | None]) -> dict[str, set[str]]:
        found: dict[str, set[str]] = {}
        for id, record in records.items():
            if key(record) is not None:
                found.setdefault(key(record), set()).add(id)
        return found

    for name, key in {
        "by_cell": lambda record: record["cell"],
        "by_spec": lambda record: record.get("spec"),
        "by_state": lambda record: record["exit"] if "ended_at" in record else "going",
    }.items():
        # A row stays when its last run is gone.
        held = {at: set(row["ids"]) for at, row in indexes[name].items() if row["ids"]}
        assert held == rows(key), name
    assert set(indexes["tops"]) == records.keys() - indexes["parent"].keys()


def begin_and_end(cells: Cells, rng: random.Random, size: int) -> Past:
    """Begin ``size`` random runs of a few cells and end most of them, in any order.

    A cell gets other content on the way, or has none. One run may end before the
    ones it started, or start one after its end.
    """
    past = Past({}, {})
    held: dict[str, str | None] = {ROOT: None}
    for name in "abc":
        held[cells.made(add, ROOT, name, **content("say"))] = "running.say"
    while len(past.records) < size:
        roll, going = rng.random(), past.by_state("going")
        cell = rng.choice(list(held))
        if roll < 0.1 and cell != ROOT:
            held[cell] = rng.choice(("running.say", "running.kinds"))
            cells.run_sync(Cell.from_id(cell).set_content(**content(held[cell])))
        elif roll < 0.5 and going:
            id, exit = rng.choice(going), rng.choice(("ok", "failed", "cancelled"))
            cells.run_sync(end(id, exit))
            past.records[id] = (*past.records[id][:2], exit)
            past.ended.append(id)
        else:
            parent = rng.choice(list(past.records)) if past.records and rng.random() < 0.7 else None
            id = cells.made(add_run, cell, parent=parent)
            past.cells[id], past.kids[id] = (None, [], {}), []
            past.records[id] = (cell, held[cell], "going")
            if parent:
                past.kids[parent].append(id)
    return past
