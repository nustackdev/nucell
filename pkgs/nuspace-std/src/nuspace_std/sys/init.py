"""``init_sys``: all cells of ``/sys``."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .cron import init_cron
from .ctl import init_ctl
from .reactions import init_reactions


if TYPE_CHECKING:
    import nu


__all__ = ["init_sys"]


def init_sys() -> nu.Nu:
    """Add ``/sys/ctl``, ``/sys/cron`` and ``/sys/reactions`` where they are missing. Safe to run on every start.

    ::

        init_space() >> init_sys() >> keep(run(CTL))

    It starts nothing: a script runs ``ctl``, and ``ctl`` runs the other two, in
    a process each when the ``presets`` are around it.
    """
    return init_ctl() >> init_cron() >> init_reactions()
