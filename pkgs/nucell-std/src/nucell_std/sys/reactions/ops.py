"""``add`` and ``remove``: a reaction is a cell under ``/sys/reactions``."""

from __future__ import annotations

import nu
from nucell.cell import Cell, known
from nucell.cell import add as add_cell


__all__ = ["REACTIONS", "add", "remove"]


#: The cell.
REACTIONS = Cell.from_path("/sys/reactions")


def add(name: nu.StrArg, *, change: nu.StrArg, wake: nu.StrArg) -> nu.Nu:
    """Have a change wake a cell from now on, in one commit.

    ::

        add("index-chat", change="from mylib import change", wake=Cell.from_path("/indexer"))

    Only written down, as any content: a mistake in ``change`` shows in the Run
    of the reaction. It is a cell like others, so a script that adds it on
    every start asks first if ``REACTIONS / name`` exists, and its
    ``set_content`` changes it.

    Args:
        name: What the reaction is called, a slug.
        change: Python source that sets ``change`` to what
            :func:`~.reaction.reaction` takes, with the imports it needs.
        wake: The cell to wake. The reaction holds its id, so it may move.

    Raises:
        Missing: No such cell, or no ``/sys/reactions``.
        Exists: A reaction has the name.
        Refused: The name is not a slug.
    """
    args = nu.Str(change) + "\n\nargs = {'change': change, 'wake': '" + known(wake) + "'}\n"
    return add_cell(REACTIONS, name, spec="nucell_std.reaction", version="0.1.0", args=args)


def remove(name: nu.StrArg) -> nu.Nu:
    """End a reaction for good. Its cell is taken out of the tree, and the name is free again.

    Args:
        name: What it is called.

    Raises:
        Missing: No reaction has the name.
    """
    return (REACTIONS / name).detach()
