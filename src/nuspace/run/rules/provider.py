"""``rules``: binds rules for a body."""

from __future__ import annotations

import nu
from nu.lang import UNSET, Unset

from .fabric import Rules, RulesRef


__all__ = ["rules"]


def rules(given: nu.DictArg[str, nu.Transform], *, body: nu.Nu | Unset = UNSET) -> nu.Bind:
    """Put something around the program of every cell that matches, for all runs in ``body``.

    ::

        def noted(program):
            return nu.TryCatch(program, finally_=nu.print("ended", Here.run))

        rules({".noted": noted, ".web .card[lang=en]": framed}, body=run(plane))

    A transform is a function that takes the program, a term, and returns the one
    to run instead. It is called each time a matching cell runs, before anything
    is evaluated. What it puts around the program is evaluated as a part of it,
    so it can read :class:`~nuspace.run.Here`, and what it raises fails the run.
    One that uses ``>>`` drops the value of the program, as a flow yields nothing;
    a bracket or a ``TryCatch(program, finally_=...)`` keeps it. A cell that a
    transform runs is under the rules too, so with ``*`` that never ends: write
    ``nu.Unbind(Rules, run(cell))`` there.

    The first rule is the outermost, as in ``nu.With``. The rules of an outer
    ``rules`` apply as well, outside these. ``nu.Unbind(Rules, body)`` starts
    with none. A program that binds rules does so for the cells it runs, not
    for itself.

    Args:
        given: Transforms by selector. A cell matches as in
            :meth:`Cell.matches <nuspace.cell.Cell.matches>`, by what it is
            when its run begins.
        body: What runs with them. Left out inside ``nu.With``.

    Raises:
        ValueError: Not a selector, or one that starts with ``>``, which no cell
            matches. When this opens, before the body, as the next.
        TypeError: Not a dict, or a transform is not callable.
    """
    around = nu.Fallback(RulesRef(), None)
    return nu.Bind(Rules, kwargs={"given": given, "around": around}, body=body)
