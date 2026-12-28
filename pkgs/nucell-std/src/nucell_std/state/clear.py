"""``clear``: a cell forgets what it keeps."""

from __future__ import annotations

import nu
import nustd.kv as kv
from nucell.cell import known

from .refs import cells_of, keys_of
from .shapes import State


__all__ = ["clear"]


def clear(cell: nu.StrArg) -> nu.Nu:
    """Erase all that a cell keeps in ``State``: its slots, and its entities of every kind.

    So its next run is like its first. The cells below it keep theirs. It
    writes ``State`` and only reads ``Store``, so it can't be in one ``atomic``
    with a change of the tree.

    Args:
        cell: The cell. It may be anywhere, also not under root.

    Raises:
        Missing: No such cell.
    """

    def erased(id: nu.Ref) -> nu.Nu:
        # The kinds are read from the store, so one whose package is gone is cleared too.
        def items(kind: nu.Ref) -> nu.Nu:
            return cells_of(kind)[id].to(kv.OrderedDictRef.slot(object)).erase()

        return State.cells[id].erase() >> nu.ForEachDo(keys_of(State.entities), items)

    return kv.atomic(nu.let(erased, id=known(cell)))
