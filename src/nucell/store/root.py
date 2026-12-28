"""The root shape of the ``Store``, flat by id.

What it holds of a cell is in :mod:`.cell`, of a run in :mod:`.run`, and what
both have alike in :mod:`.content`.

::

    Store
    ├── info                        format, created_at
    ├── cells[id]                   name, cls, attributes[name]
    ├── cell_children[id]           ids[id of a child], in order
    ├── cell_content[id]            spec, version, args
    ├── runs[id]                    cell, started_at, ended_at, exit, error
    ├── run_children[id]            ids[id of a child], in order
    ├── run_content[id]             spec, version, args
    └── indexes
        ├── cells
        │   ├── parent[id]          the id of its parent
        │   ├── child[parent]       ids[name of a child], the id of that child
        │   ├── by_name[name]       ids[id]
        │   ├── by_class[word]      ids[id]
        │   ├── by_attribute[name]  ids[id]
        │   ├── by_spec[spec]       ids[id]
        │   └── tops[id]            the ones with no parent
        └── runs
            ├── parent[id]          the id of the run that started it
            ├── by_cell[cell]       ids[id], in order
            ├── by_spec[spec]       ids[id], in order
            ├── by_state[state]     ids[id], in order: going, ok, failed or cancelled
            └── tops[id]            the ones no run started, in order

Every record is by id, and none repeats it. Two cells or runs are only in
relation to each other in ``cell_children``, ``run_children`` and ``parent``.
"""

from __future__ import annotations

import nu
import nustd.kv as kv

from .cell import CellChildren, CellIndexes, CellRecord
from .content import Content
from .run import RunChildren, RunIndexes, RunRecord


__all__ = ["FORMAT", "ROOT", "Info", "Store"]


#: The store layout. A store of another format is refused.
FORMAT = 4

#: The id of the root cell: a top that is always there, where ``/`` starts.
ROOT = "root"


class Info(nu.Shape):
    """About the store as a whole."""

    format = kv.IntRef.slot()
    created_at = kv.FloatRef.slot()


class Indexes(nu.Shape):
    """What is found without a scan."""

    cells = kv.ShapeRef.slot(CellIndexes)
    runs = kv.ShapeRef.slot(RunIndexes)


class Store(nu.Shape):
    """The root shape, and the tag its store is bound under."""

    info = kv.ShapeRef.slot(Info)
    #: By cell id.
    cells = kv.DictRef.slot(CellRecord)
    #: By cell id. Every cell has a row, also one with no children.
    cell_children = kv.DictRef.slot(CellChildren)
    #: By cell id. Only cells that have one.
    cell_content = kv.DictRef.slot(Content)
    #: By run id.
    runs = kv.DictRef.slot(RunRecord)
    #: By run id: the runs it started. Every run has a row.
    run_children = kv.DictRef.slot(RunChildren)
    #: By run id: what its cell held when it began. Only runs of a cell that had one.
    run_content = kv.DictRef.slot(Content)
    indexes = kv.ShapeRef.slot(Indexes)
