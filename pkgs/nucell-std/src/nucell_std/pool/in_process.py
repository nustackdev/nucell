"""``in_process`` and ``in_pool``: a program runs in a worker."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

import nu
from nucell.run import Here, Rules, RulesRef
from nustd.pool.pools import mp


if TYPE_CHECKING:
    from nu.lang import Arg


__all__ = ["in_pool", "in_process"]


#: The pool with no tag.
_POOL = mp.Pool()


def in_process(program: nu.Nu, pool: mp.Pool = _POOL) -> nu.Nu:
    """``program``, run in a worker instead of here.

    It yields and raises what it would here. :class:`~nucell.run.Here` and the
    :func:`~nucell.run.rules` in force go along, so a cell that it runs has the
    right parent and the same rules. Else it has what the worker holds. Being a
    term in and a term out, it fits a rule as it is::

        rules([(lambda cell: cell.cls.contains("mp-proc"), in_process)], body=...)

    The Run stays on this side, so a worker that dies is a failed Run. A cancel
    is passed on to the worker and not waited for: the program may still be
    ending there when its Run has ended, and one that blocks goes on to its end.

    Args:
        program: What to run. It is built here, and sent.
        pool: The pool. Left out, the one with no tag.
    """

    def there(run: nu.Ref, cell: nu.Ref, path: nu.Ref, around: nu.Ref) -> nu.Nu:
        here = nu.let(Here, program, run=run, cell=cell, path=path)
        return nu.Bind(Rules, kwargs={"given": [], "around": around}, body=here)

    around = nu.Fallback(RulesRef(), None)
    return pool.teleport(there, run=Here.run, cell=Here.cell, path=Here.path, around=around)


def in_pool(tag: Arg[object]) -> nu.Transform:
    """The same for the pool with this tag.

    ::

        rules([(lambda cell: cell.cls.contains("gpu"), in_pool("gpu"))], body=...)
    """
    return partial(in_process, pool=mp.Pool(tag))
