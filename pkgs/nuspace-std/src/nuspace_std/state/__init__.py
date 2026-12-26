"""What cells keep, in a store of its own beside the space.

Bind any ``nustd.kv`` navigator under the tag ``State``, then use it in the
program of a cell::

    kv.sqlite_navigator(path, tags=(State,))

    count = state(Counter).value
    kv.atomic(count.set(count.fallback(0) + 1))

- :mod:`.shapes`: the root shape, ``State``, which is the tag.
- :mod:`.refs`: ``state``, what one cell keeps, as a shape of yours.
- :mod:`.clear`: ``clear``, which erases it.
"""

from .clear import clear
from .refs import state
from .shapes import State


__all__ = ["State", "clear", "state"]
