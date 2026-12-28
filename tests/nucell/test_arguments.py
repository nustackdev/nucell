"""What every op does with its arguments: in which forms they come, and when they are read."""

from __future__ import annotations

import pytest

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, ops
from nucell.errors import Missing, Refused
from nucell.store import ROOT, Store, init_store


#: A cell that is not there, so all that is read from it is NULL.
NOTHING = Cell.from_path("/nope")

#: Each op with all it can take. ``c`` is ``helper`` and ``s`` makes a text.
OPS = {
    "add": lambda c, ideas, team, s: add(ideas, s("new"), cls=["web"], attributes={"size": 1}),
    "add before": lambda c, ideas, team, s: add(team, s("new"), before=c),
    "prepend": lambda c, ideas, team, s: ops.prepend(ideas, c),
    "after": lambda c, ideas, team, s: ops.after(team, c),
    "detach": lambda c, ideas, team, s: ops.detach(c),
    "set_attribute": lambda c, ideas, team, s: ops.set_attribute(c, s("size"), s("big")),
    "add with a spec": lambda c, ideas, team, s: add(
        c, s("new"), spec=s("x.spec"), version=s("1"), args=s("{'n': 1}")
    ),
    "set_content": lambda c, ideas, team, s: ops.set_content(c, s("x.spec"), s("1"), s("{'n': 1}")),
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
    "by steps": lambda id, path: Cell.from_id(ROOT) / path[1:],
    "by a term": lambda id, path: Cell.from_id(nu.Str(id) + ""),
}


@pytest.fixture
async def helper(system, ids):
    await system.run(ops.set_attribute(ids["helper"], "icon", "bot"))
    return ids["helper"]


def shape(stored):
    """The cells, the order and the contents in ``stored``, by name: ids differ from system to system."""
    cells, children = stored["cells"], stored["cell_children"]
    called = {id: cell.get("name", id) for id, cell in cells.items()}
    return (
        {called[id]: cell for id, cell in cells.items()},
        {called[id]: [called[c] for c in row["ids"]] for id, row in children.items()},
        {called[id]: content for id, content in stored["cell_content"].items()},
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
    cell = Cell.from_id(helper)
    cls = nu.List.of("web", nu.Str("a-") + cell.name)
    attributes = nu.Dict.of(size=nu.Int(1) + 1, kind=cell.attributes["icon"])
    marked = cell.set_class(cls) >> cell.set_attributes(attributes)
    await system.run(marked >> add(ROOT, "x", cls=cls))
    assert await system.run(cell.cls) == ["web", "a-helper"]
    assert await system.run(cell.attributes) == {"size": 2, "kind": "bot"}
    assert await system.run(Cell.from_path("/x").cls) == ["web", "a-helper"]


async def test_a_cell_can_take_over_what_another_has(system, ids, helper):
    other, team = Cell.from_id(helper), Cell.from_id(ids["team"])
    await system.run(other.set_class(["web"]))
    await system.run(team.set_class(other.cls) >> team.set_attributes(other.attributes))
    assert await system.run(kv.atomic(Store.cells[ids["team"]])) == {
        "name": "team",
        "cls": ["web"],
        "attributes": {"icon": "bot"},
    }


async def test_class_and_attributes_can_be_refs_into_a_store(system, ids, helper):
    class Marks(nu.Shape):
        cls = kv.ListRef.slot(str)

    team = Cell.from_id(ids["team"])
    held = Store.cells[helper].attributes
    change = team.set_class(Marks.cls) >> team.set_attributes(held)
    marked = kv.atomic(Marks.cls.set(["web", "a"])) >> change
    await system.run(nu.With(kv.memory_navigator(tags=(Marks,)), body=marked))
    assert await system.run(team.cls) == ["web", "a"]
    assert await system.run(team.attributes) == {"icon": "bot"}


async def test_a_stored_dict_is_read_before_anything_is_written(system, ids):
    """The attributes are erased and written again. They are read before that."""
    ideas = Cell.from_id(ids["ideas"])
    await system.run(ideas.set_attributes({"a": 1, "b": "x"}))
    await system.run(ideas.set_attributes(Store.cells[ids["ideas"]].attributes))
    assert await system.run(ideas.attributes) == {"a": 1, "b": "x"}


@pytest.mark.parametrize("first", [True, False])
async def test_first_can_be_a_term(system, ids, first):
    await system.run(add(ids["team"], "new", first=nu.Int(1) == (1 if first else 2)))
    order = ["new", "ideas", "helper"] if first else ["ideas", "helper", "new"]
    assert list((await system.tree())["team"]) == order


# --- cells that are not there ---


CELL_ARGUMENTS = {
    "detach": ops.detach,
    "set_attribute": lambda x: ops.set_attribute(x, "x", 1),
    "set_content": lambda x: ops.set_content(x, "x.spec", "1"),
    "add parent": lambda x: add(x, "x"),
    "add before": lambda x: add(ROOT, "x", before=x),
    "add after": lambda x: add(ROOT, "x", after=x),
    "append into": lambda x: ops.append(x),
    "append": lambda x: ops.append(ROOT, x),
    "before": lambda x: ops.before(Cell.from_path("/team"), x),
    "after": lambda x: ops.after(x, Cell.from_path("/team")),
    "replace_with": lambda x: ops.replace_with(Cell.from_path("/team"), x),
    "wrap_all": lambda x: ops.wrap_all(x, Cell.from_path("/team")),
    "wrap_all parent": lambda x: ops.wrap_all(Cell.from_path("/team"), x),
    "unwrap": ops.unwrap,
    "set_name": lambda x: ops.set_name(x, "x"),
    "set_class": lambda x: ops.set_class(x, []),
    "set_attributes": lambda x: ops.set_attributes(x, {}),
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
        (Cell.from_path("/team/nope/deeper"), f"at /team/nope/deeper: no nope in {ids['team']}"),
        (Cell.from_id(ids["team"]) / "../nope", r"at \.\./nope: no nope in root"),
        (Cell.from_id(ROOT).parent(), "above root, which has no parent"),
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
        ("name", lambda cell: ops.set_name(cell, NOTHING.name)),
        ("classes", lambda cell: ops.set_class(cell, NOTHING.cls)),
        ("attributes", lambda cell: ops.set_attributes(cell, NOTHING.attributes)),
        ("name", lambda cell: ops.set_attribute(cell, NOTHING.name, 1)),
        ("value", lambda cell: ops.set_attribute(cell, "size", NOTHING.name)),
        ("name", lambda cell: ops.remove_attribute(cell, NOTHING.name)),
        ("on", lambda cell: ops.toggle_class(cell, "x", NOTHING.name)),
        ("spec", lambda cell: ops.set_content(cell, NOTHING.spec, "1")),
        ("version", lambda cell: ops.set_content(cell, "x.spec", NOTHING.version)),
        ("args", lambda cell: ops.set_content(cell, "x.spec", "1", NOTHING.args)),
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
        (ops.set_name, (helper, "z")),
        (ops.set_class, (helper, ["web"])),
        (ops.set_attributes, (helper, {"a": 1})),
        (ops.set_attribute, {"cell": helper, "name": "size", "value": 1}),
        (ops.remove_attribute, {"cell": helper, "name": "size"}),
        (ops.detach, {"cell": helper}),
        (ops.set_content, {"cell": helper, "spec": "x.spec", "version": "1", "args": "{}"}),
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


async def test_a_name_can_be_made_of_the_one_there_is(system, ids):
    team = Cell.from_path("/team")
    await system.run(team.set_name(team.name + "-2"))
    assert await system.run(Cell.from_id(ids["team"]).path()) == "/team-2"


async def test_placing_reads_the_system_as_it_was(system, ids):
    ideas = Cell.from_path("/team/ideas")
    await system.run(ideas.siblings().first().after(ideas))
    assert await system.tree() == {"team": {"helper": {}, "ideas": {}}}
    await system.run(ideas.parent().before(ideas))
    assert await system.tree() == {"ideas": {}, "team": {"helper": {}}}


async def test_a_term_can_be_run_many_times(system):
    op = add(ROOT, nu.Str("n") + nu.str(Store.cells.len()))
    for _ in range(3):
        await system.run(op)
    assert await system.tree() == {"n1": {}, "n2": {}, "n3": {}}
