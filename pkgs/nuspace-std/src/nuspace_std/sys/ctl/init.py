"""``init_ctl``: the cell itself. And ``init_kept``, for a cell beside it that it keeps running."""

from __future__ import annotations

import nu
import nustd.kv as kv
from nuspace.cell import Cell, add
from nuspace.store import ROOT

from .ops import start
from .shapes import CTL
from .ticket import ticket


__all__ = ["init_ctl", "init_kept"]


_SYS = Cell.from_path("/sys")


def init_ctl() -> nu.Nu:
    """Add ``/sys`` and ``/sys/ctl`` where they are missing. Safe to run on every start.

    It goes after :func:`~nuspace.store.init_space`, and starts nothing.
    """
    content = {"spec": "nuspace_std.sys.ctl", "version": "0.1.0"}
    return kv.atomic(
        nu.IfDo(_SYS.exists().not_(), add(ROOT, "sys"))
        >> nu.IfDo(CTL.exists().not_(), add(_SYS, "ctl", **content))
    )


def init_kept(name: nu.StrArg, spec: nu.StrArg) -> nu.Nu:
    """Add the cell ``name`` under ``/sys`` where it is missing, with the class ``mp-proc``, and a ticket for it.

    One that has a ticket keeps it, so what was stopped stays so.
    """
    cell, content = _SYS.at(name), {"spec": spec, "version": "0.1.0", "cls": ["mp-proc"]}
    added = kv.atomic(nu.IfDo(cell.exists().not_(), add(_SYS, name, **content)))
    # Tickets are in ``State`` and cells in ``Space``, so it is a commit of its own.
    asked = kv.atomic(nu.IfDo(ticket(cell).exists().not_(), start(cell, again="always")))
    return added >> asked
