"""A forest in the store, whatever it is of.

What has no parent is a top. A top with all below it is a tree, and all trees
together are the forest. Cells are one, and Runs are another, so what is the same for
both is here, and says nothing of either.

- :mod:`.walk`: from one to the ones around it, given the rows to read.
"""

from .walk import Rows


__all__ = ["Rows"]
