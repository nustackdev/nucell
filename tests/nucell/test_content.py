"""``set_content``, ``add`` with a Spec, and what a cell says of its content."""

from __future__ import annotations

import pytest

import nu
from nucell.cell import Cell, add, make
from nucell.errors import Refused
from nucell.store import ROOT


#: No package ``x`` is installed anywhere.
CONTENT = {"spec": "x.agentic.simple", "version": "0.1.0", "args": "{'n': 1}"}


async def content(system, cell):
    """What ``cell`` says it holds."""
    cell = Cell.from_id(cell)
    values = nu.Tuple.of(*(v.fallback(None) for v in (cell.spec, cell.version, cell.args)))
    return await system.run(values)


async def users(system, spec):
    """The cells listed under ``spec``."""
    return set((await system.stored())["indexes"]["by_spec"].get(spec, {"ids": {}})["ids"])


# --- set_content ---


async def test_set_content_writes_the_content_and_the_index_and_nothing_else(system, ids):
    stored, cell = await system.stored(), ids["ideas"]
    await system.run(Cell.from_id(cell).set_content(**CONTENT))
    stored["cell_content"][cell] = CONTENT
    stored["indexes"]["by_spec"][CONTENT["spec"]] = {"ids": {cell: True}}
    assert await system.stored() == stored
    assert await content(system, cell) == tuple(CONTENT.values())


@pytest.mark.parametrize("args", ["", "# \u00e9\nn = 1\n\n{'n': n}\n\n", "not ( Python", "1 / 0"])
async def test_args_are_kept_as_they_are_written_and_not_run(system, ids, args):
    await system.run(Cell.from_id(ids["ideas"]).set_content("x.a", "1", args))
    assert await content(system, ids["ideas"]) == ("x.a", "1", args)


async def test_no_args_are_an_empty_text(system, ids):
    await system.run(
        Cell.from_id(ids["ideas"]).set_content("x.a", "1")
        >> add(ROOT, "x", spec="x.a", version="1")
    )
    for cell in (ids["ideas"], Cell.from_path("/x")):
        assert await content(system, cell) == ("x.a", "1", "")


async def test_the_version_is_the_one_it_was_given(system, ids):
    """``testing.echo`` is installed, in another version."""
    await system.run(Cell.from_id(ids["ideas"]).set_content("testing.echo", "0.0.1"))
    assert await content(system, ids["ideas"]) == ("testing.echo", "0.0.1", "")


async def test_another_spec_takes_the_place_of_the_first(system, ids):
    ideas, helper = ids["ideas"], ids["helper"]
    await system.run(
        Cell.from_id(ideas).set_content("x.a", "1", "{}")
        >> Cell.from_id(helper).set_content("x.a", "1")
    )
    assert await users(system, "x.a") == {ideas, helper}
    await system.run(Cell.from_id(ideas).set_content("x.b", "2"))
    assert await content(system, ideas) == ("x.b", "2", "")
    assert await users(system, "x.a") == {helper}
    assert await users(system, "x.b") == {ideas}


async def test_the_same_spec_again_replaces_version_and_args(system, ids):
    ideas = ids["ideas"]
    await system.run(
        Cell.from_id(ideas).set_content("x.a", "1", "{}")
        >> Cell.from_id(ideas).set_content("x.a", "2")
    )
    assert await content(system, ideas) == ("x.a", "2", "")
    assert await users(system, "x.a") == {ideas}


def test_the_same_spec_again_leaves_the_index_alone(traced):
    traced.trace(Cell.from_id(ROOT).set_content("x.a", "1"))
    traced.trace(Cell.from_id(ROOT).set_content("x.a", "2", "{}"))
    assert {key[0] for key in traced.written} == {"cell_content"}


async def test_root_and_a_detached_cell_can_have_content(system, ids):
    loose = await system.made(make)
    await system.run(
        Cell.from_id(ROOT).set_content("x.a", "1") >> Cell.from_id(loose).set_content("x.a", "1")
    )
    assert await users(system, "x.a") == {ROOT, loose}


async def test_content_stays_when_the_cell_changes(system, ids):
    ideas = ids["ideas"]
    cell = Cell.from_id(ideas)
    await system.run(cell.set_content("x.a", "1") >> cell.set_name("x") >> cell.add_class("web"))
    await system.run(cell.detach())
    assert await content(system, ideas) == ("x.a", "1", "")


async def test_a_cell_can_take_over_the_content_of_another(system, ids):
    helper = Cell.from_path("/team/helper")
    held = {"spec": helper.spec, "version": helper.version, "args": helper.args}
    await system.run(helper.set_content(**CONTENT))
    await system.run(Cell.from_id(ids["ideas"]).set_content(**held) >> add(helper, "x", **held))
    for cell in (ids["ideas"], Cell.from_path("/team/helper/x")):
        assert await content(system, cell) == tuple(CONTENT.values())


# --- refused ---


@pytest.mark.parametrize(
    ("wrong", "reason"),
    [
        ({"spec": "echo"}, "^'echo' is not the id of a Spec, <package>.<name>$"),
        ({"spec": ""}, "^'' is not the id of a Spec"),
        ({"spec": "x."}, "is not the id of a Spec"),
        ({"spec": ".a"}, "is not the id of a Spec"),
        ({"spec": "x..a"}, "is not the id of a Spec"),
        ({"spec": "x.a b"}, "is not the id of a Spec"),
        ({"spec": None}, "^None is not the id of a Spec"),
        ({"spec": 1.5}, "^1.5 is not the id of a Spec"),
        ({"version": ""}, "^the version '' is not a text, or is empty$"),
        ({"version": None}, "^the version None is not a text"),
        ({"version": 1}, "^the version 1 is not a text"),
        ({"args": None}, "^the args are of type NoneType, not a text$"),
        ({"args": {"n": 1}}, "^the args are of type dict, not a text$"),
        ({"args": b"{}"}, "^the args are of type bytes, not a text$"),
    ],
)
async def test_what_has_the_wrong_form_is_refused(system, ids, wrong, reason):
    await system.run(Cell.from_id(ids["ideas"]).set_content("x.a", "1"))
    values = CONTENT | wrong
    for change in (
        Cell.from_id(ids["ideas"]).set_content(**values),
        Cell.from_id(ids["helper"]).set_content(**values),
        add(ROOT, "new", **values),
    ):
        await system.refused(change, Refused, reason)


# --- add ---


async def test_add_with_a_spec_is_add_and_set_content_in_one(system, ids):
    at_once = await system.made(add, ids["ideas"], "x", cls=["web"], first=True, **CONTENT)
    by_hand = await system.made(add, ids["helper"], "x", cls=["web"], first=True)
    await system.run(Cell.from_id(by_hand).set_content(**CONTENT))
    stored = await system.stored()
    assert stored["cells"][at_once] == stored["cells"][by_hand]
    assert stored["cell_content"] == {at_once: CONTENT, by_hand: CONTENT}


@pytest.mark.parametrize(
    "given", [["spec"], ["version"], ["args"], ["spec", "args"], ["version", "args"]]
)
def test_half_a_content_is_a_mistake(given):
    with pytest.raises(TypeError, match=r"^a content is a spec and a version, and args only"):
        add(ROOT, "x", **{name: CONTENT[name] for name in given})
