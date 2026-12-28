"""``search``: the items of a kind its ``match`` holds for, a page of cells at a time.

It walks ``State.entities[kind]`` cell by cell, in the order the cells first
held one, and asks the kind's ``match`` of each item there. A kind only says
what a match is (:class:`~.protocols.SupportsMatch`).

No index: a search reads every item of the kind, so it is paged. One call
reads at most ``limit`` cells past a cursor and says where to go on. The
caller asks again, one bracket per page.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import nu
from nucell.errors import Missing
from nucell_std.state.refs import cells_of, keys_of

from .base import kind_name
from .protocols import SupportsMatch
from .refs import items_at


if TYPE_CHECKING:
    from .base import Entity


__all__ = ["SEARCH_CELLS", "search"]


#: How many cells one page of :func:`search` reads by default.
SEARCH_CELLS = 50


def search(
    kind: type[Entity],
    *,
    after: nu.StrArg = "",
    limit: nu.IntArg = SEARCH_CELLS,
    **question: Any,  # noqa: ANN401
) -> nu.Dict:
    """One page of the items of ``kind`` its ``match`` holds for: at most ``limit`` cells past ``after``.

    A bare read of ``State`` alone: put it in an ``atomic``, one per page. A
    cell that is not under root keeps its items, so they are found too.

    Args:
        kind: The kind, a class that has ``match``.
        after: The ``after`` of the last page, ``""`` to start.
        limit: The most cells this page reads, at least 1. The items of a cell are read
            whole, so a page is bounded by cells, not by items.
        **question: The keywords of ``match``. With none, it is called with none.

    Yields:
        ``{"hits": [...], "after": id}``: the hits, ``{"kind": name,
        "cell": id, "key": key}`` each, cell by cell, those of a cell in the
        order of its items. ``after`` is the cursor for the next page, ``""``
        when the kind is through.

    Raises:
        Missing: The cell at ``after`` holds no items of the kind any more:
            the cursor is lost, search again from the start.
        TypeError: The kind has no ``match``, or is no Entity subclass, at build.
    """
    name = kind_name(kind)
    if not isinstance(kind, SupportsMatch):
        msg = f"{name} has no match: it cannot be searched"
        raise TypeError(msg)
    cells = cells_of(name)

    def at(cell: nu.Str) -> nu.Nu:
        held = items_at(kind, cell)

        def hit(key: nu.ObjectRef) -> nu.Nu:
            return nu.Dict.of(kind=name, cell=cell, key=nu.Str(key))

        found = keys_of(held).iter().filter(lambda key: kind.match(held[nu.Str(key)], **question))
        return found.map(hit).to_list()

    def paged(read: nu.ObjectRef) -> nu.Nu:
        page = nu.List(read)
        hits = page.iter().map(lambda cell: at(nu.Str(cell))).flatten().to_list()
        more = page.len() == limit
        return nu.Dict.of(hits=hits, after=nu.If(more, page[-1], ""))

    start = nu.Str(after) == ""
    there = cells.exists()
    first = nu.If(there, nu.List(cells.keys(limit=limit)), nu.Literal([]))
    on = nu.Require(
        there.and_(cells.contains(after)),
        nu.List(cells.keys(after=after, limit=limit)),
        nu.Str("search cursor ") + nu.Str(after) + " holds no " + name + " any more",
        exc_cls=Missing,
    )
    return nu.Dict(nu.let(paged, read=nu.If(start, first, on)))
