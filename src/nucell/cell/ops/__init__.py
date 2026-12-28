"""What can be done to cells. Every op is a term with its own commit.

- :mod:`.cell`: ``make``, and a cell itself, its name, its attributes and its class.
- :mod:`.entry`: ``attach`` and ``detach`` change where it is.
- :mod:`.content`: ``set_content`` gives a cell its Spec, version and args.
- :mod:`.add`: a new cell, set up and attached.
- :mod:`.checks`: what they share.

An op checks and writes in one commit. Several inside another ``atomic`` are
one commit too. A refused one raises one of :mod:`nucell.errors` and nothing
is written.

Cells are given by id or as a :class:`~nucell.cell.Cell`, and where an op
takes many, also as a stream or a list. Arguments are read once, before
anything is written. One that reads NULL is refused.
"""

from .add import add
from .cell import (
    add_class,
    del_attribute,
    edit,
    make,
    remove_attribute,
    remove_class,
    set_attribute,
    set_attributes,
    set_class,
    set_name,
    toggle_class,
)
from .content import set_content
from .entry import attach, detach


__all__ = [
    "add",
    "add_class",
    "attach",
    "del_attribute",
    "detach",
    "edit",
    "make",
    "remove_attribute",
    "remove_class",
    "set_attribute",
    "set_attributes",
    "set_class",
    "set_content",
    "set_name",
    "toggle_class",
]
