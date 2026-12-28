"""A cell itself: its name, its class and its attributes, of one cell or of many."""

from __future__ import annotations

import enum
import math

import pytest

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, del_attribute, detach, edit, make, ops, set_attribute
from nucell.errors import Exists, Missing, Refused
from nucell.store import ROOT, Store


class Size(enum.IntEnum):
    BIG = 1


class Text(str):
    """A str, but not the type."""


async def held(system, cell):
    return await system.run(kv.atomic(Store.cells[cell]))


@pytest.fixture
async def cell(system, ids):
    """``helper``, with everything set."""
    await system.run(edit(ids["helper"], cls=["web"], attributes={"icon": "bot", "size": 1}))
    return ids["helper"]


# --- edit ---


@pytest.mark.parametrize(
    "slots",
    [
        {},
        {"cls": ["board", "web"]},
        {"cls": []},
        {"attributes": {"title": "Notes v1.2"}},
        {"attributes": {}},
        {"cls": ["a"], "attributes": {"b": 1}},
    ],
)
async def test_edit_sets_what_is_given_and_leaves_the_rest(system, cell, slots):
    stored = await system.stored()
    await system.run(edit(cell, **slots))
    stored["cells"][cell] |= slots
    assert await system.stored() == stored


async def test_a_class_is_kept_as_it_is_given(system, cell):
    await system.run(edit(cell, cls=("web", "a", "web")))
    assert (await held(system, cell))["cls"] == ["web", "a", "web"]


async def test_a_list_changed_after_the_edit_does_not_change_the_cell(system, cell):
    cls, attributes = ["web"], {"icon": "bot"}
    await system.run(edit(cell, cls=cls, attributes=attributes))
    cls.append("not a slug")
    attributes["class"] = None
    assert await held(system, cell) == {
        "name": "helper",
        "cls": ["web"],
        "attributes": {"icon": "bot"},
    }


@pytest.mark.parametrize(
    ("slots", "reason"),
    [
        ({"name": ""}, "^the name '' is not a slug$"),
        ({"name": "a b"}, "^the name 'a b' is not a slug$"),
        ({"name": ".."}, "is not a slug$"),
        ({"name": "a/b"}, "is not a slug$"),
        ({"name": "a\n"}, "is not a slug$"),
        ({"name": "\u00e9"}, "is not a slug$"),
        ({"name": 5}, "^the name 5 is not a slug$"),
        ({"cls": "web"}, "^the class 'web' is not a list of slugs$"),
        ({"cls": None}, "^the class None is not a list of slugs$"),
        ({"cls": {"web": 1}}, "is not a list of slugs$"),
        ({"cls": ["web", "a.b"]}, r"^the class \['web', 'a.b'\] is not a list of slugs$"),
        ({"cls": [1]}, "is not a list of slugs$"),
        ({"attributes": None}, "^the attributes None are not a dict$"),
        ({"attributes": ["icon"]}, r"^the attributes \['icon'\] are not a dict$"),
        (
            {"attributes": {"a b": 1}},
            "^the attribute 'a b' is not a slug, or is called id, name, class$",
        ),
        ({"attributes": {1: 1}}, "^the attribute 1 is not a slug"),
        ({"attributes": {"ok": 1, "id": 1}}, "^the attribute 'id' is not a slug, or is called id"),
        ({"attributes": {"name": 1}}, "^the attribute 'name' is not a slug, or is called id"),
        ({"attributes": {"class": 1}}, "^the attribute 'class' is not a slug, or is called id"),
    ],
)
async def test_edit_refuses_what_is_no_slug(system, cell, slots, reason):
    await system.refused(edit(cell, **slots), Refused, reason)


async def test_a_refused_part_of_an_edit_takes_the_others_with_it(system, cell):
    good = {"name": "new", "cls": ["new"], "attributes": {"new": 1}}
    for bad in ({"name": "a b"}, {"cls": ["a b"]}, {"attributes": {"a b": 1}}):
        await system.refused(edit(cell, **good | bad), Refused)


# --- names ---


async def test_a_rename_changes_the_name_and_no_entry(system, ids, cell):
    stored, team = await system.stored(), ids["team"]
    await system.run(edit(cell, name="aide"))
    stored["cells"][cell]["name"] = "aide"
    names = stored["indexes"]["by_name"][team]["ids"]
    names["aide"] = names.pop("helper")
    assert await system.stored() == stored
    assert await system.tree() == {"team": {"ideas": {}, "aide": {}}}


async def test_a_name_given_up_can_be_taken(system, ids):
    await system.run(edit(ids["ideas"], name="old") >> edit(ids["helper"], name="ideas"))
    assert await system.tree() == {"team": {"old": {}, "ideas": {}}}


async def test_the_name_of_a_sibling_is_refused(system, ids):
    reason = f"^the name ideas is taken in {ids['team']}$"
    await system.refused(edit(ids["helper"], name="ideas"), Exists, reason)


async def test_a_cell_may_be_given_the_name_it_has(system, cell):
    stored = await system.stored()
    await system.run(edit(cell, name="helper"))
    assert await system.stored() == stored


async def test_detached_cells_can_share_a_name(system, ids):
    one, two = await system.made(make), await system.made(make)
    await system.run(edit(one, name="team") >> edit(two, name="team"))
    cells = (await system.stored())["cells"]
    assert cells[one]["name"] == cells[two]["name"] == cells[ids["team"]]["name"] == "team"


async def test_a_cell_with_a_parent_can_not_lose_its_name(system, ids):
    team, ideas = ids["team"], ids["ideas"]
    await system.refused(
        edit(team, name=None), Refused, f"^cell {team} has a parent and needs a name$"
    )
    await system.run(detach(team))
    await system.refused(edit(ideas, name=None), Refused, "has a parent and needs a name$")


async def test_root_and_a_detached_cell_can_lose_their_names(system, ids):
    await system.run(edit(ROOT, name="home") >> detach(ids["team"]))
    for id in (ROOT, ids["team"]):
        await system.run(edit(id, name=None))
        assert await held(system, id) == {"cls": [], "attributes": {}}
        await system.run(edit(id, name=None) >> edit(id, name="back"))
        assert (await held(system, id))["name"] == "back"


# --- attributes ---


@pytest.mark.parametrize(
    "value",
    ["bot", "", "Notes v1.2", "a\n\u00e9 \x00", 0, -1, 10**100, 1.5, -0.0, math.inf, True, False],
    ids=repr,
)
async def test_an_attribute_keeps_its_value_and_its_type(system, ids, value):
    await system.run(
        set_attribute(ids["ideas"], "size", value)
        >> edit(ids["helper"], attributes={"size": value})
        >> add(ROOT, "x", attributes={"size": value})
    )
    for cell in (Cell.from_id(ids["ideas"]), Cell.from_id(ids["helper"]), Cell.from_path("/x")):
        kept = (await system.run(cell.attributes))["size"]
        assert (type(kept), repr(kept)) == (type(value), repr(value))


@pytest.mark.parametrize(
    "value",
    [None, [1], {"w": 1}, (1,), {1}, b"x", 1j, Size.BIG, Text("x"), print],
    ids=lambda value: type(value).__name__,
)
async def test_an_attribute_of_another_type_is_refused(system, cell, value):
    kind = type(value).__name__
    for change in (
        set_attribute(cell, "size", value),
        edit(cell, attributes={"ok": 1, "size": value}),
        add(ROOT, "x", attributes={"size": value}),
    ):
        reason = f"^the attribute size is of type {kind}, not a str, int, float or bool$"
        await system.refused(change, Refused, reason)


async def test_set_attribute_adds_or_replaces_one(system, cell):
    stored = await system.stored()
    await system.run(set_attribute(cell, "size", "big") >> set_attribute(cell, "done", True))
    stored["cells"][cell]["attributes"] = {"icon": "bot", "size": "big", "done": True}
    assert await system.stored() == stored


async def test_del_attribute_removes_one(system, cell):
    stored = await system.stored()
    await system.run(del_attribute(cell, "icon"))
    stored["cells"][cell]["attributes"] = {"size": 1}
    assert await system.stored() == stored


async def test_del_attribute_leaves_a_cell_without_it_as_it_is(system, cell):
    stored = await system.stored()
    await system.run(del_attribute(cell, "nope"))
    assert await system.stored() == stored


@pytest.mark.parametrize("name", ["id", "name", "class", "a b", "", 3, None])
async def test_a_name_no_attribute_can_have_is_refused(system, cell, name):
    reason = f"^the attribute {name!r} is not a slug, or is called id, name, class$"
    for change in (set_attribute(cell, name, 1), del_attribute(cell, name)):
        await system.refused(change, Refused, reason)


async def test_root_is_edited_like_any_other(system):
    await system.run(edit(ROOT, name="home", cls=["web"]) >> set_attribute(ROOT, "icon", "bot"))
    root = {"name": "home", "cls": ["web"], "attributes": {"icon": "bot"}}
    assert await held(system, ROOT) == root


# --- the class, name by name ---


@pytest.mark.parametrize(
    ("was", "change", "now"),
    [
        (["web"], lambda c: c.add_class("a", "b"), ["web", "a", "b"]),
        (["web"], lambda c: c.add_class("a", "web", "a"), ["web", "a"]),
        (["b", "a", "b"], lambda c: c.add_class("a"), ["b", "a", "b"]),
        ([], lambda c: c.add_class("a"), ["a"]),
        (["web"], lambda c: c.add_class(), ["web"]),
        (["a", "web", "a"], lambda c: c.remove_class("a", "b"), ["web"]),
        (["a", "b"], lambda c: c.remove_class("b", "a"), []),
        (["a"], lambda c: c.remove_class("b"), ["a"]),
        (["a"], lambda c: c.toggle_class("b"), ["a", "b"]),
        (["a", "b", "a"], lambda c: c.toggle_class("a"), ["b"]),
        (["a"], lambda c: c.toggle_class("a", on=True), ["a"]),
        (["a"], lambda c: c.toggle_class("b", on=True), ["a", "b"]),
        (["a"], lambda c: c.toggle_class("a", on=False), []),
        (["a"], lambda c: c.toggle_class("b", on=nu.Int(1) == 2), ["a"]),
        (["a"], lambda c: c.toggle_class("b") >> c.toggle_class("b"), ["a"]),
    ],
)
async def test_the_class_is_changed_name_by_name(system, cell, was, change, now):
    await system.run(Cell.from_id(cell).set_class(was))
    stored = await system.stored()
    await system.run(change(Cell.from_id(cell)))
    stored["cells"][cell]["cls"] = now
    assert await system.stored() == stored


async def test_a_name_that_is_no_slug_is_refused_whatever_the_class_is(system, ids, cell):
    for id in (cell, ids["ideas"]):
        for name in ("a b", "", 5, None, Cell.from_path("/nope").name):
            c = Cell.from_id(id)
            for change in (c.add_class("a", name), c.remove_class(name), c.toggle_class(name)):
                await system.refused(change, Refused, "is not a list of slugs$")


# --- many ---


async def test_a_change_goes_to_every_cell(system, ids, cell):
    team = Cell.from_id(ids["team"])
    both = team.children()
    await system.run(
        ops.set_attribute(both, "n", 1)
        >> ops.remove_attribute(both, "icon")
        >> ops.toggle_class(both, "web")
        >> ops.add_class([ids["ideas"], cell], "x")
        >> ops.remove_class(both, "none")
    )
    assert await held(system, ids["ideas"]) == {
        "name": "ideas",
        "cls": ["web", "x"],
        "attributes": {"n": 1},
    }
    assert await held(system, cell) == {
        "name": "helper",
        "cls": ["x"],
        "attributes": {"n": 1, "size": 1},
    }


async def test_a_change_of_many_is_all_or_none(system, ids):
    for cells in ([ids["ideas"], "nope"], [ids["ideas"], None]):
        await system.refused(ops.add_class(cells, "x"), Missing)
        await system.refused(ops.set_attribute(cells, "x", 1), Missing)
