"""``keep``: a term is run again when it ends."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.time
from nu.lang import UNSET, Unset


if TYPE_CHECKING:
    from nu.lang import NoneArg


__all__ = ["AGAIN", "ensure_again", "keep"]


#: When something is run again.
AGAIN = ("never", "on-failure", "always")


class _Keep(nu.Shape):
    """What one ``keep`` was given, each read once, and where it is."""

    #: ``None`` for no end.
    tries = nu.ObjectRef.slot()
    shortest = nu.FloatRef.slot()
    longest = nu.FloatRef.slot()
    #: Whether it goes on.
    going = nu.BoolRef.slot()
    began = nu.FloatRef.slot()
    #: How often it failed in a row.
    failed = nu.IntRef.slot()
    #: How long to wait after the next failure.
    wait = nu.FloatRef.slot()


def ensure_again(again: nu.StrArg) -> nu.Nu:
    """Refuse what is not one of :data:`AGAIN`."""
    known = nu.List(AGAIN).contains(again)
    return nu.Ensure(known, "again is ", ", ".join(AGAIN), ", not ", again, exc_cls=ValueError)


def keep(
    body: nu.Nu,
    *,
    again: nu.StrArg = "on-failure",
    tries: nu.IntArg | NoneArg = None,
    wake: nu.Nu | Unset = UNSET,
    shortest: nu.FloatArg = 0.5,
    longest: nu.FloatArg = 30.0,
) -> nu.Nu:
    """Run ``body``, and again when it ends, as ``again`` says.

    ::

        keep(run(sync), again="always")
        keep(run(training), tries=5)

    It waits before each time: the shortest wait after a good end, and after a
    failure one that doubles. That one starts small again after a good end, and
    once ``body`` ran longer than the longest wait. Being cancelled is not an
    end, so then this ends too. It yields nothing.

    Args:
        body: Any term that does something, not only a ``run``.
        again: ``never``, ``on-failure`` or ``always``. Read when ``body`` ends,
            so a ref can change it meanwhile.
        tries: How often it may fail in a row, then the last error goes on.
            ``None`` for no end.
        wake: What cuts a wait short when it ends, begun with each wait:
            ``nu.ReactOnce(ref.on_change())``, or a ``nu.WaitUntil`` for
            something that may have come while ``body`` ran.
        shortest: Seconds of the shortest wait.
        longest: Seconds of the longest wait.

    Raises:
        ValueError: ``again`` is none of the three.
        Exception: What ``body`` raises, as it is, when it is not run again.
    """
    k = _Keep

    def pause(seconds: nu.FloatArg) -> nu.Nu:
        if wake is UNSET:
            return nu.Delay(seconds)
        return nu.Timeout(seconds, wake, on_timeout=nu.Noop())

    def after_failure(error: nu.Ref) -> nu.Nu:
        no_more = nu.And(k.tries.is_(None).not_(), k.failed >= k.tries)
        ran = nustd.time.monotonic() - k.began
        return (
            k.failed.set(k.failed + 1)
            >> nu.IfDo(nu.Or(nu.Str(again) == "never", no_more), nu.Raise(error))
            >> nu.IfDo(ran > k.longest, k.wait.set(k.shortest))
            >> pause(k.wait)
            >> k.wait.set(nu.List.of(k.wait * 2, k.longest).iter().min())
        )

    fresh = k.failed.set(0) >> k.wait.set(k.shortest)
    after_good_end = nu.IfDo(
        nu.Str(again) == "always", fresh >> pause(k.shortest), k.going.set(False)
    )
    once = nu.TryCatch(body, catch=after_failure, else_=after_good_end)
    kept = fresh >> nu.WhileDo(k.going, k.began.set(nustd.time.monotonic()) >> once)
    given = {"tries": tries, "shortest": shortest, "longest": longest}
    return nu.let(_Keep, ensure_again(again) >> kept, going=True, **given)
