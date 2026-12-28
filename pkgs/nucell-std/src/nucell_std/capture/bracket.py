"""``capture``: what a program prints is kept."""

from __future__ import annotations

import nu
import nustd.capture
from nucell.run import Here

from .save import save
from .shapes import CAP


__all__ = ["capture"]


def capture(program: nu.Nu, run: nu.StrArg = Here.run) -> nu.Nu:
    """``program``, with what it prints saved as printed by ``run`` instead of shown.

    It yields what ``program`` yields, and saves also when that fails or is
    cancelled. Being a term in and a term out, it fits a rule as it is::

        rules([(lambda cell: cell.cls.contains("quiet"), capture)], body=...)

    It saves once, at the end. To save earlier too, put :func:`save` in the
    program.

    Args:
        program: What prints.
        run: The run, by id or as a :class:`~nucell.run.Run`. It is not looked
            up. Left out, the one that is going.
    """
    return nustd.capture.capture(CAP, body=nu.TryCatch(program, finally_=save(run, final=True)))
