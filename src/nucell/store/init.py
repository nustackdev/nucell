"""Making a store ready: its fixed containers and the root cell."""

from __future__ import annotations

import nu
import nustd.kv as kv
import nustd.time
from nucell.errors import Refused

from .new import new_node
from .root import FORMAT, ROOT, Store


__all__ = ["init_store"]


def init_store() -> nu.Nu:
    """Make what is missing of a ``Store``. Safe to run on every open.

    Raises:
        Refused: The store has another format.
    """
    info, indexes, run_indexes = Store.info, Store.indexes, Store.run_indexes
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
        >> Store.nodes.init({})
        >> Store.entries.init({})
        >> Store.content.init({})
        >> indexes.parents.init({})
        >> indexes.by_name.init({})
        >> indexes.by_spec.init({})
        >> indexes.detached.init({})
        >> Store.runs.init({})
        >> Store.run_children.init({})
        >> run_indexes.parents.init({})
        >> run_indexes.by_cell.init({})
        >> nu.IfDo(Store.nodes.contains(ROOT).not_(), new_node(ROOT))
    )
