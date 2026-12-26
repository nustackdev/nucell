"""``init_reactions``: the cell itself."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nucell_std.sys.ctl.init import init_kept


if TYPE_CHECKING:
    import nu


__all__ = ["init_reactions"]


def init_reactions() -> nu.Nu:
    """Add ``/sys/reactions`` where it is missing, and have ``ctl`` keep it running. Safe to run on every start.

    It goes after :func:`~nucell_std.sys.ctl.init_ctl`. One that was stopped stays so.
    """
    return init_kept("reactions", "nucell_std.supervise")
