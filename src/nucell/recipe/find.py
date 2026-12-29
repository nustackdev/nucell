"""Finding a Recipe by its id, and listing all there are.

A package names its Recipes as it does its Specs, see :mod:`nucell.utils.packages`::

    [project.entry-points."nucell.recipes"]
    nuverse = "nuverse.specs:RECIPES"
"""

from __future__ import annotations

import warnings

from nucell.utils.packages import find_listed, listed, packages_in

from .recipe import Recipe


__all__ = ["GROUP", "find_recipe", "list_recipes"]


#: The entry point group packages list their Recipes under.
GROUP = "nucell.recipes"


def find_recipe(id: str) -> Recipe:
    """The Recipe with this id. Loads its package, and no other, the first time.

    Raises:
        Missing: No such package, or it has no such Recipe.
        Exists: Two Recipes have the id.
        Refused: The package lists something else than Recipes.
        Exception: Whatever the package raises when it is imported.
    """
    return find_listed(GROUP, Recipe, id)


def list_recipes() -> dict[str, Recipe]:
    """All Recipes by their id. Loads every package that has some.

    By package, and in the order each lists its own. A package whose Recipes
    can't be found is left out with a warning, so it hides no other.
    """
    recipes: dict[str, Recipe] = {}
    for package in packages_in(GROUP):
        try:
            ids = [f"{package}.{recipe.name}" for recipe, _ in listed(GROUP, Recipe, package)]
            recipes |= {id: find_recipe(id) for id in ids}
        except (Exception, SystemExit) as error:
            msg = f"left out the Recipes of {package}: {type(error).__name__}: {error}"
            warnings.warn(msg, RuntimeWarning, stacklevel=2)
    return recipes
