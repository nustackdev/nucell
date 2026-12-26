"""``arm``: what ``ctl`` does for one ticket. ``keep`` runs the cell, and here each run is an attempt."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nuspace.run import Run, run
from nuspace.store import Space
from nuspace_std.orchestration import keep

from .shapes import ATTEMPTS, ENDS, kept
from .ticket import last_attempt, ticket


if TYPE_CHECKING:
    from collections.abc import Mapping


__all__ = ["arm", "leave"]


class _Try(nu.Shape):
    """What is held of one attempt while it goes."""

    #: Whether it was written down, and its number.
    begun = nu.BoolRef.slot()
    number = nu.IntRef.slot()
    #: The Run, ``""`` before it began, and why there is none.
    run = nu.StrRef.slot()
    error = nu.StrRef.slot()


def _asked_since(cell: nu.Ref) -> nu.Bool:
    """Whether somebody asked since the last attempt."""
    return ticket(cell).asked > last_attempt(cell).ask.fallback(0)


def _is_on(cell: nu.Ref, turn: nu.Ref) -> nu.Bool:
    """Whether this is still the turn of ``cell``."""
    return kept().wanted[cell].fallback(ENDS) == turn


def leave(cell: nu.Ref) -> nu.Nu:
    """Take ``cell`` out of ``wanted``: it is stopped, or nobody asked since the last attempt. One commit."""
    over = nu.Or(ticket(cell).stopped, _asked_since(cell).not_())
    return kv.atomic(nu.IfDo(over, kept().wanted[cell].erase()))


def _begin(cell: nu.Ref, turn: nu.Ref) -> nu.Nu:
    """Write down an attempt, unless this turn is over: a newer ask is for the next one."""
    held, last, number = ticket(cell), last_attempt(cell), _Try.number
    asked, exit = _asked_since(cell), Run.from_id(last.run).exit.fallback("")
    by_ask = nu.If(held.restarted > last.ask.fallback(0), "restarted", "asked")
    by_itself = nu.Switch(exit, {"failed": "failed before", "ok": "ended before"}, "cut off")
    attempt = nu.Dict.of(
        ask=held.asked,
        why=nu.If(asked, by_ask, by_itself),
        by=nu.If(asked, held.by, ""),
        tries=nu.Int(nu.If(exit == "ok", 0, last.tries.fallback(0))) + 1,
    )
    added = (
        number.set(held.attempts.last(default=0) + 1)
        >> held.attempts[number].set(attempt)
        >> held.attempts[number - ATTEMPTS].erase()
    )
    return kv.atomic(_Try.begun.set(_is_on(cell, turn)) >> nu.IfDo(_Try.begun, added))


def _attempt(cell: nu.Ref, turn: nu.Ref) -> nu.Nu:
    """Run ``cell`` once, with an attempt that points to its Run or says why there is none."""
    attempt = ticket(cell).attempts[_Try.number]
    began = Run.from_id(_Try.run).exists()
    # The Run is in ``Space`` and this in ``State``, so it is a commit of its own.
    noted = kv.atomic(nu.IfDo(began, attempt.run.set(_Try.run), attempt.error.set(_Try.error)))
    begins = kv.atomic(Space.run_indexes.by_cell[cell].on_change())
    # Side by side, as the attempt points to its Run while that goes. Not by
    # ``ParallelAsync``, as that one runs only so many at once.
    both = {"run": run(cell, into=_Try.run), "note": nu.WaitUntil(begins, began) >> noted}
    ran = nu.ForEachParAsync(tuple(both), lambda which: nu.SwitchDo(which, both))
    failed = nu.TryCatch(
        ran,
        catch=lambda error: _Try.error.set(nu.Str(error)) >> nu.Raise(error),
        finally_=noted,
    )
    # When the turn is over, whatever began the next one is about to end this.
    tried = _begin(cell, turn) >> nu.IfDo(_Try.begun, failed, nu.Park())
    return nu.let(_Try, tried, run="", error="it was cut off before it began")


def arm(cell: nu.Ref, waits: Mapping[str, nu.FloatArg]) -> nu.Nu:
    """Run ``cell`` for as long as something is left to do, one turn at a time.

    It never ends by itself: it goes when the cell is out of ``wanted``.

    Args:
        cell: The id of the cell.
        waits: ``shortest`` and ``longest``, as :func:`~nuspace_std.orchestration.keep` takes them.
    """
    held, last, wanted = ticket(cell), last_attempt(cell), kept().wanted[cell]
    # A cell that can't even begin is not tried again until somebody asks.
    again = kv.atomic(nu.If(last.error.exists(), "never", held.again))
    asked = nu.WaitUntil(kv.atomic(held.asked.on_change()), kv.atomic(_asked_since(cell)))

    def one(turn: nu.Ref) -> nu.Nu:
        body = keep(_attempt(cell, turn), again=again, wake=asked, **waits)
        # How it failed is in its Run.
        kept_going = nu.TryCatch(body, catch=nu.Noop()) >> leave(cell)
        taken = nu.WhileDo(kv.atomic(_is_on(cell, turn)), kept_going)
        return nu.IfDo(turn == ENDS, leave(cell), taken)

    return nu.ReconcileLatest(kv.atomic(wanted.fallback(None)), kv.atomic(wanted.on_change()), one)
