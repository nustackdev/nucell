"""``clear``: a cell forgets what it keeps."""

from __future__ import annotations

import nu
import nustd.kv as kv
from nuspace.cell.walk import known

from .refs import keys_of, nodes
from .shapes import State


__all__ = ["clear"]


def clear(cell: nu.StrArg) -> nu.Nu:
    """Erase all that a cell keeps in ``State``: its slots, and its entities of every kind.

    So its next run is like its first. The cells below it keep theirs. It
    writes ``State`` and only reads ``Space``, so it can't be in one ``atomic``
    with a change of the space.

    Args:
        cell: The cell. It may be detached.

    Raises:
        Missing: No such cell.
    """

    def erased(id: nu.Ref) -> nu.Nu:
        # The kinds are read from the store, so one whose package is gone is cleared too.
        def items(kind: nu.Ref) -> nu.Nu:
            return nodes(kind)[id].to(kv.OrderedDictRef.slot(object)).erase()

        return State.nodes[id].erase() >> nu.ForEachDo(keys_of(State.entities), items)

    return kv.atomic(nu.let(erased, id=known(cell)))
