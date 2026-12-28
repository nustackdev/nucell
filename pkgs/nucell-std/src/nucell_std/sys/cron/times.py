"""Reading the times of a cell, and working out which one is next."""

from __future__ import annotations

import nu
import nustd.kv as kv
from nucell.store import Store
from nucell_std.sys.ctl import CTL
from nustd.datetime import date, datetime, timedelta

from .shapes import WEEKDAYS, kept


__all__ = ["next_at", "next_every", "next_time", "opening", "times"]


def times(cell: nu.StrArg) -> kv.ShapeRef:
    """The times of ``cell``: a kv ref to read and watch. Written by the four words only.

    ::

        kv.atomic(times(cell).every.seconds)
        kv.atomic(times(cell).at.clock)

    What it has is in :class:`~.shapes.Times`. What isn't wanted reads NULL, and
    all of it when there is no cell.
    """
    # Nothing is ever kept under "", so it reads NULL when there is no cell.
    return kept().times[nu.Fallback(cell, "")]


def opening() -> nu.Str:
    """Which opening of the system this is: the last run of ``ctl``. ``""`` before the first."""
    return nu.Str(Store.indexes.runs.by_cell[CTL].ids.last(default=""))


def next_every(cell: nu.StrArg) -> nu.Float:
    """When ``every`` is due. NULL when it isn't wanted, as the next one."""
    held = times(cell).every
    return nu.Float(nu.If(held.exists(), held.since + held.seconds, nu.NullForm()))


def next_at(cell: nu.StrArg) -> nu.Float:
    """When ``at`` is due: the first such time after its ``since``."""
    held = times(cell).at
    first = datetime.from_timestamp(held.since).date()
    # Eight, as it may be this weekday only and its time has passed.
    days = nu.List(range(8)).iter().map(lambda n: first + timedelta.of(days=n))
    wanted = days.filter(lambda day: held.weekdays.contains(nu.List(WEEKDAYS)[date(day).weekday()]))
    due = wanted.map(lambda day: datetime.combine(day, held.clock).timestamp())
    after = due.filter(lambda time: time > held.since).first()
    return nu.Float(nu.If(held.exists(), after, nu.NullForm()))


def next_time(cell: nu.StrArg) -> nu.Float:
    """When ``cell`` is woken next, in seconds since the epoch. NULL when no time will come.

    One that is past is asked for as soon as ``cron`` runs. ``at_open`` counts
    only while it is due: nobody knows when the system opens next.
    """
    opened = times(cell).opened
    now = nu.If(nu.And(opened.exists(), opened != opening()), 0.0, nu.NullForm())
    some = nu.List.of(next_every(cell), next_at(cell), now).iter()
    first = some.filter(lambda time: nu.Not(nu.IsNull(time))).sorted().iter().first(nu.NullForm())
    return nu.Float(kv.atomic(first))
