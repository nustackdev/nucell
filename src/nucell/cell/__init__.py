"""Cells: reaching one, reading it, finding others from it, and changing them.

- :mod:`.reach`: from an id or a path to a cell.
- :mod:`.find`: selectors.
- :mod:`.ops`: the changes. They take ids. ``make`` and ``add`` are for you, the others are
  methods of a ``Cell``.
- :mod:`.cell`: the ``Cell``, and ``Cells`` for many.

Each uses only the ones above it. The walks, from a cell to the ones around it, are in
:mod:`nucell.tree`.
"""

from .cell import Cell, CellArg, Cells, CellsArg, Test
from .ops import add, make
from .ops.checks import AttributeArg, Change
from .reach import known


__all__ = [
    "AttributeArg",
    "Cell",
    "CellArg",
    "Cells",
    "CellsArg",
    "Change",
    "Test",
    "add",
    "known",
    "make",
]
