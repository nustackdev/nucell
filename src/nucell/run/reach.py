"""Reaching a run: by its id.

None opens a snapshot of its own: put ``kv.atomic`` around it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nucell.store import Store
from nucell.tree import walk


if TYPE_CHECKING:
    from nu.lang import NoneArg


__all__ = ["RUNS", "known", "known_or_none"]


#: The rows of the runs, for the walks.
RUNS = walk.Rows(
    "run",
    Store.runs,
    Store.run_children,
    Store.indexes.runs.parent,
    Store.indexes.runs.tops,
)


def known(run: nu.StrArg) -> nu.Nu:
    """The id of ``run``, for what needs one.

    Raises:
        Missing: It is NULL, a ``Run`` that leads nowhere, or an id that is no run.
    """
    return walk.known(RUNS, run)


def known_or_none(run: nu.StrArg | NoneArg) -> nu.Nu:
    """As :func:`known`, but ``None`` is no run and stays ``None``."""
    # In a list, as it may read NULL.
    return nu.let(lambda held: nu.If(held[0].is_(None), None, known(held[0])), held=nu.List.of(run))
