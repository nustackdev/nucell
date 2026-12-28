"""Worker processes that hold the same bindings as the process that opens them.

Bind ``pool`` inside what the workers share. A program sends work there with the
verbs of ``nustd.pool.pools.mp``, in reach here as ``mp``::

    stores = nu.With(kv.sqlite_navigator(path, tags=(Store,)), ...)
    nu.With(stores, pool(stores, spares=2), body=program)

    mp.teleport(work)       # wait for what it yields
    mp.dispatch(work)       # start it, and get a handle for mp.status, mp.stop, ...

To have a whole cell run there, make it a rule::

    rules([
        (lambda cell: cell.cls.contains("mp-proc"), in_process),
        (lambda cell: cell.cls.contains("gpu"), in_pool("gpu")),
    ], body=program)

- :mod:`.workers`: ``pool``, the provider.
- :mod:`.in_process`: ``in_process`` and ``in_pool``, the transforms.
"""

from nustd.pool.pools import mp

from .in_process import in_pool, in_process
from .workers import pool


__all__ = ["in_pool", "in_process", "mp", "pool"]
