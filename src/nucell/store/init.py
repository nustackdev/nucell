"""Making a store ready: its fixed containers and the root cell."""

from __future__ import annotations

import nu
import nustd.kv as kv
import nustd.time
from nucell.errors import Refused

from .new import new_cell
from .root import FORMAT, ROOT, Store


__all__ = ["init_store"]


def init_store() -> nu.Nu:
    """Make what is missing of a ``Store``. Safe to run on every open.

    Raises:
        Refused: The store has another format.
    """
    info, cells, runs = Store.info, Store.indexes.cells, Store.indexes.runs
    return kv.atomic(
        nu.Reject(
            info.format.fallback(FORMAT) != FORMAT,
            "the store has format ",
            info.format,
            ", this nucell reads ",
            FORMAT,
            exc_cls=Refused,
        )
        >> info.format.init(FORMAT)
        >> info.created_at.init(nustd.time.time())
        >> Store.cells.init({})
        >> Store.cell_children.init({})
        >> Store.cell_content.init({})
        >> cells.parent.init({})
        >> cells.child.init({})
        >> cells.by_name.init({})
        >> cells.by_class.init({})
        >> cells.by_attribute.init({})
        >> cells.by_spec.init({})
        >> cells.tops.init({ROOT: True})
        >> Store.runs.init({})
        >> Store.run_children.init({})
        >> Store.run_content.init({})
        >> runs.parent.init({})
        >> runs.by_cell.init({})
        >> runs.by_spec.init({})
        >> runs.by_state.init({})
        >> runs.tops.init({})
        >> nu.IfDo(Store.cells.contains(ROOT).not_(), new_cell(ROOT))
    )
