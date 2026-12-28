"""``run_all``: the children of a cell are run once, until all are done."""

from __future__ import annotations

import asyncio

import pytest
from run_specs import log

import nu
from nucell.cell import Cell, add
from nucell.run import Here, Runs, run
from nucell.spec import find_spec
from nucell.store import ROOT
from nucell_std.orchestration import restart, run_all, stop


pytestmark = pytest.mark.timeout(30)

FAILS = nu.raise_(KeyError, "x")

#: Whether ``/go`` is there.
GO = Cell.from_path("/go").exists()
#: Waits until it is.
WAITS = nu.WaitUntil(Cell.from_id(ROOT).on_children_change(), GO)


async def test_each_runs_once_side_by_side_and_it_ends_when_all_have(parents):
    job = parents.does("job", run_all() >> log("all"))
    a, b = parents.does("a", log("a"), job), parents.does("b", WAITS >> log("b"), job)
    with parents.meanwhile(run(job)) as task:
        await parents.went(a, "ok")
        await parents.went(b, None)
        assert not task.done()
        await parents.cells.run(add(ROOT, "go"))
        await task
    assert parents.said == ["a", "b", "all"]
    assert parents.exits(a) == parents.exits(b) == parents.exits(job) == ["ok"]


async def test_no_children_is_done_at_once(parents):
    assert await parents.run(parents.does("job", run_all() >> log("all"))) == ["all"]


async def test_a_child_with_no_content_is_nothing_to_run(parents):
    job = parents.does("job", run_all())
    empty = parents.cells.made(add, job, "empty")
    parents.does("a", log("a"), job)
    assert await parents.run(job) == ["a"]
    assert not parents.ids(empty)


async def test_a_failure_waits_for_the_others_and_then_names_the_ones_that_did(parents):
    job = parents.does("job", run_all())
    a, b = parents.does("a", FAILS, job), parents.does("b", WAITS, job)
    parents.does("c", WAITS >> FAILS, job)
    with parents.meanwhile(run(job)) as task:
        await parents.went(a, "failed")
        await parents.went(b, None)
        assert not task.done()
        await parents.cells.run(add(ROOT, "go"))
        with pytest.raises(RuntimeError, match=r"^failed: /job/a, /job/c$"):
            await task
    assert parents.exits(b) == ["ok"]
    assert parents.exits(job) == ["failed"]


async def test_each_can_be_tried_again(parents):
    first = nu.IfDo(Runs.by_cell(Here.cell).count() < 3, FAILS)
    job = parents.does("job", run_all(again="on-failure", tries=3, shortest=0))
    a = parents.does("a", first, job)
    await parents.run(job)
    assert parents.exits(a) == ["failed", "failed", "ok"]


async def test_what_happens_to_the_children_meanwhile_changes_nothing(parents):
    job = parents.does("job", run_all())
    a, b = parents.does("a", WAITS, job), parents.does("b", WAITS, job)
    other = parents.does("other", log("other"))
    with parents.meanwhile(run(job)) as task:
        await parents.went(a, None)
        await parents.went(b, None)
        change = (
            Cell.from_id(job).append(other)
            >> Cell.from_id(a).detach()
            >> Cell.from_id(b).set_content("running.say", "0.1.0")
        )
        await parents.cells.run(change >> add(ROOT, "go"))
        await task
    assert parents.exits(a) == parents.exits(b) == ["ok"]
    assert not parents.ids(other)


async def test_one_that_is_stopped_is_done_and_no_failure(parents):
    job = parents.does("job", run_all())
    a = parents.does("a", nu.Park(), job)
    with parents.meanwhile(run(job)) as task:
        await parents.went(a, None)
        await parents.cells.run(stop(parents.ids(a)[0]))
        await task
    assert parents.exits(a) == ["cancelled"]
    assert parents.exits(job) == ["ok"]


async def test_one_that_is_restarted_is_waited_for(parents):
    job = parents.does("job", run_all())
    a = parents.does("a", WAITS, job)
    with parents.meanwhile(run(job)) as task:
        await parents.went(a, None)
        await parents.cells.run(restart(parents.ids(a)[0]))
        await parents.went(a, "cancelled", None)
        await parents.cells.run(add(ROOT, "go"))
        await task
    assert parents.exits(a) == ["cancelled", "ok"]


async def test_a_cancel_ends_all(parents):
    job = parents.does("job", run_all())
    kids = [parents.does(name, nu.Park(), job) for name in "ab"]
    with parents.meanwhile(run(job)) as task:
        for kid in kids:
            await parents.went(kid, None)
        task.cancel()
        await asyncio.wait([task])
    assert [parents.exits(cell) for cell in (*kids, job)] == [["cancelled"]] * 3


async def test_only_the_cells_given_run(parents):
    elsewhere = parents.does("elsewhere", log("elsewhere"))
    job = parents.does("job", run_all(cells=nu.List.of(Cell.from_path("/elsewhere"))))
    parents.does("a", log("a"), job)
    assert await parents.run(job) == ["elsewhere"]
    assert parents.exits(elsewhere) == ["ok"]


async def test_as_a_spec_it_needs_no_code(parents):
    assert find_spec("nucell_std.run_all").body is run_all
    job = parents.cells.made(add, ROOT, "job", spec="nucell_std.run_all", version="0.1.0")
    parents.does("a", log("a"), job)
    assert await parents.run(job) == ["a"]


async def test_another_again_is_refused_before_anything_runs(parents):
    job = parents.does("job", run_all(again="sometimes"))
    parents.does("a", log("a"), job)
    with pytest.raises(ValueError, match="not sometimes"):
        await parents.run(job)
    assert not parents.said
