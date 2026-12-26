"""``run_all``: the children of a cell are run once, until all are done."""

from __future__ import annotations

import asyncio

import pytest
from run_specs import log

import nu
from nuspace.cell import Cell, add, attach, detach, set_content
from nuspace.run import Here, run, runs_of
from nuspace.spec import find_spec
from nuspace.store import ROOT
from nuspace_std.orchestration import restart, run_all, stop


pytestmark = pytest.mark.timeout(30)

FAILS = nu.raise_(KeyError, "x")

#: Whether ``/go`` is there.
GO = Cell.from_path("/go").exists()
#: Waits until it is.
WAITS = nu.WaitUntil(Cell.from_id(ROOT).on_children_change(), GO)


async def test_each_runs_once_side_by_side_and_it_ends_when_all_have(planes):
    job = planes.does("job", run_all() >> log("all"))
    a, b = planes.does("a", log("a"), job), planes.does("b", WAITS >> log("b"), job)
    with planes.meanwhile(run(job)) as task:
        await planes.went(a, "ok")
        await planes.went(b, None)
        assert not task.done()
        await planes.cells.run(add(ROOT, "go"))
        await task
    assert planes.said == ["a", "b", "all"]
    assert planes.exits(a) == planes.exits(b) == planes.exits(job) == ["ok"]


async def test_no_children_is_done_at_once(planes):
    assert await planes.run(planes.does("job", run_all() >> log("all"))) == ["all"]


async def test_a_child_with_no_content_is_nothing_to_run(planes):
    job = planes.does("job", run_all())
    empty = planes.cells.made(add, job, "empty")
    planes.does("a", log("a"), job)
    assert await planes.run(job) == ["a"]
    assert not planes.ids(empty)


async def test_a_failure_waits_for_the_others_and_then_names_the_ones_that_did(planes):
    job = planes.does("job", run_all())
    a, b = planes.does("a", FAILS, job), planes.does("b", WAITS, job)
    planes.does("c", WAITS >> FAILS, job)
    with planes.meanwhile(run(job)) as task:
        await planes.went(a, "failed")
        await planes.went(b, None)
        assert not task.done()
        await planes.cells.run(add(ROOT, "go"))
        with pytest.raises(RuntimeError, match=r"^failed: /job/a, /job/c$"):
            await task
    assert planes.exits(b) == ["ok"]
    assert planes.exits(job) == ["failed"]


async def test_each_can_be_tried_again(planes):
    first = nu.IfDo(runs_of(Here.cell).count() < 3, FAILS)
    job = planes.does("job", run_all(again="on-failure", tries=3, shortest=0))
    a = planes.does("a", first, job)
    await planes.run(job)
    assert planes.exits(a) == ["failed", "failed", "ok"]


async def test_what_happens_to_the_children_meanwhile_changes_nothing(planes):
    job = planes.does("job", run_all())
    a, b = planes.does("a", WAITS, job), planes.does("b", WAITS, job)
    other = planes.does("other", log("other"))
    with planes.meanwhile(run(job)) as task:
        await planes.went(a, None)
        await planes.went(b, None)
        change = attach(other, job) >> detach(a) >> set_content(b, "running.say", "0.1.0")
        await planes.cells.run(change >> add(ROOT, "go"))
        await task
    assert planes.exits(a) == planes.exits(b) == ["ok"]
    assert not planes.ids(other)


async def test_one_that_is_stopped_is_done_and_no_failure(planes):
    job = planes.does("job", run_all())
    a = planes.does("a", nu.Park(), job)
    with planes.meanwhile(run(job)) as task:
        await planes.went(a, None)
        await planes.cells.run(stop(planes.ids(a)[0]))
        await task
    assert planes.exits(a) == ["cancelled"]
    assert planes.exits(job) == ["ok"]


async def test_one_that_is_restarted_is_waited_for(planes):
    job = planes.does("job", run_all())
    a = planes.does("a", WAITS, job)
    with planes.meanwhile(run(job)) as task:
        await planes.went(a, None)
        await planes.cells.run(restart(planes.ids(a)[0]))
        await planes.went(a, "cancelled", None)
        await planes.cells.run(add(ROOT, "go"))
        await task
    assert planes.exits(a) == ["cancelled", "ok"]


async def test_a_cancel_ends_all(planes):
    job = planes.does("job", run_all())
    kids = [planes.does(name, nu.Park(), job) for name in "ab"]
    with planes.meanwhile(run(job)) as task:
        for kid in kids:
            await planes.went(kid, None)
        task.cancel()
        await asyncio.wait([task])
    assert [planes.exits(cell) for cell in (*kids, job)] == [["cancelled"]] * 3


async def test_only_the_cells_given_run(planes):
    elsewhere = planes.does("elsewhere", log("elsewhere"))
    job = planes.does("job", run_all(cells=nu.List.of(Cell.from_path("/elsewhere"))))
    planes.does("a", log("a"), job)
    assert await planes.run(job) == ["elsewhere"]
    assert planes.exits(elsewhere) == ["ok"]


async def test_as_a_spec_it_needs_no_code(planes):
    assert find_spec("nuspace_std.run_all").body is run_all
    job = planes.cells.made(add, ROOT, "job", spec="nuspace_std.run_all", version="0.1.0")
    planes.does("a", log("a"), job)
    assert await planes.run(job) == ["a"]


async def test_another_again_is_refused_before_anything_runs(planes):
    job = planes.does("job", run_all(again="sometimes"))
    planes.does("a", log("a"), job)
    with pytest.raises(ValueError, match="not sometimes"):
        await planes.run(job)
    assert not planes.said
