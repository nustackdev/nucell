"""The trees the benchmarks run on.

All have the same places, by which the cases know them::

    /
    ├── b0 ... b9    .board, each with ``size / 10`` cells inside, called c0, c1, ...
    ├── part         p0 ... p9
    └── empty

``wide``: the cells of a board are all directly inside it.
``deep``: they stand in lines of 100, each cell inside the one before it.

Every tenth ``c`` is ``.web``, all are ``.card`` and have a ``size``.
"""

from __future__ import annotations

import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from virtuals import Navigator

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.store import ROOT, Store, init_store
from nustd.kv import presets


__all__ = ["BOARDS", "LINE", "Made", "Tree", "forget", "grow", "open_tree"]


BOARDS = 10
LINE = 100


class Made(nu.Shape):
    """Where a case lets a change put the id of the new cell."""

    id = nu.StrRef.slot()


def forget(cell: nu.StrArg) -> nu.Nu:
    """Remove a top and all inside it from the store, as if it had never been there."""
    indexes = Store.indexes.cells

    def unlisted(id, by, words):
        return nu.ForEachDo(nu.set(words), lambda word: by[word].ids.del_item(id))

    def gone(id):
        held = Store.cells[id]
        out = nu.IfDo(indexes.parent.contains(id), indexes.parent.del_item(id))
        out = out >> nu.IfDo(held.name.exists(), indexes.by_name[held.name].ids.del_item(id))
        out = out >> unlisted(id, indexes.by_class, held.cls)
        out = out >> unlisted(id, indexes.by_attribute, held.attributes)
        for rows in (Store.cells, Store.cell_children, indexes.child):
            out = out >> rows.del_item(id)
        return out

    inside = Cell.from_id(cell).descendants().to_list()
    return kv.atomic(
        nu.let(lambda ids: nu.ForEachDo(ids, gone), ids=nu.List.of(cell) + inside)
        >> indexes.tops.del_item(cell)
    )


def grow(shape: str, size: int) -> nu.Nu:
    """The empty store made into a tree, with one commit for each board."""
    count = size // BOARDS

    def card(parent, n, **more):
        cls = nu.If(nu.Int(n) % 10 == 0, ["card", "web"], ["card"])
        return add(parent, nu.Str("c") + nu.str(n), cls=cls, attributes=nu.Dict.of(size=n), **more)

    def line(board, start):
        def cards(at):
            stop = nu.Int(start) + min(LINE, count)
            return nu.ForRangeDo(start, stop, lambda n: card(at, n, into=at))

        return nu.let(cards, at=board)

    def cards(board):
        if shape == "wide":
            return nu.ForRangeDo(0, count, lambda n: card(board, n))
        return nu.ForRangeDo(0, count, lambda start: line(board, start), step=LINE)

    def board(n):
        made = add(ROOT, nu.Str("b") + nu.str(n), cls=["board"], into=Made.id)
        return kv.atomic(made >> cards(Made.id))

    part = add(ROOT, "part", into=Made.id) >> nu.ForRangeDo(
        0, 10, lambda n: add(Made.id, nu.Str("p") + nu.str(n))
    )
    return nu.ForRangeDo(0, BOARDS, board) >> kv.atomic(part) >> add(ROOT, "empty")


@dataclass
class Tree:
    """A tree in an open store, and the cells of it that the cases use, by id."""

    ctx: nu.Context
    #: Seconds it took to grow.
    grown: float
    root: Cell
    #: One of the boards. Half of them are before it.
    board: Cell
    #: The board before that one.
    other: Cell
    #: A cell inside ``board``: the middle one of its children, or half way down its first line.
    card: Cell
    #: One of its ten children, in the middle.
    leaf: Cell
    part: Cell
    empty: Cell

    def run(self, term: nu.Nu) -> object:
        """Compile and run a term."""
        return nu.run(term, self.ctx)[0]


@contextmanager
def open_tree(storage: str, shape: str, size: int):
    """Grow a tree of ``size`` cells and the few beside them, in a store that is gone after."""
    with tempfile.TemporaryDirectory(prefix="nucell-bench-") as folder:
        kinds = {
            "memory": presets.memory_storage,
            "sqlite": lambda: presets.sqlite_storage(str(Path(folder) / "store")),
        }
        with kinds[storage]() as opened:
            ctx = nu.Context().bind(Navigator, Navigator(opened), Store).bind(dict, {}, Made)
            nu.run(init_store(), ctx)
            program = nu.compile(grow(shape, size))
            start = perf_counter()
            nu.eval(program, ctx)
            grown = perf_counter() - start

            middle = size // BOARDS // 2
            at = "/".join(f"c{n}" for n in range(min(LINE, size // BOARDS) // 2 + 1))
            paths = {
                "root": "/",
                "board": "/b5",
                "other": "/b4",
                "card": f"/b5/c{middle}" if shape == "wide" else f"/b5/{at}",
                "leaf": "/part/p5",
                "part": "/part",
                "empty": "/empty",
            }
            ids = {name: nu.run(Cell.from_path(path), ctx)[0] for name, path in paths.items()}
            yield Tree(ctx, grown, **{name: Cell.from_id(id) for name, id in ids.items()})
