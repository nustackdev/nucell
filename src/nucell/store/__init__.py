"""The store of a system.

- :mod:`.root`: the root shape, ``Store``.
- :mod:`.cell`: the shapes of a cell.
- :mod:`.run`: the shapes of a run.
- :mod:`.content`: the shape of a content, for both.
- :mod:`.new`: what a new cell or run starts with.
- :mod:`.init`: the term that makes a store ready.
"""

from .cell import CellRecord
from .content import Content
from .init import init_store
from .new import new_cell, new_cell_id, new_run_id
from .root import FORMAT, ROOT, Info, Store
from .run import EXITS, GOING, RunRecord


__all__ = [
    "EXITS",
    "FORMAT",
    "GOING",
    "ROOT",
    "CellRecord",
    "Content",
    "Info",
    "RunRecord",
    "Store",
    "init_store",
    "new_cell",
    "new_cell_id",
    "new_run_id",
]
