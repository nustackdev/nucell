"""Worker processes that hold the same bindings as the process that opens them.

Bind ``pool`` inside what the workers share. A program sends work there with the
verbs of ``nustd.pool.pools.mp``, in reach here as ``mp``::

    stores = nu.With(kv.sqlite_navigator(path, tags=(Space,)), ...)
    nu.With(stores, pool(stores, spares=2), body=program)

    mp.teleport(work)       # wait for what it yields
    mp.dispatch(work)       # start it, and get a handle for mp.status, mp.stop, ...

- :mod:`.workers`: ``pool``, the provider.
"""

from nustd.pool.pools import mp

from .workers import pool


__all__ = ["mp", "pool"]
