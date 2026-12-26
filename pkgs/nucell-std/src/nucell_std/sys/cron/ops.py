"""The four words: ``every``, ``at``, ``at_open`` and ``remove``. Each writes the times of a cell, in one commit."""

from __future__ import annotations

import nu
import nustd.kv as kv
import nustd.time
from nucell.cell import known
from nucell_std.sys.ctl.ops import not_ctl
from nustd.datetime import time as clock_time
from nustd.datetime.mem import TimeRef

from .shapes import WEEKDAYS
from .times import opening, times


__all__ = ["at", "at_open", "every", "remove"]


class _Args(nu.Shape):
    """What a word was given, each read once."""

    cell = nu.StrRef.slot()
    seconds = nu.FloatRef.slot()
    clock = TimeRef.slot()
    weekdays = nu.ListRef.slot(str)


_TIMES = times(_Args.cell)


def _word(cell: nu.StrArg, written: nu.Nu, **given: nu.Nu) -> nu.Nu:
    """``written``, in one commit."""
    return kv.atomic(nu.let(_Args, not_ctl(_Args.cell) >> written, cell=known(cell), **given))


def every(cell: nu.StrArg, seconds: nu.FloatArg) -> nu.Nu:
    """Have a cell woken again and again, first when the seconds have gone by.

    They count from the last time it was asked for this way, however long the
    cell runs. To set the same again changes nothing, so a script can say it on
    every start. Others replace them, and count from now.

    Args:
        cell: The cell.
        seconds: How long from one time to the next.

    Raises:
        Missing: No such cell, or no ``/sys/cron``.
        Refused: It is ``/sys/ctl``, which nobody can ask for.
        ValueError: ``seconds`` is not above 0.
    """
    held, given = _TIMES.every, _Args.seconds
    some = nu.Ensure(given > 0, "every ", given, " seconds is no time", exc_cls=ValueError)
    wanted = nu.Dict.of(seconds=given, since=nustd.time.time())
    written = some >> nu.IfDo(held.seconds != given, held.set(wanted))
    return _word(cell, written, seconds=seconds)


def at(cell: nu.StrArg, clock: nu.StrArg, weekdays: nu.ListArg[str] = WEEKDAYS) -> nu.Nu:
    """Have a cell woken each day at a time, by the clock of the machine.

    A time that came while nothing ran is asked for when the system opens, once.
    To set the same again changes nothing, as with :func:`every`.

    Args:
        cell: The cell.
        clock: The time, as ``03:00`` or ``03:00:30``.
        weekdays: Only on these: ``mon``, ``tue``, ``wed``, ``thu``, ``fri``,
            ``sat``, ``sun``. Left out, on each.

    Raises:
        Missing, Refused: As :func:`every`.
        ValueError: ``clock`` is no such time, or ``weekdays`` has none or another word.
    """
    held, days = _TIMES.at, _Args.weekdays
    known_days = days.iter().map(lambda day: nu.List(WEEKDAYS).contains(day)).all()
    some = nu.Ensure(
        nu.And(days.len() > 0, known_days),
        "weekdays are some of ",
        ", ".join(WEEKDAYS),
        ", not ",
        days,
        exc_cls=ValueError,
    )
    same = nu.And(held.clock == _Args.clock, held.weekdays == days)
    wanted = nu.Dict.of(clock=_Args.clock, weekdays=days, since=nustd.time.time())
    written = some >> nu.IfDo(nu.Not(same), held.set(wanted))
    given = {"clock": clock_time.from_iso(clock), "weekdays": nu.list(weekdays)}
    return _word(cell, written, **given)


def at_open(cell: nu.StrArg) -> nu.Nu:
    """Have a cell woken each time the system opens, which is when ``/sys/ctl`` begins to run.

    Set while the system is open, it counts from the next time.

    Args:
        cell: The cell.

    Raises:
        Missing, Refused: As :func:`every`.
    """
    return _word(cell, _TIMES.opened.init(opening()))


def remove(cell: nu.StrArg) -> nu.Nu:
    """Have a cell woken at no time any more, whatever was set. One with no times is left as it is.

    Args:
        cell: The cell.

    Raises:
        Missing, Refused: As :func:`every`.
    """
    return _word(cell, _TIMES.erase())
