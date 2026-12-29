"""Recipes: programs that add cells, ready to use.

- :mod:`.recipe`: the ``Recipe`` itself.
- :mod:`.find`: from an id to the Recipe, and all there are, in the installed packages.
- :mod:`.use`: runs one.

Nothing here knows of a system, only the programs of the Recipes do.
"""

from .find import GROUP, find_recipe, list_recipes
from .recipe import Recipe
from .use import use


__all__ = ["GROUP", "Recipe", "find_recipe", "list_recipes", "use"]
