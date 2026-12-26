"""``cron``: the program of ``/sys/cron``."""

from __future__ import annotations

import nu
import nustd.kv as kv
import nustd.time
from nuspace_std.state.refs import keys_of
from nuspace_std.sys.ctl import wake

from .shapes import kept
from .times import next_at, next_every, next_time, opening, times


__all__ = ["cron"]


#: Seconds until it looks at the clock again, at most. Waiting stands still while
#: the machine sleeps, and the clock can be set.
_LOOKS = 60


def _wait(until: nu.Ref) -> nu.Nu:
    """Wait until the clock says so."""
    left = nu.Float(until) - nustd.time.time()
    return nu.WhileDo(left > 0, nu.Delay(nu.List.of(left, _LOOKS).iter().min()))


def _has_come(time: nu.Float, now: nu.Ref) -> nu.Nu:
    """Whether ``time`` is there, and not later than ``now``."""
    return nu.And(time.is_null().not_(), time <= now)


def _ask(cell: nu.Ref) -> nu.Nu:
    """Wake ``cell`` if a time has come, once for all that have, and note them. One commit."""
    held, due = times(cell), next_time(cell)

    def asked(now: nu.Ref) -> nu.Nu:
        noted = (
            nu.IfDo(_has_come(next_every(cell), now), held.every.since.set(now))
            >> nu.IfDo(_has_come(next_at(cell), now), held.at.since.set(now))
            >> nu.IfDo(held.opened.exists(), held.opened.set(opening()))
        )
        return nu.IfDo(_has_come(due, now), wake(cell, due=due) >> noted)

    return kv.atomic(nu.let(asked, now=nustd.time.time()))


def cron() -> nu.Nu:
    """Wake every cell when one of its times comes, by asking ``/sys/ctl``.

    It follows the times for as long as it runs, one arm per cell. What came
    while it didn't run is asked for once, and not at all when the cell began
    to run since and still does.

    It never ends by itself, and needs the ``State`` store and ``nu.arun``.
    """

    def arm(cell: nu.Ref) -> nu.Nu:
        # Asking and a change of the times both move the next one, and that begins the next wait.
        change = kv.atomic(times(cell).on_change())
        return nu.ReconcileLatest(next_time(cell), change, lambda next: _wait(next) >> _ask(cell))

    held = kept().times
    return nu.ReconcileLatestEach(
        kv.atomic(keys_of(held)), kv.atomic(held.on_children_change()), arm
    )
