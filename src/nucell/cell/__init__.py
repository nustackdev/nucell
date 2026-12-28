"""Cells: reaching one, reading it, finding others from it, and changing them.

- :mod:`.walk`: from an id or a path to a cell, and up to the top.
- :mod:`.find`: selectors.
- :mod:`.ops`: the changes. They take ids.
- :mod:`.cell`: the ``Cell``.

Each uses only the ones above it.
"""

from .cell import Cell
from .ops import (
    add,
    attach,
    del_attribute,
    detach,
    edit,
    make,
    set_attribute,
    set_content,
)
from .walk import known


__all__ = [
    "Cell",
    "add",
    "attach",
    "del_attribute",
    "detach",
    "edit",
    "known",
    "make",
    "set_attribute",
    "set_content",
]
