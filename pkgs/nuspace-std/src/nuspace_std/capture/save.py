"""``save``: what a capture caught goes to the store."""

from __future__ import annotations

import nu
import nustd.kv as kv
from nuspace.run import Here
from nustd.capture import OutputRef

from .refs import printed


__all__ = ["save"]


def save(run: nu.StrArg = Here.run, *, final: nu.BoolArg = False) -> nu.Nu:
    """Save what the ``capture`` around it caught since the last time, as printed by ``run``.

    ::

        capture(CAP, body=nu.TryCatch(work, finally_=save(final=True)))

    What is caught is not shown any more. To save while the program goes, put
    this beside it in a loop as well. It writes ``Printed``, so with no store
    bound under that it raises, and in a ``finally_`` that error replaces the
    one of the program.

    Args:
        run: The run, by id or as a :class:`~nuspace.run.Run`. It is not looked
            up. Left out, the one that is going.
        final: Take a last line that has no end yet too.
    """

    def written(lines: nu.Ref, done: nu.Ref) -> nu.Nu:
        # Set after the commit, not in it: a commit that is lost is run again, and can wait again.
        commit = kv.atomic(printed(run).extend(lines)) >> done.set(True)
        # Writing waits for its turn, and a cancel can end the wait. The lines are only here
        # by then, so try once more.
        return nu.IfDo(lines, nu.TryCatch(commit, finally_=nu.IfDo(nu.Not(done), commit)))

    return nu.let(written, lines=OutputRef().take(final=final), done=False)
