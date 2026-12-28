"""Cells: reaching one, reading it, finding others from it, and changing them.

- :mod:`.walk`: from an id or a path to a cell, and from a cell to the ones around it.
- :mod:`.find`: selectors.
- :mod:`.ops`: the changes. They take ids. ``make`` and ``add`` are for you, the others are
  methods of a ``Cell``.
- :mod:`.cell`: the ``Cell``, and ``Cells`` for many.

Each uses only the ones above it.
"""

from .cell import Cell, CellArg, Cells, CellsArg, Test
from .ops import add, make
from .ops.checks import AttributeArg, Change
from .walk import known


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
