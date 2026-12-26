"""``pool``: a ``nustd.pool.pools.mp`` pool whose workers come up with the bindings given."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu

# What running a cell needs. A worker imports this module to read its bindings, so one that
# waits ready has loaded both before any work reaches it.
import nu.meta
import nuspace.run  # noqa: F401
from nu.lang import UNSET, Unset
from nustd.pool.interactions import quoted
from nustd.pool.pools import mp


if TYPE_CHECKING:
    from collections.abc import Sequence

    from nu.lang import NoneArg


__all__ = ["pool"]


def _held(bindings: nu.Bracket, **options: object) -> nu.With:
    """What a worker holds for its whole life: ``bindings``, and a pool of its own.

    That pool holds the same again, one level down, so what runs in a worker can
    send work on. It keeps no spares, so it starts nothing until then.
    """
    return nu.With(bindings, pool(bindings, **options))


def pool(
    bindings: nu.Bracket | nu.Nu,
    *,
    spares: nu.IntArg = 0,
    limit: nu.IntArg | NoneArg = None,
    name: nu.StrArg = "nuspace",
    grace: nu.FloatArg = 2.0,
    tags: Sequence[object] = (),
    body: nu.Nu | Unset = UNSET,
) -> nu.Bind:
    """Bind worker processes that hold ``bindings``, for a program to send work to by hand.

    ::

        stores = nu.With(kv.sqlite_navigator(path, tags=(Space,)), ...)
        nu.With(stores, pool(stores, spares=2), body=mp.teleport(work))

    A worker is another process: it has ``bindings`` and nothing else that is
    bound around the sender, no :class:`~nuspace.run.Here` and no
    :func:`~nuspace.run.rules` either. Values of the sender travel as arguments::

        mp.teleport(lambda cell: work(cell), cell=Here.cell)

    Each worker opens the bindings for itself, so a store has to be one that
    several processes can open, and a watch hears another process only through a
    store with ``_redis`` in its name. One that fails to open raises in who sends
    work, and the program there can go on.

    Args:
        bindings: The brackets to open in each worker, in one ``nu.With``: the
            same term the stores are opened with here. It is sent there, so it
            can't read what is bound here. A term that yields such a bracket is
            read here, when the pool opens.
        spares: How many workers wait ready, so work doesn't wait for one to start.
        limit: The most workers at once for work that is sent to no worker in
            particular. More of it waits. ``None`` for no limit. The pool in
            each worker has its own count.
        name: What the processes are called, as in ``ps``.
        grace: Seconds a worker gets to end, politely first, then killed.
        tags: Tells this pool from another: with ``tags=("gpu",)``, send work
            with ``mp.Pool("gpu").teleport(work)``, also from a worker.
        body: What runs with the pool. Left out inside ``nu.With``.
    """
    options = {"limit": limit, "name": name, "grace": grace}
    tags = tuple(tags)
    held = nu.Literal(factory=_held, bindings=quoted(bindings), tags=nu.Tuple.of(*tags), **options)
    return mp.pool(ctx=held, spares=spares, tags=tags, body=body, **options)
