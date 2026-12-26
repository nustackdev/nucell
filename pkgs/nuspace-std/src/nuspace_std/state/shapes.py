"""The root shape of the ``State`` store: what programs keep, by cell id.

::

    State
    ├── nodes[id]                       the slots of the shapes a program puts there
    └── entities[kind][id][key]         the items of a kind, per cell, in order

It is another store than ``Space``, so no ``atomic`` writes both. Bind each under
its own tag: in one store together, their ``nodes`` would overwrite each other.
It needs nothing made ready: what a write needs is made by that write.

Entities go kind first, so a search reads one kind and nothing else. ``key``
is given by the program and unique within its kind at that cell. kv takes no
container as a dict value, so the levels of ``entities`` are declared
``object`` and named as the containers they are in :mod:`.refs` and
in ``nuspace_std.entity``, and nowhere else.
"""

from __future__ import annotations

import nu
import nustd.kv as kv


__all__ = ["NodeState", "State"]


class NodeState(nu.Shape):
    """What one cell keeps. Empty here: a program puts its own shape on it, see :func:`.refs.state`."""


class State(nu.Shape):
    """The root shape, and the tag its store is bound under."""

    #: By cell id. Only cells that keep something.
    nodes = kv.LogDictRef.slot(NodeState)
    #: By the name of a kind.
    entities = kv.LogDictRef.slot(object)
