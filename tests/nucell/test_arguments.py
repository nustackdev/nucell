"""What every op does with its arguments: in which forms they come, and when they are read."""

from __future__ import annotations

import pytest

import nu
import nustd.kv as kv
from nucell.cell import (
    Cell,
    add,
    attach,
    del_attribute,
    detach,
    edit,
    ops,
    set_attribute,
    set_content,
)
from nucell.errors import Missing, Refused
from nucell.store import ROOT, Store, init_store


#: A cell that is not there, so all that is read from it is NULL.
NOTHING = Cell.from_path("/nope")

#: Each op with all it can take. ``c`` is ``helper`` and ``s`` makes a text.
OPS = {
    "add": lambda c, ideas, team, s: add(ideas, s("new"), cls=["web"], attributes={"size": 1}),
    "add before": lambda c, ideas, team, s: add(team, s("new"), before=c),
    "attach": lambda c, ideas, team, s: attach(c, ideas, first=True),
    "attach after": lambda c, ideas, team, s: attach(c, ROOT, after=team),
    "detach": lambda c, ideas, team, s: detach(c),
    "edit": lambda c, ideas, team, s: edit(c, name=s("new"), cls=["web"]),
    "set_attribute": lambda c, ideas, team, s: set_attribute(c, s("size"), s("big")),
    "del_attribute": lambda c, ideas, team, s: del_attribute(c, s("icon")),
    "add with a spec": lambda c, ideas, team, s: add(
        c, s("new"), spec=s("x.spec"), version=s("1"), args=s("{'n': 1}")
    ),
    "set_content": lambda c, ideas, team, s: set_content(c, s("x.spec"), s("1"), s("{'n': 1}")),
    "append": lambda c, ideas, team, s: ops.append(ideas, c),
    "before": lambda c, ideas, team, s: ops.before(team, c, ideas),
    "replace_with": lambda c, ideas, team, s: ops.replace_with(ideas, c),
    "replace_children": lambda c, ideas, team, s: ops.replace_children(team, c),
    "wrap_all": lambda c, ideas, team, s: ops.wrap_all(c, ideas),
    "unwrap": lambda c, ideas, team, s: ops.unwrap(c),
    "set_name": lambda c, ideas, team, s: ops.set_name(c, s("new")),
    "add_class": lambda c, ideas, team, s: ops.add_class(c, s("web"), s("a")),
    "toggle_class": lambda c, ideas, team, s: ops.toggle_class(c, s("web")),
    "remove_attribute": lambda c, ideas, team, s: ops.remove_attribute(c, s("icon")),
}

CELL_FORMS = {
    "by id": lambda id, path: Cell.from_id(id),
    "by path": lambda id, path: Cell.from_path(path),
    "by steps": lambda id, path: Cell.from_id(ROOT).at(path[1:] or "."),
    "by a term": lambda id, path: Cell.from_id(nu.Str(id) + ""),
}


@pytest.fixture
async def helper(system, ids):
    await system.run(set_attribute(ids["helper"], "icon", "bot"))
    return ids["helper"]


def shape(stored):
    """The cells, the order and the contents in ``stored``, by name: ids differ from system to system."""
    cells, entries = stored["cells"], stored["entries"]
    called = {id: cell.get("name", id) for id, cell in cells.items()}
    return (
        {called[id]: cell for id, cell in cells.items()},
        {called[id]: [called[c] for c in entry["children"]] for id, entry in entries.items()},
        {called[id]: content for id, content in stored["content"].items()},
    )


# --- forms ---


async def after(open_store, op, given, text):
    """What an op leaves of a new system, with each cell as ``given`` makes it."""
    with open_store("memory") as system:
        await system.run(init_store())
        team = await system.made(add, ROOT, "team")
        ideas = await system.made(add, team, "ideas")
        helper = await system.made(add, team, "helper", attributes={"icon": "bot"})
        paths = {helper: "/team/helper", ideas: "/team/ideas", team: "/team"}
        cells = [given(id, path) for id, path in paths.items()]
        await system.run(op(*cells, text))
        return shape(await system.stored())


@pytest.mark.parametrize("form", CELL_FORMS)
@pytest.mark.parametrize("op", OPS)
async def test_cells_and_texts_can_be_terms(open_store, op, form):
    plain = await after(open_store, OPS[op], lambda id, path: id, str)
    terms = await after(open_store, OPS[op], CELL_FORMS[form], lambda text: nu.Str(text) + "")
    assert terms == plain


async def test_class_and_attributes_can_be_terms(system, helper):
    cls = nu.List.of("web", nu.Str("a-") + Cell.from_id(helper).name)
    attributes = nu.Dict.of(size=nu.Int(1) + 1, kind=Cell.from_id(helper).attributes["icon"])
    await system.run(edit(helper, cls=cls, attributes=attributes) >> add(ROOT, "x", cls=cls))
    assert await system.run(Cell.from_id(helper).cls) == ["web", "a-helper"]
    assert await system.run(Cell.from_id(helper).attributes) == {"size": 2, "kind": "bot"}
    assert await system.run(Cell.from_path("/x").cls) == ["web", "a-helper"]


async def test_a_cell_can_take_over_what_another_has(system, ids, helper):
    other = Cell.from_id(helper)
    await system.run(edit(helper, cls=["web"]))
    await system.run(edit(ids["team"], cls=other.cls, attributes=other.attributes))
    team = await system.run(kv.atomic(Store.cells[ids["team"]]))
    assert team == {"name": "team", "cls": ["web"], "attributes": {"icon": "bot"}}


async def test_class_and_attributes_can_be_refs_into_a_store(system, ids, helper):
    class Marks(nu.Shape):
        cls = kv.ListRef.slot(str)

    change = edit(ids["team"], cls=Marks.cls, attributes=Store.cells[helper].attributes)
    marked = kv.atomic(Marks.cls.set(["web", "a"])) >> change
    await system.run(nu.With(kv.memory_navigator(tags=(Marks,)), body=marked))
    assert await system.run(Cell.from_id(ids["team"]).cls) == ["web", "a"]
    assert await system.run(Cell.from_id(ids["team"]).attributes) == {"icon": "bot"}


async def test_a_stored_dict_is_read_before_anything_is_written(system, ids):
    """The names under ``team`` change with this edit. The attributes are what they were."""
    names = Store.indexes.by_name[ids["team"]].ids
    was = await system.run(kv.atomic(names))
    await system.run(edit(ids["ideas"], name="new", attributes=names))
    assert await system.run(Cell.from_id(ids["ideas"]).attributes) == was


@pytest.mark.parametrize("first", [True, False])
async def test_first_can_be_a_term(system, ids, first):
    await system.run(attach(ids["ideas"], ids["team"], first=nu.Int(1) == (1 if first else 2)))
    order = ["ideas", "helper"] if first else ["helper", "ideas"]
    assert list((await system.tree())["team"]) == order


# --- cells that are not there ---


CELL_ARGUMENTS = {
    "attach cell": lambda x: attach(x, ROOT),
    "attach parent": lambda x: attach(Cell.from_path("/team"), x),
    "attach before": lambda x: attach(Cell.from_path("/team"), ROOT, before=x),
    "attach after": lambda x: attach(Cell.from_path("/team"), ROOT, after=x),
    "detach": detach,
    "edit": lambda x: edit(x, name="x"),
    "edit nothing": edit,
    "set_attribute": lambda x: set_attribute(x, "x", 1),
    "del_attribute": lambda x: del_attribute(x, "x"),
    "set_content": lambda x: set_content(x, "x.spec", "1"),
    "add parent": lambda x: add(x, "x"),
    "add before": lambda x: add(ROOT, "x", before=x),
    "add after": lambda x: add(ROOT, "x", after=x),
    "append into": lambda x: ops.append(x),
    "append": lambda x: ops.append(ROOT, x),
    "after": lambda x: ops.after(x, Cell.from_path("/team")),
    "replace_with": lambda x: ops.replace_with(Cell.from_path("/team"), x),
    "wrap_all": lambda x: ops.wrap_all(x, Cell.from_path("/team")),
    "wrap_all parent": lambda x: ops.wrap_all(Cell.from_path("/team"), x),
    "unwrap": ops.unwrap,
    "set_name": lambda x: ops.set_name(x, "x"),
    "add_class": lambda x: ops.add_class(x, "x"),
    "remove_attribute": lambda x: ops.remove_attribute(x, "x"),
    "clone": lambda x: ops.clone(x, into=Store.cells[ROOT].attributes["copy"]),
}


@pytest.mark.parametrize("op", CELL_ARGUMENTS)
async def test_a_cell_that_is_not_there_is_missing(system, ids, op):
    for cell, said in (
        ("nope", "nope"),
        ("", ""),
        (None, "None"),
        (5, "5"),
        (Cell.from_id("nope"), "nope"),
        (Cell.from_id("nope"), "nope"),
        (Cell.from_path("/team/nope/deeper"), f"at /team/nope/deeper: no nope in {ids['team']}"),
        (Cell.from_id(ids["team"]).at("../nope"), r"at \.\./nope: no nope in root"),
        (Cell.from_id(ROOT).parent(), r"at \.\.: no \.\. in root"),
    ):
        await system.refused(CELL_ARGUMENTS[op](cell), Missing, f"^no cell {said}$")


# --- NULL ---


@pytest.mark.parametrize(
    ("what", "op"),
    [
        ("name", lambda cell: add(ROOT, NOTHING.name)),
        ("classes", lambda cell: add(ROOT, "x", cls=NOTHING.cls)),
        ("attributes", lambda cell: add(ROOT, "x", attributes=NOTHING.attributes)),
        ("first", lambda cell: add(ROOT, "x", first=NOTHING.name)),
        ("name", lambda cell: edit(cell, name=NOTHING.name)),
        ("classes", lambda cell: edit(cell, cls=NOTHING.cls)),
        ("attributes", lambda cell: edit(cell, attributes=NOTHING.attributes)),
        ("name", lambda cell: set_attribute(cell, NOTHING.name, 1)),
        ("value", lambda cell: set_attribute(cell, "size", NOTHING.name)),
        ("name", lambda cell: del_attribute(cell, NOTHING.name)),
        ("first", lambda cell: attach(cell, ROOT, first=NOTHING.name)),
        ("spec", lambda cell: set_content(cell, NOTHING.spec, "1")),
        ("version", lambda cell: set_content(cell, "x.spec", NOTHING.version)),
        ("args", lambda cell: set_content(cell, "x.spec", "1", NOTHING.args)),
        ("spec", lambda cell: add(ROOT, "x", spec=Cell.from_id(cell).spec, version="1")),
    ],
)
async def test_an_argument_that_reads_null_is_refused(system, helper, what, op):
    await system.refused(op(helper), Refused, f"^{what} is missing: ")


# --- read once, and first ---


async def test_an_argument_is_read_once(system, ids):
    read = []

    @nu.host
    def Noted(value):  # noqa: N802
        read.append(value)
        return value

    team, helper = ids["team"], ids["helper"]
    for op, args in (
        (add, {"parent": team, "name": "x", "cls": ["web"], "attributes": {"a": 1}, "first": True}),
        (add, {"parent": team, "name": "y", "before": helper}),
        (attach, {"cell": helper, "parent": ROOT, "after": team}),
        (edit, {"cell": helper, "name": "z", "cls": ["web"], "attributes": {"a": 1}}),
        (set_attribute, {"cell": helper, "name": "size", "value": 1}),
        (del_attribute, {"cell": helper, "name": "size"}),
        (detach, {"cell": helper}),
        (set_content, {"cell": helper, "spec": "x.spec", "version": "1", "args": "{}"}),
        (ops.append, (team, helper)),
        (ops.after, (team, helper)),
        (ops.replace_children, (helper, ids["ideas"])),
        (ops.wrap_all, (helper, ids["ideas"])),
        (ops.unwrap, (helper,)),
        (ops.toggle_class, (helper, "web", True)),
        (ops.add_class, (helper, "a", "b")),
        (add, {"parent": team, "name": "w", "spec": "x.spec", "version": "1", "args": "{}"}),
    ):
        read.clear()
        if isinstance(args, dict):
            await system.run(op(**{name: Noted(value) for name, value in args.items()}))
            args = args.values()
        else:
            await system.run(op(*map(Noted, args)))
        assert sorted(map(repr, read)) == sorted(map(repr, args))


async def test_add_reads_the_system_as_it_was(system):
    count = nu.str(Store.cells.len())
    await system.run(add(ROOT, nu.Str("after-") + count, attributes=nu.Dict.of(cells=count)))
    assert await system.tree() == {"after-1": {}}
    assert await system.run(Cell.from_path("/after-1").attributes) == {"cells": "1"}


async def test_edit_reads_the_system_as_it_was(system, ids):
    team = Cell.from_path("/team")
    was = nu.Dict.of(was=team.name, path=team.path())
    await system.run(edit(team, name=team.name + "-2", cls=nu.List.of(team.name), attributes=was))
    assert await system.run(kv.atomic(Store.cells[ids["team"]])) == {
        "name": "team-2",
        "cls": ["team"],
        "attributes": {"was": "team", "path": "/team"},
    }


async def test_attach_reads_the_system_as_it_was(system, ids):
    ideas = Cell.from_path("/team/ideas")
    await system.run(attach(ideas, ideas.parent(), after=ideas.siblings().first()))
    assert await system.tree() == {"team": {"helper": {}, "ideas": {}}}
    await system.run(attach(ideas, ideas.parent().parent(), before=ideas.parent()))
    assert await system.tree() == {"ideas": {}, "team": {"helper": {}}}


async def test_a_term_can_be_run_many_times(system):
    op = add(ROOT, nu.Str("n") + nu.str(Store.cells.len()))
    for _ in range(3):
        await system.run(op)
    assert await system.tree() == {"n1": {}, "n2": {}, "n3": {}}
