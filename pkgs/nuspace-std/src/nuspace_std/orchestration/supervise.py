"""``supervise``: the children of a cell are kept running."""

from __future__ import annotations

import nu
import nustd.kv as kv
from nu.lang import UNSET, Unset
from nuspace.cell import Cell
from nuspace.run import Here

from .arm import arm
from .keep import ensure_again


__all__ = ["supervise"]


def _content(child: nu.Ref) -> nu.Nu:
    """What a run of ``child`` is made from, ``None`` while it has no content."""
    cell = Cell.from_id(child)
    held = nu.Tuple.of(cell.spec, cell.version, cell.args)
    return kv.atomic(nu.If(cell.spec.is_null(), None, held))


def supervise(
    *,
    cells: nu.ListArg[str] | Unset = UNSET,
    change: nu.Nu | Unset = UNSET,
    again: nu.StrArg = "on-failure",
    **kept: object,
) -> nu.Nu:
    """Run the children of the cell this is in, side by side, for as long as it runs.

    ::

        supervise()
        supervise(again="never")

        in_view = state(View).ids
        shown = nu.Fallback(kv.atomic(in_view), [])
        supervise(cells=shown, change=kv.atomic(in_view.on_change()))

    One that is attached starts, one that is detached ends, and one that gets
    new content ends and starts again. Each is kept on its own, as by
    :func:`~.keep.keep`. One that fails for good or ends stays down, and the
    others don't notice: its Run says why. An edit or a
    :func:`~.asks.restart` brings it back. One with no content starts when it
    gets some.

    It never ends by itself, and needs ``nu.arun``.

    Args:
        cells: The ids of the cells to run instead of all children. What isn't
            there is left out. Read again on every ``change``.
        change: Tells that ``cells`` may have changed. Left out, a change of
            the children does, so ``cells`` that are read from somewhere else
            need it.
        again: When a child is run again: ``never``, ``on-failure`` or ``always``.
        **kept: What else ``keep`` takes: ``tries``, ``shortest``, ``longest``.

    Raises:
        ValueError: ``again`` is none of the three.
    """
    here = Cell.from_id(Here.cell)

    def one(child: nu.Ref) -> nu.Nu:
        held = arm(child, kept={"again": again, **kept}, failed=nu.Noop(), over=nu.Noop())
        return nu.ReconcileLatest(_content(child), Cell.from_id(child).on_content_change(), held)

    listed = (
        here.children()
        if cells is UNSET
        else nu.Filter(cells, lambda id: Cell.from_id(id).exists())
    )
    moved = here.on_children_change() if change is UNSET else change
    return ensure_again(again) >> nu.ReconcileLatestEach(listed, moved, one)
