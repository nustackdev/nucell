"""What can be done to cells. Every op is a term with its own commit.

- :mod:`.new`: ``make``, ``add`` and ``clone`` give a new cell.
- :mod:`.entry`: where a cell is. ``append``, ``before`` and the like, and ``detach``.
- :mod:`.around`: ``wrap_all`` and ``unwrap``, one parent around many.
- :mod:`.cell`: a cell itself, its name, its attributes and its class.
- :mod:`.facts`: the writes of these three, each with its index.
- :mod:`.content`: ``set_content`` gives a cell its Spec, version and args.
- :mod:`.checks`: what they share.

An op checks and writes in one commit. Several inside another ``atomic`` are
one commit too. A refused one raises one of :mod:`nucell.errors` and nothing
is written. Names are checked on how an op ends, so one cell can take the
name another gives up.

Cells are given by id or as a :class:`~nucell.cell.Cell`, and where an op
takes many, also as a stream or a list. Arguments are read once, before
anything is written. One that reads NULL is refused.

All but ``make`` and ``add`` are what the methods of a ``Cell`` call. What each
does in full, and what it raises, is said there.
"""

from .around import unwrap, wrap_all
from .cell import (
    add_class,
    remove_attribute,
    remove_class,
    set_attribute,
    set_attributes,
    set_class,
    set_name,
    toggle_class,
)
from .content import set_content
from .entry import (
    after,
    append,
    before,
    detach,
    prepend,
    replace_children,
    replace_with,
)
from .new import add, clone, make


__all__ = [
    "add",
    "add_class",
    "after",
    "append",
    "before",
    "clone",
    "detach",
    "make",
    "prepend",
    "remove_attribute",
    "remove_class",
    "replace_children",
    "replace_with",
    "set_attribute",
    "set_attributes",
    "set_class",
    "set_content",
    "set_name",
    "toggle_class",
    "unwrap",
    "wrap_all",
]
