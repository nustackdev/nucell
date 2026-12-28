"""What a new cell or run starts with: an id nobody has, and for a cell its empty records."""

from __future__ import annotations

import nu
from nucell.errors import Exists
from nucell.lang.name import generated_name

from .root import Store


__all__ = ["new_cell", "new_cell_id", "new_run_id"]


#: Tries at a free id before giving up. More than one is rare already.
_TRIES = 5


def _free_id(rows: nu.Ref) -> nu.Nu:
    """An id that is no key of ``rows``."""
    return nu.StepUntil(
        generated_name(),
        lambda _: generated_name(),
        lambda id: rows.contains(id).not_(),
        limit=_TRIES,
        exc_cls=Exists,
        msg="no free id found",
    )


def new_cell_id() -> nu.Nu:
    """An id that no cell has.

    Raises:
        Exists: None was found.
    """
    return _free_id(Store.cells)


def new_run_id() -> nu.Nu:
    """An id that no run has.

    Raises:
        Exists: None was found.
    """
    return _free_id(Store.runs)


def new_cell(id: nu.StrArg) -> nu.Nu:
    """Write an empty cell, with its empty children and names, so all can be read and watched.

    Where it is, a parent or that it is a top, is for the caller to write.

    Slot by slot: a record set as one dict stores what is inside it as plain
    dicts and lists, not the way its slots declare.
    """
    cell = Store.cells[id]
    return (
        cell.cls.set([])
        >> cell.attributes.set({})
        >> Store.cell_children[id].ids.set({})
        >> Store.indexes.cells.child[id].ids.set({})
    )
