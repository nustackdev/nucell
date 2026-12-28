"""A forest in the store, whatever it is of.

What has no parent is a top. A top with all below it is a tree, and all trees
together are the forest. Cells are one, and Runs are another. What is the same for
both is here, and says nothing of either.

- :mod:`.walk`: from one to the ones around it, given the rows to read. And the ones an
  index lists.
- :mod:`.one`: ``One``, the base of a term for a single one.
- :mod:`.many`: ``Many``, the base of a term for any number of them.

A subclass of ``One`` says its ``_rows`` and its ``_many``, one of ``Many`` its ``_one``.
"""

from .many import Many
from .one import One
from .walk import Rows


__all__ = ["Many", "One", "Rows"]
