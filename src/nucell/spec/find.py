"""Finding a Spec by its id, in the packages that are installed.

A package lists its Specs in a tuple and names it as an entry point, see
:mod:`nucell.utils.packages`::

    [project.entry-points."nucell.specs"]
    nuverse = "nuverse.specs:SPECS"
"""

from __future__ import annotations

from nucell.utils.packages import find_listed

from .spec import Spec


__all__ = ["GROUP", "find_spec"]


#: The entry point group packages list their Specs under.
GROUP = "nucell.specs"


def find_spec(id: str) -> Spec:
    """The Spec with this id. Loads its package, and no other, the first time.

    Raises:
        Missing: No such package, or it has no such Spec.
        Exists: Two Specs have the id.
        Refused: The package lists something else than Specs.
        Exception: Whatever the package raises when it is imported.
    """
    return find_listed(GROUP, Spec, id)
