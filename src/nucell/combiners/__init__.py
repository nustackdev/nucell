"""Combiners: ready ways to find cells from one, for the common cases.

They are functions on top of a :class:`~nucell.cell.Cell`, with nothing of their
own. When none fits, a walk and a ``filter`` do the same::

    team.descendants().filter(lambda c: c.name == "notes")

- :mod:`.by_class`: the ones with some words in their class.
- :mod:`.by_attribute`: the ones with an attribute, or with a value of it.

What is called ``descendants_`` finds all inside a cell, ``children_`` the ones
directly inside, and ``ancestors_`` the ones above it. The cell itself is never
among them. Each gives :class:`~nucell.cell.Cells`, in the order of the walk,
and reads as it is pulled, all in one state of the store. For the whole store
there are the lookups of ``Cells``, like ``Cells.by_class``.

Nothing else in ``nucell`` uses them.
"""

from .by_attribute import (
    ANY,
    ancestors_by_attribute,
    children_by_attribute,
    descendants_by_attribute,
)
from .by_class import ancestors_by_class, children_by_class, descendants_by_class


__all__ = [
    "ANY",
    "ancestors_by_attribute",
    "ancestors_by_class",
    "children_by_attribute",
    "children_by_class",
    "descendants_by_attribute",
    "descendants_by_class",
]
