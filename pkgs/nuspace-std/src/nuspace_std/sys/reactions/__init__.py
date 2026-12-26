"""``/sys/reactions``: did something change? A child cell per reaction watches one thing and wakes a cell.

::

    add("index-chat", wake=Cell.from_path("/indexer"), change='''
    from nuspace.cell import Cell
    from nuspace_std.state import state
    from mylib import Inbox

    change = state(Inbox, Cell.from_path("/chat")).on_change()
    ''')
    remove("index-chat")

The cell itself has no program of its own: its Spec is ``supervise``, which
keeps its children running, side by side in one process. Any cell that watches
something can sit there, one with the Spec ``reaction`` is only the everyday one.

- :mod:`.reaction`: ``reaction``, the Spec of a child.
- :mod:`.ops`: ``add`` and ``remove``.
- :mod:`.init`: ``init_reactions``, which adds the cell.
"""

from .init import init_reactions
from .ops import REACTIONS, add, remove
from .reaction import reaction


__all__ = ["REACTIONS", "add", "init_reactions", "reaction", "remove"]
