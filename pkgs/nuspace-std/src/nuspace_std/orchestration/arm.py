"""``arm``: one child, for whoever runs many."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nuspace.run import Here, run

from .asks import ask_about
from .keep import keep


if TYPE_CHECKING:
    from collections.abc import Mapping


__all__ = ["arm"]


def arm(child: nu.Ref, *, kept: Mapping[str, object], failed: nu.Nu, over: nu.Nu) -> nu.Nu:
    """Keep ``child``, and stop or restart it when that is asked.

    It never ends by itself: a child that is down can still be restarted.

    Args:
        child: The id of the child.
        kept: What :func:`~.keep.keep` takes.
        failed: Runs when ``keep`` gives up, in place of the error.
        over: Runs when the child is down, whatever the reason.
    """
    ask = ask_about(child, Here.run)
    forget = nu.IfDo(kv.atomic(ask.exists()), kv.atomic(ask.erase()))
    program = nu.TryCatch(keep(run(child), **kept), catch=failed)

    def turn(asked: nu.Ref) -> nu.Nu:
        return nu.IfDo(nu.Tuple(asked)[0] != "stop", program) >> over

    # Each ask is another value, so it ends the turn and begins the next.
    last = kv.atomic(ask.fallback(("", 0)))
    turns = nu.ReconcileLatest(last, kv.atomic(ask.on_change()), turn)
    # What was asked before this arm began is not for it.
    return forget >> nu.TryCatch(turns, finally_=forget)
