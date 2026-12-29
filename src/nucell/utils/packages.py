"""What installed packages list for nucell, their Specs and their Recipes, found by id.

A package lists what it has of one kind in a tuple, and names it as an entry
point in the group of that kind::

    [project.entry-points."nucell.specs"]
    nuverse = "nuverse.specs:SPECS"

The name of the entry point is the package in ``nuverse.agentic.simple``. It
has no dot. So every process with the same environment finds the same.

Installed is what Python takes for it: a directory on ``sys.path`` with a
``<any>-0.dist-info/entry_points.txt`` in it. An editable install makes one, and
one written by hand does for a package under development.
"""

from __future__ import annotations

import functools
from importlib.metadata import entry_points
from typing import TYPE_CHECKING, Protocol, TypeVar

from nucell.errors import Exists, Missing, Refused
from nucell.lang import is_spec_id


if TYPE_CHECKING:
    from importlib.metadata import EntryPoint


__all__ = ["find_listed", "listed", "packages_in"]


class _Named(Protocol):
    @property
    def name(self) -> str: ...


Listed = TypeVar("Listed", bound=_Named)


def packages_in(group: str) -> list[str]:
    """The packages that list something in ``group``, by name. Loads none."""
    return sorted({point.name for point in entry_points(group=group)})


def _load(point: EntryPoint, kind: type[Listed]) -> tuple[Listed, ...]:
    """What ``point`` lists, all of it of this kind."""
    held = point.load()
    if not (isinstance(held, tuple) and all(isinstance(one, kind) for one in held)):
        msg = f"{point.value} is not a tuple of {kind.__name__}s"
        raise Refused(msg)
    return held


@functools.cache
def listed(group: str, kind: type[Listed], package: str) -> tuple[tuple[Listed, str], ...]:
    """What ``package`` lists in ``group``, each with where. Kept once all of it has loaded."""
    points = entry_points(group=group, name=package)
    if not points:
        msg = f"no package {package} with {kind.__name__}s is installed"
        raise Missing(msg)
    return tuple((one, point.value) for point in points for one in _load(point, kind))


def find_listed(group: str, kind: type[Listed], id: str) -> Listed:
    """The one of this kind with this id, ``<package>.<name>``. Loads its package, and no other, the first time.

    Raises:
        Missing: No such package, or it lists no such one.
        Exists: Two have the id.
        Refused: The package lists something of another kind.
        Exception: Whatever the package raises when it is imported.
    """
    if not is_spec_id(id):
        msg = f"{id!r} is not the id of a {kind.__name__}, <package>.<name>"
        raise Missing(msg)
    package, _, name = id.partition(".")
    found = [(one, where) for one, where in listed(group, kind, package) if one.name == name]
    if not found:
        msg = f"the package {package} has no {kind.__name__} {name}"
        raise Missing(msg)
    if len(found) > 1:
        both = " and ".join(f"{one} in {where}" for one, where in found)
        msg = f"more than one {kind.__name__} is called {id}: {both}"
        raise Exists(msg)
    return found[0][0]
