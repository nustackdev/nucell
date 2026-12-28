"""Reaching a cell: by its id, or by a path. And the path that leads to one.

None opens a snapshot of its own: put ``kv.atomic`` around it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nu.lang import Null, is_null
from nucell.lang.path import UP, parse_path
from nucell.store import ROOT, Store
from nucell.tree import walk


if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping


__all__ = ["CELLS", "follow", "known", "path_to"]


#: The rows of the cells, for the walks.
CELLS = walk.Rows(
    "cell",
    Store.cells,
    Store.cell_children,
    Store.indexes.cells.parent,
    Store.indexes.cells.tops,
)


def _climb(cell: str | Null, parents: Mapping) -> Iterator[str]:
    """``cell``, its parent, and so on up. As :func:`~nucell.tree.walk.up`, for what is Python anyway."""
    at = cell
    while at is not None:
        yield at
        at = parents.get(at)


@nu.host
def _Follow(  # noqa: N802
    path: str | Null, start: str | Null, parents: Mapping, names: Mapping
) -> str | Null:
    if is_null(path):
        return Null(f"at the path {path!r}")
    parsed = parse_path(path)
    at = ROOT if parsed.absolute else start
    if is_null(at):
        return at
    for step in parsed.steps:
        there = parents.get(at) if step == UP else names[at]["ids"].get(step)
        if there is None:
            return Null(f"at {path}: no {step} in {at}")
        at = there
    return at


@nu.host
def _PathTo(cell: str | Null, cells: Mapping, parents: Mapping) -> str | Null:  # noqa: N802
    if is_null(cell):
        return cell
    *line, top = _climb(cell, parents)
    if top != ROOT:
        return Null(f"{cell}, which is not under root and has no path")
    return "/" + "/".join(cells[id]["name"] for id in reversed(line))


def known(cell: nu.StrArg) -> nu.Nu:
    """The id of ``cell``, for what needs one.

    Raises:
        Missing: It is NULL, a ``Cell`` that leads nowhere, or an id that is no cell.
    """
    return walk.known(CELLS, cell)


def follow(path: nu.StrArg, start: nu.StrArg) -> nu.Nu:
    """The id ``path`` leads to from ``start``, else a NULL that says which step led nowhere."""
    return _Follow(path, start, Store.indexes.cells.parent, Store.indexes.cells.child)


def path_to(cell: nu.StrArg) -> nu.Nu:
    """The path that leads to ``cell`` from the root, NULL when it is not under root."""
    return _PathTo(cell, Store.cells, Store.indexes.cells.parent)
