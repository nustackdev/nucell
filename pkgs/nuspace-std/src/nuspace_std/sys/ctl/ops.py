"""The four words: ``start``, ``wake``, ``restart`` and ``stop``. Each writes the ticket, in one commit."""

from __future__ import annotations

import math

import nu
import nustd.kv as kv
import nustd.time
from nuspace.cell import known
from nuspace.errors import Refused
from nuspace.run import Here, Run
from nuspace_std.orchestration.keep import ensure_again

from .shapes import CTL, ENDS, kept
from .ticket import is_running, last_attempt, ticket


__all__ = ["not_ctl", "restart", "start", "stop", "wake"]


#: Who asks if it is not said: the cell whose program this is in, ``""`` outside of one.
_ASKING = nu.TryCatch(Here.cell, errors=LookupError, catch=nu.Literal(""))


class _Args(nu.Shape):
    """What a word was given, each read once."""

    cell = nu.StrRef.slot()
    by = nu.StrRef.slot()
    again = nu.StrRef.slot()
    due = nu.FloatRef.slot()


_TICKET = ticket(_Args.cell)
_WANTED = kept().wanted[_Args.cell]

#: Somebody asks. Then one of the next two.
_ASK = _TICKET.asked.set(_TICKET.asked + 1) >> _TICKET.by.set(_Args.by)
#: The cell gets a turn, unless it has one.
_WANT = _WANTED.init(_TICKET.asked)
#: The cell gets a new turn, and the one it has ends.
_TURN = _WANTED.set(_TICKET.asked)


def not_ctl(cell: nu.StrArg) -> nu.Nu:
    """Refuse ``/sys/ctl``, which nobody can ask for."""
    return nu.Reject(nu.Str(cell) == CTL, "/sys/ctl can't run itself", exc_cls=Refused)


def _word(
    cell: nu.StrArg,
    by: nu.StrArg,
    written: nu.Nu,
    *,
    again: nu.StrArg = "on-failure",
    **given: nu.Nu,
) -> nu.Nu:
    """``written``, on a ticket that is there, in one commit."""
    new = nu.Dict.of(again=_Args.again, asked=0, restarted=0, stopped=False, by="")
    ready = not_ctl(_Args.cell) >> ensure_again(_Args.again) >> _TICKET.init(new)
    return kv.atomic(nu.let(_Args, ready >> written, cell=known(cell), by=by, again=again, **given))


def start(cell: nu.StrArg, *, again: nu.StrArg = "on-failure", by: nu.StrArg = _ASKING) -> nu.Nu:
    """Have a cell run, also one that is stopped.

    One that is running goes on, and only ``again`` changes. It counts when the
    cell ends.

    Args:
        cell: The cell.
        again: When it is run again: ``never``, ``on-failure`` or ``always``.
        by: Who asks. Left out, the cell whose program this is in.

    Raises:
        Missing: No such cell, or no ``/sys/ctl``.
        Refused: It is ``/sys/ctl`` itself. The script runs that one.
        ValueError: ``again`` is none of the three.
    """
    idle = nu.IfDo(is_running(_Args.cell).not_(), _ASK >> _WANT)
    # One that is stopped may still be ending, so it gets a turn of its own.
    begun = nu.IfDo(_TICKET.stopped, _ASK >> _TURN, idle)
    written = begun >> _TICKET.again.set(_Args.again) >> _TICKET.stopped.set(False)
    return _word(cell, by, written, again=again)


def wake(cell: nu.StrArg, *, due: nu.FloatArg = math.inf, by: nu.StrArg = _ASKING) -> nu.Nu:
    """Have a cell run once. One that is running runs once more afterwards, however often it was woken.

    One that is stopped stays so. A first ask gives it ``on-failure``, else
    ``again`` is left as it is.

    Args:
        cell: The cell.
        due: When it should have run, in seconds since the epoch, for who asks
            late. A run that is going and began after that is enough. Left
            out, none is.
        by: As in :func:`start`.

    Raises:
        Missing, Refused: As :func:`start`.
    """
    # One whose Run isn't known yet is just beginning.
    began = Run.from_id(last_attempt(_Args.cell).run).started_at.fallback(nustd.time.time())
    enough = nu.And(is_running(_Args.cell), began >= _Args.due)
    written = nu.IfDo(nu.Not(nu.Or(_TICKET.stopped, enough)), _ASK >> _WANT)
    return _word(cell, by, written, due=due)


def restart(cell: nu.StrArg, *, by: nu.StrArg = _ASKING) -> nu.Nu:
    """Have a cell begin again: end it first if it is running. Also for one that is stopped.

    Args:
        cell: The cell.
        by: As in :func:`start`.

    Raises:
        Missing, Refused: As :func:`start`.
    """
    written = _ASK >> _TICKET.restarted.set(_TICKET.asked) >> _TURN >> _TICKET.stopped.set(False)
    return _word(cell, by, written)


def stop(cell: nu.StrArg, *, by: nu.StrArg = _ASKING) -> nu.Nu:
    """End a cell, and have it stay down until it is started or restarted.

    Args:
        cell: The cell.
        by: As in :func:`start`.

    Raises:
        Missing, Refused: As :func:`start`.
    """
    written = _TICKET.stopped.set(True) >> nu.IfDo(_WANTED.exists(), _WANTED.set(ENDS))
    return _word(cell, by, written >> _TICKET.by.set(_Args.by))
