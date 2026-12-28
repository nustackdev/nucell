"""``Here``: what a program is told about its run, and how it reaches other cells from it."""

from __future__ import annotations

import pytest
from run_specs import ME, log

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.run import Here, run
from nucell.store import ROOT


pytestmark = pytest.mark.timeout(30)

PARENT, IDEAS = ME.parent(), ME / "../ideas"


@pytest.fixture
def ids(runs):
    """``/team`` with ``ideas``, ``helper``, and ``draft`` in ``helper``."""
    made = runs.cells.made
    team = made(add, ROOT, "team")
    ideas, helper = (made(add, team, name) for name in ("ideas", "helper"))
    draft = made(add, helper, "draft")
    return {"root": ROOT, "team": team, "ideas": ideas, "helper": helper, "draft": draft}


@pytest.fixture
def as_helper(runs, ids):
    """Runs a term as the program of ``helper`` and returns what it says."""

    async def as_helper(term):
        source = Cell.from_id(runs.does("source", term))
        held = {"spec": source.spec, "version": source.version, "args": source.args}
        await runs.cells.run(
            Cell.from_id(ids["helper"]).set_content(**held) >> Cell.from_id(source).detach()
        )
        return await runs.run(ids["helper"])

    return as_helper


async def test_it_holds_the_id_and_the_path_of_the_cell(ids, as_helper):
    assert await as_helper(log(Here.cell, Here.path)) == [ids["helper"], "/team/helper"]


async def test_a_cell_that_is_not_under_root_has_no_path(runs):
    cell = runs.does("a", log(Here.cell, Here.path))
    await runs.cells.run(Cell.from_id(cell).detach())
    assert await runs.run(cell) == [cell, None]


async def test_the_cell_stays_the_same_and_the_path_is_the_one_at_the_start(ids, as_helper):
    look = log(ME, Here.path, ME.path())
    said = await as_helper(look >> Cell.from_id(ROOT).append(ME) >> ME.set_name("new") >> look)
    me, began = ids["helper"], "/team/helper"
    assert said == [me, began, began, me, began, "/new"]


@pytest.mark.parametrize(
    ("path", "name"),
    [(".", "helper"), ("..", "team"), ("../ideas", "ideas"), ("draft", "draft"), ("ideas", None)],
)
async def test_other_cells_are_reached_from_it(ids, as_helper, path, name):
    assert await as_helper(log(ME / path)) == [ids.get(name)]


async def test_a_path_in_the_args_is_followed_by_the_body(runs, ids):
    for name, path in (("a", "'..'"), ("b", "nu.Str('.') + '.'")):
        args = f"import nu\nargs = {{'path': {path}}}"
        assert await runs.run(runs.cell(name, "where", args, ids["ideas"])) == [ids["ideas"]]


async def test_a_term_in_the_args_has_the_here_of_the_cell_they_are_in(runs):
    args = "from run_specs import ME, log\nargs = {'then': log(ME)}"
    cell = runs.cell("a", "say", args)
    assert await runs.run(cell) == ["hi", cell]


async def test_a_nested_run_has_its_own_and_the_outer_one_keeps_its(runs, ids):
    inner = runs.does("inner", log(ME) >> nu.TryCatch(nu.Raise("x"), catch=log(PARENT)))
    failing = runs.does("failing", nu.Raise("x"))
    caught = nu.TryCatch(run(failing), catch=log(ME))
    outer = runs.does("outer", log(ME) >> run(inner) >> log(ME) >> caught >> log(ME))
    assert await runs.run(outer) == [outer, inner, ROOT, outer, outer, outer]


async def test_the_path_of_an_outer_run_is_not_taken_for_that_of_a_cell_without_one(runs):
    inner = runs.does("inner", log(Here.path))
    outer = runs.does("outer", run(inner))
    await runs.cells.run(Cell.from_id(inner).detach())
    assert await runs.run(outer) == [None]


async def test_runs_side_by_side_each_have_their_own(runs):
    cells = [runs.does(f"n{n}", log(ME) >> nu.Delay(0) >> log(ME)) for n in range(10)]
    await runs.cells.run(nu.ParallelAsync(*map(run, cells)))
    assert sorted(runs.said) == sorted(cells * 2)


async def test_a_program_changes_and_runs_what_is_around_it(runs, ids, as_helper):
    runs.does("child", PARENT.set_attribute("from", ME.name), parent=ids["helper"])
    program = (
        kv.atomic(add(PARENT, "new") >> IDEAS.set_name("plans"))
        >> run(ME / "child")
        >> log(PARENT.children().map(lambda c: c.name).to_list(), ME.attributes)
    )
    assert await as_helper(program) == [["plans", "helper", "new"], {"from": "child"}]


async def test_a_program_watches_its_sibling(runs, ids):
    ready = nu.WaitUntil(IDEAS.on_change(), IDEAS.attributes.contains("ready"))
    watcher = runs.does("watcher", ready >> log("heard"), parent=ids["team"])
    with runs.meanwhile(run(watcher)) as task:
        await runs.cells.run(Cell.from_id(ids["ideas"]).set_attribute("ready", True))
        await task
    assert runs.said == ["heard"]


@pytest.mark.parametrize("term", [Here.cell, Here.path, ME.name, IDEAS, run(ME)])
async def test_outside_a_run_there_is_none(runs, term):
    """Also after a run, and inside a ``let`` of something else."""
    await runs.run(runs.does("a", log(ME)))
    for outside in (term, nu.let(lambda cell: nu.Tuple.of(cell, term), cell=ROOT)):
        with pytest.raises(LookupError, match=r"No binding for.*Here"):
            await runs.cells.run(outside)
