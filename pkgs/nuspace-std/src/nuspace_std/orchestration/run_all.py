"""``run_all``: the children of a cell are run once, until all are done."""

from __future__ import annotations

import nu
from nu.lang import UNSET, Unset
from nuspace.cell import Cell
from nuspace.run import Here

from .arm import arm
from .keep import ensure_again


__all__ = ["run_all"]


class _Over(Exception):  # noqa: N818 -- no error
    """Ends the arm of a child that is done, as an arm doesn't end by itself."""


class _All(nu.Shape):
    #: What the children that failed are called.
    failed = nu.ListRef.slot(str)


def run_all(
    *,
    cells: nu.ListArg[str] | Unset = UNSET,
    again: nu.StrArg = "never",
    **kept: object,
) -> nu.Nu:
    """Run the children of the cell this is in, side by side, and end when all have.

    ::

        run_all()
        run_all(again="on-failure", tries=3)

    These are the children it finds at the start, without those that have no
    content. When one fails the others go on, and the whole fails at the end.
    One that is ended by :func:`~.asks.stop` is done, and is no failure. It
    yields nothing, and needs ``nu.arun``.

    Args:
        cells: The ids of the cells to run instead of all children.
        again: When a child is run again, as in :func:`~.keep.keep`.
        **kept: What else ``keep`` takes: ``tries``, ``shortest``, ``longest``.

    Raises:
        RuntimeError: Some failed. It names them, and their Runs say why.
        ValueError: ``again`` is none of the three.
    """

    def one(child: nu.Ref) -> nu.Nu:
        failed = _All.failed.append(Cell.from_id(child).path().fallback(child))
        over = nu.raise_(_Over, "over")
        held = arm(child, kept={"again": again, **kept}, failed=failed, over=over)
        return nu.TryCatch(held, errors=_Over, catch=nu.Noop())

    children = (
        Cell.from_id(Here.cell).children().filter(lambda id: Cell.from_id(id).spec.is_null().not_())
    )
    listed = children if cells is UNSET else cells
    told = nu.Reject(_All.failed.len() > 0, "failed: ", nu.Str(", ").join(_All.failed))
    each = nu.ForEachParAsync(listed, one)
    return ensure_again(again) >> nu.let(_All, each >> told, failed=nu.List.create())
