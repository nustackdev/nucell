"""``make``, ``add`` and ``clone``: new cells."""

from __future__ import annotations

import pytest

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, make
from nucell.errors import Exists, Missing, Refused
from nucell.store import ROOT, Store


async def names(system, cell):
    """The names of the children of ``cell``, in order."""
    return await system.run(Cell.from_id(cell).children().map(lambda c: c.name).to_list())


async def test_make_gives_a_detached_cell_with_nothing_on_it(system, ids):
    tree, stored = await system.tree(), await system.stored()
    id = await system.made(make)
    stored["cells"][id] = {"cls": [], "attributes": {}}
    stored["cell_children"][id] = {"ids": []}
    stored["indexes"]["child"][id] = {"ids": {}}
    stored["indexes"]["detached"][id] = True
    assert await system.stored() == stored
    assert await system.tree() == tree


async def test_make_takes_all_a_cell_can_have(system):
    slots = {"cls": ["web"], "attributes": {"size": 1}, "spec": "x.a", "version": "1", "args": "{}"}
    made = await system.made(make, "x", **slots)
    added = await system.made(add, ROOT, "x", **slots)
    stored = await system.stored()
    assert stored["cells"][made] == stored["cells"][added]
    assert stored["cells"][made]["name"] == "x"
    assert stored["cell_content"][made] == stored["cell_content"][added]
    assert set(stored["indexes"]["detached"]) == {made}
    with pytest.raises(TypeError, match=r"^a content is a spec and a version"):
        make(spec="x.a")
    await system.refused(make("a b"), Refused, "^the name 'a b' is not a slug$")
    await system.refused(make(name=Cell.from_path("/nope").name), Refused, "^name is missing")


async def test_a_cell_is_made_detached_then_named_and_placed(system):
    id = await system.made(make)
    await system.refused(Cell.from_id(ROOT).append(id), Refused, f"^cell {id} has no name$")
    await system.run(Cell.from_id(id).set_name("draft") >> Cell.from_id(ROOT).append(id))
    assert await system.tree() == {"draft": {}}


async def test_add_writes_a_cell_and_an_entry_and_nothing_else(system, ids):
    stored, team = await system.stored(), ids["team"]
    id = await system.made(add, team, "notes", cls=["web", "board"], attributes={"icon": "bot"})
    cell = {"name": "notes", "cls": ["web", "board"], "attributes": {"icon": "bot"}}
    stored["cells"][id] = cell
    stored["cell_children"][id] = {"ids": []}
    stored["cell_children"][team]["ids"].append(id)
    stored["indexes"]["parent"][id] = team
    stored["indexes"]["child"][id] = {"ids": {}}
    stored["indexes"]["child"][team]["ids"]["notes"] = id
    assert await system.stored() == stored


async def test_add_with_a_name_alone_gives_no_class_and_no_attributes(system):
    id = await system.made(add, ROOT, "team")
    cell = await system.run(kv.atomic(Store.cells[id]))
    assert cell == {"name": "team", "cls": [], "attributes": {}}


async def test_add_is_make_and_a_place_in_one(system, ids):
    slots = {"name": "x", "cls": ["web"], "attributes": {"size": 1}}
    by_hand = await system.made(make, **slots)
    await system.run(Cell.from_id(ids["team"]).prepend(by_hand))
    at_once = await system.made(add, ids["ideas"], first=True, **slots)
    cells = (await system.stored())["cells"]
    assert cells[by_hand] == cells[at_once]


async def test_cells_under_different_parents_can_have_the_same_name(system, ids):
    await system.run(add(ids["ideas"], "team") >> add(ids["helper"], "team"))
    assert await system.tree() == {"team": {"ideas": {"team": {}}, "helper": {"team": {}}}}


async def test_a_new_cell_can_go_under_a_detached_one(system):
    loose = await system.made(make)
    id = await system.made(add, loose, "x")
    stored = await system.stored()
    assert stored["indexes"]["parent"] == {id: loose}
    assert set(stored["indexes"]["detached"]) == {loose}
    assert await system.tree() == {}


@pytest.mark.parametrize(
    ("place", "order"),
    [
        ({}, ["ideas", "helper", "new"]),
        ({"first": True}, ["new", "ideas", "helper"]),
        ({"first": False}, ["ideas", "helper", "new"]),
        ({"before": "ideas"}, ["new", "ideas", "helper"]),
        ({"before": "helper"}, ["ideas", "new", "helper"]),
        ({"after": "ideas"}, ["ideas", "new", "helper"]),
        ({"after": "helper"}, ["ideas", "helper", "new"]),
    ],
)
async def test_add_puts_the_cell_last_or_where_it_is_told(system, ids, place, order):
    where = {side: ids.get(cell, cell) for side, cell in place.items()}
    await system.run(add(ids["team"], "new", **where))
    assert await names(system, ids["team"]) == order


async def test_add_refuses_a_taken_name(system, ids):
    reason = f"^the name ideas is taken in {ids['team']}$"
    await system.refused(add(ids["team"], "ideas"), Exists, reason)


@pytest.mark.parametrize("side", ["before", "after"])
async def test_add_refuses_a_place_next_to_what_is_no_child_of_the_parent(system, ids, side):
    for cell in (ids["ideas"], ROOT, await system.made(make)):
        reason = f"^{cell} is not a child of root$"
        await system.refused(add(ROOT, "x", **{side: cell}), Refused, reason)


@pytest.mark.parametrize(
    "place",
    [
        {"first": True, "before": "c"},
        {"first": False, "after": "c"},
        {"before": "c", "after": "c"},
        {"first": True, "before": "c", "after": "c"},
    ],
)
def test_more_than_one_place_is_an_error_at_build(place):
    with pytest.raises(TypeError, match=f"^a cell has one place, not both {' and '.join(place)}$"):
        add("a", "b", **place)


async def test_add_refuses_what_is_no_slug(system):
    await system.refused(add(ROOT, "a b"), Refused, "^the name 'a b' is not a slug$")
    await system.refused(add(ROOT, None), Refused, "^the name None is not a slug$")
    await system.refused(add(ROOT, "x", cls="web"), Refused, "is not a list of slugs$")
    await system.refused(
        add(ROOT, "x", attributes={"id": 1}), Refused, "^the attribute 'id' is not"
    )


# --- into ---


async def test_into_holds_the_new_id_for_what_comes_next(system):
    def team(new: nu.Ref):
        cell = Cell.from_id(new)
        return add(ROOT, "team", into=new) >> add(cell, "ideas") >> cell.add_class("web")

    home = Cell.from_id(ROOT).set_name("home")
    for term in (nu.let(team, new=""), kv.atomic(nu.let(team, new="") >> home)):
        await system.run(term >> Cell.from_path("/team").set_name("done"))
        done = Cell.from_path("/done")
        assert await names(system, done) == ["ideas"]
        assert await system.run(done.cls) == ["web"]
        await system.run(done.set_name(nu.Str("old-") + done.id))


async def test_into_can_be_a_place_in_the_system(system, ids):
    team = ids["team"]
    await system.run(add(ROOT, "new", into=Store.cells[team].attributes["made"]))
    new = await system.run(Cell.from_path("/new"))
    assert await system.run(Cell.from_id(team).attributes) == {"made": new}


# --- clone ---


CONTENT = {"spec": "x.a", "version": "1", "args": "args = {}"}


async def test_a_copy_has_what_the_cell_has_and_an_id_of_its_own(system, ids):
    team = Cell.from_id(ids["team"])
    await system.run(team.set_class(["web", "web"]) >> team.set_attribute("size", 1))
    await system.run(team.set_content(**CONTENT))
    stored = await system.stored()
    copy = await system.made(team.clone)
    stored["cells"][copy] = {"name": "team", "cls": ["web", "web"], "attributes": {"size": 1}}
    stored["cell_children"][copy] = {"ids": []}
    stored["cell_content"][copy] = CONTENT
    stored["indexes"]["child"][copy] = {"ids": {}}
    stored["indexes"]["by_spec"]["x.a"]["ids"][copy] = True
    stored["indexes"]["detached"][copy] = True
    assert await system.stored() == stored
    await system.run(Cell.from_id(copy).set_attribute("size", 2) >> team.add_class("new"))
    cells = (await system.stored())["cells"]
    assert cells[ids["team"]]["attributes"] == {"size": 1}
    assert cells[copy]["cls"] == ["web", "web"]


async def test_a_copy_of_a_subtree_is_all_new_cells_in_the_same_order(system, ids):
    await system.run(add(ids["ideas"], "deep", **CONTENT) >> add(ids["team"], "a", first=True))
    old = set((await system.stored())["cells"])
    copy = await system.made(Cell.from_id(ids["team"]).clone, subtree=True, name="twin")
    await system.run(Cell.from_id(ROOT).append(copy))
    tree = await system.tree()
    assert tree["twin"] == tree["team"] == {"a": {}, "ideas": {"deep": {}}, "helper": {}}
    assert [list(tree[name]) for name in ("twin", "team")] == [["a", "ideas", "helper"]] * 2
    stored = await system.stored()
    assert len(stored["cells"]) == len(old) + 5
    assert len(stored["indexes"]["by_spec"]["x.a"]["ids"]) == 2


async def test_root_and_a_cell_with_no_name_can_be_copied(system, ids):
    copy = await system.made(Cell.from_id(ROOT).clone, subtree=nu.Int(1) == 1)
    stored = await system.stored()
    assert "name" not in stored["cells"][copy]
    assert len(stored["cell_children"][copy]["ids"]) == 1
    await system.refused(Cell.from_id(ROOT).append(copy), Refused, "has no name$")
    await system.run(Cell.from_id(copy).set_name("home"))


async def test_a_copy_can_be_refused(system, ids):
    into = Store.cells[ids["team"]].attributes["x"]
    await system.refused(Cell.from_id("nope").clone(into=into), Missing, "^no cell nope$")
    await system.refused(Cell.from_id(ids["team"]).clone(into=into, name="a b"), Refused, "slug$")
