"""``stop``, ``restart`` and ``restart_child``: asking whoever runs a cell to end it or run it again.

An ask is kept in the State of the cell that runs the other, for as long as it
holds: until the next one, or until the child gets new content or is no longer run.
"""

from __future__ import annotations

import nu
import nustd.kv as kv
import nustd.time
from nucell.cell import known
from nucell.errors import Missing
from nucell.run import Here, Run
from nucell_std.state import state


__all__ = ["ask_about", "restart", "restart_child", "stop"]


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


def _ask(child: nu.StrArg, by: nu.StrArg, what: str) -> nu.Nu:
    ask = nu.Tuple.of(what, nustd.time.time())
    return kv.atomic(ask_about(child, by).set(ask))


def _ask_whoever_began(run: nu.StrArg, what: str) -> nu.Nu:
    by = Run.from_id(run).parent()
    begun = nu.Ensure(
        by.exists(), "no run that a cell began: ", nu.Fallback(run, "none"), exc_cls=Missing
    )
    return begun >> _ask(Run.from_id(run).cell, by, what)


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
        Missing: No such Run, or no Run started it.
    """
    return _ask_whoever_began(run, "stop")


def restart(run: nu.StrArg) -> nu.Nu:
    """As :func:`stop`, but to run the cell again: end it first if it is still going."""
    return _ask_whoever_began(run, "restart")


def restart_child(child: nu.StrArg, *, by: nu.StrArg = Here.run) -> nu.Nu:
    """As :func:`restart`, but by the cell, so also when it never ran or can't be built.

    ::

        nu.ParallelAsync(
            supervise(again="never"),
            nu.ReactEvery(asked, lambda child: restart_child(child)),
        )

    Args:
        child: A cell that ``by`` runs with ``supervise`` or ``run_all``.
        by: The Run that runs it, by id. Left out, the one this is in.

    Raises:
        Missing: No such cell, or no such Run.
    """
    runs = nu.Ensure(Run.from_id(by).exists(), "no run ", by, exc_cls=Missing)
    return runs >> _ask(known(child), by, "restart")
