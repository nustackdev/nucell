"""``stop`` and ``restart``: asking whoever runs a cell, by the id of the Run.

An ask is kept in the State of the cell that runs the other, for as long as it
holds: until the next one, or until the child gets new content or is no longer run.
"""

from __future__ import annotations

import nu
import nustd.kv as kv
import nustd.time
from nucell.errors import Missing
from nucell.run import Run
from nucell_std.state import state


__all__ = ["ask_about", "restart", "stop"]


class _Asks(nu.Shape):
    """What is asked about one child."""

    #: By the id of the run that runs it: ``stop`` or ``restart``, and when.
    by_run = kv.DictRef.slot(tuple)


class _Asked(nu.Shape):
    """What the State of a cell that runs others has for this."""

    #: By the id of the child.
    run_asks = kv.DictRef.slot(_Asks)


def ask_about(child: nu.StrArg, by: nu.StrArg) -> nu.Ref:
    """What is asked last of the run ``by`` about ``child``, which it runs."""
    return state(_Asked, Run.from_id(by).cell).run_asks[child].by_run[by]


def _ask(run: nu.StrArg, what: str) -> nu.Nu:
    by = Run.from_id(run).parent()
    begun = nu.Ensure(
        by.exists(), "no run that a cell began: ", nu.Fallback(run, "none"), exc_cls=Missing
    )
    ask = nu.Tuple.of(what, nustd.time.time())
    return begun >> kv.atomic(ask_about(Run.from_id(run).cell, by).set(ask))


def stop(run: nu.StrArg) -> nu.Nu:
    """Ask the ``supervise`` or ``run_all`` that began ``run`` to end it.

    It stays down until it is restarted, gets new content, or the cell that runs it runs
    again. When ``run`` has ended and its cell was begun again since, that one
    is ended. What another program began of the same cell is left alone.

    This only writes the ask down. When something else began ``run``, nobody
    hears it.

    Args:
        run: A Run, by id.

    Raises:
        Missing: No such Run, or it is a root run, which no cell began.
    """
    return _ask(run, "stop")


def restart(run: nu.StrArg) -> nu.Nu:
    """As :func:`stop`, but to run the cell again: end it first if it is still going."""
    return _ask(run, "restart")
