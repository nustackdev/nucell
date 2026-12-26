"""Entities: items of a kind, kept in the collections of cells.

They sit in the store of ``nuspace_std.state``, so there is nothing else to
bind::

    kv.sqlite_navigator(path, tags=(State,))

    class Note(Entity, name="mine.Note"):
        text = kv.StrRef.slot()

    kv.atomic(item(Note, "first").text.set("hello"))
    kv.atomic(nu.list(collection(Note).keys()))

What makes a kind is a subclass of :class:`Entity` with a full name. Its verbs
are plain classmethods, checked by who needs one (:mod:`.protocols`).

- :mod:`.base`: ``Entity``, and ``kind_name``.
- :mod:`.protocols`: what a kind can do, ``SupportsMatch`` and others.
- :mod:`.refs`: ``collection``, the items of a kind at one cell, and ``item``, one of them.
- :mod:`.search`: ``search``, one kind over all cells, a page at a time.
"""

from .base import Entity, kind_name
from .protocols import (
    SupportsForm,
    SupportsMatch,
    SupportsRender,
    SupportsRepr,
    SupportsSearchForm,
    SupportsStr,
)
from .refs import collection, item
from .search import search


__all__ = [
    "Entity",
    "SupportsForm",
    "SupportsMatch",
    "SupportsRender",
    "SupportsRepr",
    "SupportsSearchForm",
    "SupportsStr",
    "collection",
    "item",
    "kind_name",
    "search",
]
