"""Recipes: what one is, how it is found and listed, and what using it does."""

from __future__ import annotations

import itertools
from textwrap import dedent

import pytest

import nu
from nucell.cell import Cell
from nucell.errors import Missing, Refused
from nucell.recipe import Recipe, find_recipe, list_recipes, use


@pytest.fixture
def package(tmp_path, monkeypatch):
    """Makes a package from the source of its module and returns its name, a new one each time."""
    monkeypatch.syspath_prepend(tmp_path)
    numbers = itertools.count()

    def package(source):
        name = f"recipes_{tmp_path.name}_{next(numbers)}".replace("-", "_")
        head = "import nu\nfrom nucell.cell import make\nfrom nucell.recipe import Recipe\n"
        (tmp_path / f"{name}.py").write_text(head + dedent(source))
        info = tmp_path / f"{name}-0.dist-info"
        info.mkdir()
        (info / "entry_points.txt").write_text(f"[nucell.recipes]\n{name} = {name}:RECIPES\n")
        return name

    return package


NOTES = """
    def note(title, cls=()):
        def made(id):
            titled = make("note", attributes=nu.Dict.of(title=title), cls=cls, into=id)
            return nu.let(lambda _: nu.List.of(id), _=titled)

        return nu.let(made, id="")

    RECIPES = (
        Recipe("note", "A note with this title.", note, {"icon": "pen"}, tags=("page", "my own")),
        Recipe("a.fails", "It never works.", lambda: nu.raise_(KeyError, "x")),
    )
"""


@pytest.mark.parametrize(
    ("given", "error", "reason"),
    [
        (("a b", "About.", print), ValueError, "^the name of a Recipe is slugs with dots"),
        (("x", "", print), ValueError, "^what the Recipe x is about is one line"),
        (("x", "One.\nTwo.", print), ValueError, "^what the Recipe x is about is one line"),
        (("x", "About.", nu.Noop()), TypeError, "^the body of the Recipe x is a function"),
        (("x", "About.", print, {}, "page"), TypeError, "^the tags of the Recipe x are a tuple"),
        (("x", "About.", print, {}, (1,)), TypeError, "^the tags of the Recipe x are a tuple"),
    ],
)
def test_what_is_no_recipe_is_refused(given, error, reason):
    with pytest.raises(error, match=reason):
        Recipe(*given)


def test_a_recipe_is_found_by_its_id_and_says_what_it_is(package):
    name = package(NOTES)
    recipe = find_recipe(f"{name}.note")
    assert (recipe.about, recipe.attributes) == ("A note with this title.", {"icon": "pen"})
    assert recipe.tags == ("page", "my own")
    assert find_recipe(f"{name}.a.fails").tags == ()
    with pytest.raises(Missing, match=r"has no Recipe nope$"):
        find_recipe(f"{name}.nope")
    with pytest.raises(Missing, match=r"^no package nope with Recipes is installed$"):
        find_recipe("nope.note")
    with pytest.raises(Refused, match=r":RECIPES is not a tuple of Recipes$"):
        find_recipe(f"{package('RECIPES = 5')}.x")


def test_all_are_listed_in_order_without_the_packages_that_do_not_load(package):
    good, broken, twice, last = (
        package(NOTES),
        package("RECIPES = ("),
        package('RECIPES = (Recipe("x", "X.", print), Recipe("x", "X.", print))'),
        package(NOTES),
    )
    with pytest.warns(RuntimeWarning) as warned:
        listed = [id for id in list_recipes() if id.startswith(good[:-1])]
    assert listed == [f"{good}.note", f"{good}.a.fails", f"{last}.note", f"{last}.a.fails"]
    said = [str(one.message) for one in warned]
    assert any(broken in text and "SyntaxError" in text for text in said)
    assert any(twice in text and "more than one Recipe" in text for text in said)


def test_using_one_adds_its_cells_and_yields_their_ids(package, cells):
    # The id and the args may come from anywhere, as from an event.
    asked = nu.Dict({"recipe": f"{package(NOTES)}.note", "title": "hi"})
    (id,) = cells.run_sync(use(asked["recipe"], title=asked["title"], cls=["a"]))
    note = Cell.from_id(id)
    assert cells.run_sync(note.name) == "note"
    assert cells.run_sync(note.cls) == ["a"]
    assert cells.run_sync(note.attributes) == {"title": "hi"}
    assert cells.run_sync(note.parent().is_null())


def test_what_goes_wrong_is_raised_as_it_is(package, cells):
    name = package(NOTES)
    for id, error in (("nope", Missing), ("a.fails", KeyError), ("note", TypeError)):
        with pytest.raises(error):
            cells.run_sync(use(f"{name}.{id}"))
