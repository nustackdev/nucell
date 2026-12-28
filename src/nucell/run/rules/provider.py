"""``rules``: binds rules for a body."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nu.lang import UNSET, Unset

from .fabric import Rules, RulesRef


if TYPE_CHECKING:
    from .fabric import Rule


__all__ = ["rules"]


def rules(given: nu.ListArg[Rule], *, body: nu.Nu | Unset = UNSET) -> nu.Bind:
    """Put something around the program of the cells a function picks, for all runs in ``body``.

    ::

        def noted(program):
            return nu.TryCatch(program, finally_=nu.print("ended", Here.run))

        rules([
            (lambda cell: cell.cls.contains("noted"), noted),
            (lambda cell: True, framed),
        ], body=run(parent))

    A rule is a function and a transform. The function gets the
    :class:`~nucell.cell.Cell` and says whether the rule is for it, as the ones
    for :meth:`Cells.filter <nucell.cell.Cells.filter>` do: with one yes or no,
    not a stream. It is called once, to build the term, so there is no Python
    ``if`` on what the cell has. That is asked each time a run begins, in the same
    commit, so by what the cell is then. It only reads, and doesn't wait. What
    one raises is raised by ``run``, and nothing is written down.

    A transform is a function that takes the program, a term, and returns the one
    to run instead. It is called each time a cell runs that its rule is for,
    before anything is evaluated. What it puts around the program is evaluated as
    a part of it, so it can read :class:`~nucell.run.Here`, and what it raises
    fails the run. One that uses ``>>`` drops the value of the program, as a flow
    yields nothing; a bracket or a ``TryCatch(program, finally_=...)`` keeps it. A
    cell that a transform runs is under the rules too, so with a rule for every
    cell that never ends: write ``nu.Unbind(Rules, run(cell))`` there.

    The first rule is the outermost, as in ``nu.With``. The rules of an outer
    ``rules`` apply as well, outside these. ``nu.Unbind(Rules, body)`` starts
    with none. A program that binds rules does so for the cells it runs, not
    for itself.

    Args:
        given: The rules, a list of ``(function, transform)``.
        body: What runs with them. Left out inside ``nu.With``.

    Raises:
        TypeError: Not a list of such pairs, or a function is async. When this opens,
            before the body.
    """
    around = nu.Fallback(RulesRef(), None)
    return nu.Bind(Rules, kwargs={"given": given, "around": around}, body=body)
