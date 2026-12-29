"""Look into a nucell store in the browser.

::

    python -m nucell_explorer system.db

Or beside what runs on the store already, in the same process:

.. code-block:: python

    import nustd.ui as ui
    from nucell_explorer import explorer

    nu.ParallelAsync(ui.serve(explorer()), run_all(...))

- ``explorer``: the program of a tab, for whatever store ``Store`` is bound to.

It only reads. What it reads at a time is bounded, however big the store is.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _version

from .app import explorer


try:
    __version__ = _version("nucell-explorer")
except PackageNotFoundError:
    __version__ = "0.0.0+dev"
del _version, PackageNotFoundError


__all__ = ["explorer"]
