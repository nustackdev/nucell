"""``make`` and ``add``: new cells."""

from __future__ import annotations

import pytest

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, attach, edit, make
from nucell.errors import Exists, Refused
from nucell.store import ROOT, Store


async def names(system, cell):
    """The names of the children of ``cell``, in order."""
    return await system.run(
        Cell.from_id(cell).children().map(lambda id: Cell.from_id(id).name).to_list()
    )


async def test_make_gives_a_detached_cell_with_nothing_on_it(system, ids):
    tree, stored = await system.tree(), await system.stored()
    id = await system.made(make)
    stored["cells"][id] = {"cls": [], "attributes": {}}
    stored["entries"][id] = {"children": []}
    stored["indexes"]["by_name"][id] = {"ids": {}}
    stored["indexes"]["detached"][id] = True
    assert await system.stored() == stored
    assert await system.tree() == tree


async def test_a_cell_is_made_detached_then_named_and_attached(system):
    id = await system.made(make)
    await system.refused(attach(id, ROOT), Refused, f"^cell {id} has no name$")
    await system.run(edit(id, name="draft") >> attach(id, ROOT))
    assert await system.tree() == {"draft": {}}


async def test_add_writes_a_cell_and_an_entry_and_nothing_else(system, ids):
    stored, team = await system.stored(), ids["team"]
    id = await system.made(add, team, "notes", cls=["web", "board"], attributes={"icon": "bot"})
    cell = {"name": "notes", "cls": ["web", "board"], "attributes": {"icon": "bot"}}
    stored["cells"][id] = cell
    stored["entries"][id] = {"children": []}
    stored["entries"][team]["children"].append(id)
    stored["indexes"]["parents"][id] = team
    stored["indexes"]["by_name"][id] = {"ids": {}}
    stored["indexes"]["by_name"][team]["ids"]["notes"] = id
    assert await system.stored() == stored


async def test_add_with_a_name_alone_gives_no_class_and_no_attributes(system):
    id = await system.made(add, ROOT, "team")
    cell = await system.run(kv.atomic(Store.cells[id]))
    assert cell == {"name": "team", "cls": [], "attributes": {}}


async def test_add_is_make_edit_and_attach_in_one(system, ids):
    slots = {"name": "x", "cls": ["web"], "attributes": {"size": 1}}
    by_hand = await system.made(make)
    await system.run(edit(by_hand, **slots) >> attach(by_hand, ids["team"], first=True))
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
    assert stored["indexes"]["parents"] == {id: loose}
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


async def test_add_refuses_a_sibling_from_elsewhere(system, ids):
    reason = f"^{ids['ideas']} is not another child of root$"
    for side in ("before", "after"):
        await system.refused(add(ROOT, "x", **{side: ids["ideas"]}), Refused, reason)


async def test_add_refuses_what_edit_refuses(system):
    await system.refused(add(ROOT, "a b"), Refused, "^the name 'a b' is not a slug$")
    await system.refused(add(ROOT, None), Refused, "^the name None is not a slug$")
    await system.refused(add(ROOT, "x", cls="web"), Refused, "is not a list of slugs$")
    await system.refused(
        add(ROOT, "x", attributes={"id": 1}), Refused, "^the attribute 'id' is not"
    )


# --- into ---


async def test_into_holds_the_new_id_for_what_comes_next(system):
    def team(new: nu.Ref):
        return add(ROOT, "team", into=new) >> add(new, "ideas") >> edit(new, cls=["web"])

    for term in (nu.let(team, new=""), kv.atomic(nu.let(team, new="") >> edit(ROOT, name="home"))):
        await system.run(term >> edit(Cell.from_path("/team"), name="done"))
        done = Cell.from_path("/done")
        assert await names(system, done) == ["ideas"]
        assert await system.run(done.cls) == ["web"]
        await system.run(edit(done, name=nu.Str("old-") + done.id))


async def test_into_can_be_a_place_in_the_system(system, ids):
    team = ids["team"]
    await system.run(add(ROOT, "new", into=Store.cells[team].attributes["made"]))
    new = await system.run(Cell.from_path("/new"))
    assert await system.run(Cell.from_id(team).attributes) == {"made": new}
