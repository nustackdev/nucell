"""``use``: runs a Recipe."""

from __future__ import annotations

import nu

from .find import find_recipe


__all__ = ["use"]


@nu.host
def _Built(recipe: str, args: dict[str, object]) -> nu.Nu:  # noqa: N802
    """The program of ``recipe``. Here, and not when the term is built, so the id can be read from anywhere."""
    return find_recipe(recipe).body(**args)


def use(recipe: nu.StrArg, /, **args: object) -> nu.List[str]:
    """Add the cells of a Recipe, and yield their ids.

    ::

        nu.let(lambda ids: kv.atomic(page.append(ids)), ids=use("notes.note", text="hi"))

    It runs each time it is read, so hold the ids in a ``nu.let``. The cells are
    tops, unless the Recipe has a place of its own for them.

    Args:
        recipe: The id of the Recipe.
        **args: What its body takes, each a value or a term.

    Raises:
        Missing: No such Recipe.
        Exception: What the package, the body or its program raises.
    """
    # Not ``Dict.of``, as one of them may be called ``cls``.
    given = nu.dict(nu.List.of(*(nu.Tuple.of(*arg) for arg in args.items())))
    return nu.List(nu.mrun(_Built(recipe, given)))
