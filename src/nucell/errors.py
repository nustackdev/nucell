"""What is raised when something is refused. One type per reason, all a :class:`NucellError`."""

from __future__ import annotations


__all__ = ["Exists", "Missing", "NucellError", "Refused", "Unbuildable"]


class NucellError(Exception):
    """Base of every error here. Catch it to handle them all alike."""


class Missing(NucellError):  # noqa: N818 -- named by the reason
    """No such cell, Spec or run."""


class Exists(NucellError):  # noqa: N818 -- named by the reason
    """The name or id is taken."""


class Refused(NucellError):  # noqa: N818 -- named by the reason
    """Not allowed: root, a cycle, no name, not a slug, a value that is not there, another format."""


class Unbuildable(NucellError):  # noqa: N818 -- named by the reason
    """A cell has no program: no content, or content that gives none."""
