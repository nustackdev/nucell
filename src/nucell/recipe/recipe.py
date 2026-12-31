"""``Recipe``: a named function from args to a program that adds cells."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from nucell.lang import is_spec_name


if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    import nu


__all__ = ["Recipe"]


@dataclass(frozen=True)
class Recipe:
    """What adds one or more cells and sets up all they need.

    ::

        def note(title):
            def made(id):
                titled = make("note", attributes=nu.Dict.of(title=title), into=id)
                return nu.let(lambda _: nu.List.of(id), _=titled)

            return nu.let(made, id="")

        RECIPES = (Recipe("note", "A note with this title.", note),)

    A package lists its Recipes as an entry point, see :mod:`nucell.recipe.find`.
    The id of a Recipe is ``<package>.<name>``.

    The program yields the ids of the cells it added, as a list. One whose cells
    can go anywhere leaves them tops, with all they need set up, and whoever uses
    it puts them in place in one commit. So what fails on the way leaves nothing
    in the tree. One with a place of its own adds there what is missing, so it
    can run on every start.

    It has no version, as nothing keeps the id of a Recipe.

    Args:
        name: Slugs with dots between them, as for a :class:`~nucell.spec.Spec`.
            Its own in the package.
        about: What it adds, in one line, for whoever picks one from a list.
        body: A function that returns a Nu term. All args are given by name.
        attributes: What an app wants to know of it, such as an icon: names to a
            str, int, float or bool. Nothing here reads them.
        tags: Words to tell Recipes apart by, any you like: to group them, to pick
            what shows where. They are of the Recipe and not of the cells it adds.
            Nothing here reads them.

    Raises:
        ValueError: ``name`` or ``about`` is not such a text.
        TypeError: ``body`` can't be called, or ``tags`` is not a tuple of strings.
    """

    name: str
    about: str
    body: Callable[..., nu.Nu]
    attributes: Mapping[str, object] = field(default_factory=dict)
    tags: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not is_spec_name(self.name):
            msg = f"the name of a Recipe is slugs with dots between them, not {self.name!r}"
            raise ValueError(msg)
        if not (isinstance(self.about, str) and len(self.about.splitlines()) == 1):
            msg = f"what the Recipe {self.name} is about is one line, not {self.about!r}"
            raise ValueError(msg)
        if not callable(self.body):
            msg = f"the body of the Recipe {self.name} is a function, not {self.body!r}"
            raise TypeError(msg)
        # A lone string would do as a tuple of its letters.
        if not (isinstance(self.tags, tuple) and all(isinstance(tag, str) for tag in self.tags)):
            msg = f"the tags of the Recipe {self.name} are a tuple of strings, not {self.tags!r}"
            raise TypeError(msg)
