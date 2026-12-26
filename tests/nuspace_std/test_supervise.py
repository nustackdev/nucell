"""``supervise``: the children of a cell are kept running, and follow what happens to them."""

from __future__ import annotations

import asyncio

import pytest
from run_specs import log

import nu
import nustd.kv as kv
from nuspace.cell import Cell, add, attach, detach, edit, set_attribute, set_content
from nuspace.errors import Missing
from nuspace.run import Here, Run, rules, run, runs_of
from nuspace.spec import find_spec
from nuspace.store import ROOT, Space
from nuspace_std.orchestration import restart, stop, supervise
from nuspace_std.state import State, state


pytestmark = pytest.mark.timeout(30)

#: Waits that take no time.
AT_ONCE = {"shortest": 0, "longest": 0}

STAYS = nu.Park()
FAILS = nu.raise_(KeyError, "x")


def fails_first(times):
    """Fails in the first ``times`` runs of its cell, then stays."""
    return nu.IfDo(runs_of(Here.cell).count() <= times, FAILS) >> STAYS


@pytest.fixture
def plane(planes):
    """``/plane``, which supervises its children."""
    return planes.does("plane", supervise(**AT_ONCE))


async def test_all_children_run_at_once_as_children_of_its_run(planes, plane):
    kids = [planes.does(name, STAYS, plane) for name in "abc"]
    below = planes.does("below", STAYS, kids[0])
    with planes.meanwhile(run(plane)) as task:
        for kid in kids:
            await planes.went(kid, None)
        (parent,) = planes.ids(plane)
        began = planes.cells.run_sync(Run.from_id(parent).children().to_list())
        assert sorted(began) == sorted(id for kid in kids for id in planes.ids(kid))
        assert not planes.ids(below)
        task.cancel()
        await asyncio.wait([task])
    # When it ends, so has all it runs.
    assert [planes.exits(kid) for kid in kids] == [["cancelled"]] * 3


async def test_with_no_children_it_waits_for_the_first(planes, plane):
    with planes.meanwhile(run(plane)):
        await planes.went(plane, None)
        await planes.went(planes.does("a", STAYS, plane), None)


async def test_one_that_is_attached_starts_and_one_that_is_detached_ends(planes, plane):
    a, b = planes.does("a", STAYS, plane), planes.does("b", STAYS)
    with planes.meanwhile(run(plane)):
        await planes.went(a, None)
        await planes.cells.run(attach(b, plane))
        await planes.went(b, None)
        await planes.cells.run(detach(a))
        await planes.went(a, "cancelled")
        await planes.cells.run(attach(a, plane))
        await planes.went(a, "cancelled", None)
        assert planes.exits(b) == [None]


@pytest.mark.parametrize("what", ["spec", "version", "args"])
async def test_new_content_ends_it_and_starts_it_again(planes, plane, what):
    a, b = planes.does("a", STAYS, plane), planes.does("b", STAYS, plane)
    old = planes.cells.run_sync(kv.atomic(Space.content[a].extract()))
    new = {"spec": "running.say", "version": "0.2.0", "args": old["args"] + "\n"}[what]
    with planes.meanwhile(run(plane)):
        await planes.went(a, None)
        await planes.went(b, None)
        await planes.cells.run(set_content(a, **old | {what: new}))
        await planes.until(lambda: len(planes.ids(a)) == 2)
        assert planes.exits(a)[0] == "cancelled"
        assert planes.exits(b) == [None]


async def test_the_same_content_a_name_a_class_or_an_attribute_change_nothing(planes, plane):
    a, b = planes.does("a", STAYS, plane), planes.does("b", STAYS, plane)
    same = planes.cells.run_sync(kv.atomic(Space.content[a].extract()))
    with planes.meanwhile(run(plane)):
        await planes.went(a, None)
        await planes.went(b, None)
        await planes.cells.run(set_content(a, **same))
        await planes.cells.run(edit(a, name="c", cls=["web"]) >> set_attribute(a, "n", 1))
        await planes.cells.run(attach(a, plane, after=b))
        # What came later is done, so these would have been too.
        await planes.went(planes.does("last", STAYS, plane), None)
        assert planes.exits(a) == planes.exits(b) == [None]


async def test_one_that_ends_well_stays_down_and_an_edit_brings_it_back(planes, plane):
    a, b = planes.does("a", log("a"), plane), planes.does("b", STAYS, plane)
    with planes.meanwhile(run(plane)):
        await planes.went(a, "ok")
        await planes.went(b, None)
        await planes.cells.run(set_content(a, "running.say", "0.1.0"))
        await planes.went(a, "ok", "ok")


async def test_one_with_no_content_starts_when_it_gets_some(planes, plane):
    a, b = planes.cells.made(add, plane, "a"), planes.does("b", STAYS, plane)
    with planes.meanwhile(run(plane)):
        await planes.went(b, None)
        assert not planes.ids(a)
        await planes.cells.run(set_content(a, "running.say", "0.1.0"))
        await planes.went(a, "ok")


async def test_with_always_one_that_ends_well_runs_again(planes):
    plane = planes.does("plane", supervise(again="always", **AT_ONCE))
    a = planes.does("a", log("a"), plane)
    with planes.meanwhile(run(plane)):
        await planes.until(lambda: len(planes.ids(a)) > 3)


async def test_one_that_fails_runs_again_and_the_others_do_not_notice(planes, plane):
    a, b = planes.does("a", fails_first(3), plane), planes.does("b", STAYS, plane)
    with planes.meanwhile(run(plane)):
        await planes.went(a, "failed", "failed", "failed", None)
        await planes.went(b, None)


@pytest.mark.parametrize("given", [{"again": "never"}, {"tries": 2}])
async def test_one_that_is_not_tried_again_stays_down_and_the_failure_never_goes_up(planes, given):
    plane = planes.does("plane", supervise(**AT_ONCE | given))
    a, b = planes.does("a", FAILS, plane), planes.does("b", STAYS, plane)
    failures = ["failed"] * given.get("tries", 1)
    with planes.meanwhile(run(plane)) as task:
        await planes.went(a, *failures)
        await planes.went(planes.does("later", STAYS, plane), None)
        assert planes.exits(a) == failures
        assert planes.exits(b) == [None]
        assert not task.done()


# --- which cells ---


class _View(nu.Shape):
    ids = kv.ListRef.slot(str)


async def test_only_the_cells_given_run(planes):
    elsewhere = planes.does("elsewhere", STAYS)
    plane = planes.does("plane", supervise(cells=[elsewhere]))
    a = planes.does("a", STAYS, plane)
    with planes.meanwhile(run(plane)):
        await planes.went(elsewhere, None)
        assert not planes.ids(a)


async def test_an_id_that_is_no_cell_is_left_out(planes):
    elsewhere = planes.does("elsewhere", STAYS)
    plane = planes.does("plane", supervise(cells=["nope", elsewhere]))
    with planes.meanwhile(run(plane)):
        await planes.went(elsewhere, None)
        assert planes.exits(plane) == [None]


async def test_one_given_by_its_path_ends_when_it_is_detached_and_no_other_does(planes):
    paths = nu.List.of(Cell.from_path("/plane/a"), Cell.from_path("/plane/b"))
    plane = planes.does("plane", supervise(cells=paths))
    a, b = planes.does("a", STAYS, plane), planes.does("b", STAYS, plane)
    with planes.meanwhile(run(plane)):
        await planes.went(a, None)
        await planes.went(b, None)
        await planes.cells.run(detach(a))
        await planes.went(a, "cancelled")
        await planes.cells.run(attach(a, plane))
        await planes.went(a, "cancelled", None)
        assert planes.exits(b) == [None]


async def test_cells_that_are_read_from_the_children_follow_them(planes):
    plane = planes.does("plane", supervise(cells=Cell.from_id(Here.cell).select("> .web")))
    a = planes.does("a", STAYS, plane)
    with planes.meanwhile(run(plane)):
        b = planes.cells.made(add, plane, "b", cls=["web"], spec="running.say", version="0.1.0")
        await planes.went(b, "ok")
        assert not planes.ids(a)


async def test_cells_follow_a_change_that_is_given(planes):
    view = state(_View, ROOT).ids
    # A list that was never written, and at the end is erased.
    cells, change = nu.Fallback(kv.atomic(view), []), kv.atomic(view.on_change())
    plane = planes.does("plane", supervise(cells=cells, change=change))
    a, b, c = (planes.does(name, STAYS, plane) for name in "abc")
    with planes.meanwhile(run(plane)):
        await planes.cells.run(kv.atomic(view.set([a, b])))
        await planes.went(a, None)
        await planes.went(b, None)
        await planes.cells.run(kv.atomic(view.set([b, c])))
        await planes.went(c, None)
        await planes.went(a, "cancelled")
        assert planes.exits(b) == [None]
        await planes.cells.run(kv.atomic(view.erase()))
        await planes.went(b, "cancelled")


# --- stop and restart ---


def asks(planes):
    """All that is asked of anybody."""
    kept = planes.cells.run_sync(kv.atomic(nu.If(State.nodes.exists(), State.nodes.extract(), {})))
    rows = [row for held in kept.values() for row in held.get("run_asks", {}).values()]
    return [ask[0] for row in rows for ask in row.get("by_run", {}).values()]


async def test_one_that_is_stopped_stays_down_until_it_is_restarted(planes, plane):
    a, b = planes.does("a", STAYS, plane), planes.does("b", STAYS, plane)
    with planes.meanwhile(run(plane)):
        await planes.went(a, None)
        await planes.went(b, None)
        await planes.cells.run(stop(planes.ids(a)[-1]))
        await planes.went(a, "cancelled")
        await planes.went(planes.does("later", STAYS, plane), None)
        assert planes.exits(a) == ["cancelled"]
        await planes.cells.run(restart(planes.ids(a)[-1]))
        await planes.went(a, "cancelled", None)
        assert planes.exits(b) == [None]


@pytest.mark.parametrize("ask", [stop, restart])
async def test_an_ask_goes_when_the_child_is_edited_or_the_plane_ends(planes, plane, ask):
    a, b = planes.does("a", STAYS, plane), planes.does("b", STAYS, plane)
    with planes.meanwhile(run(plane)) as task:
        for kid in (a, b):
            await planes.went(kid, None)
            await planes.cells.run(ask(planes.ids(kid)[0]))
        await planes.until(lambda: None not in (planes.exits(a)[0], planes.exits(b)[0]))
        await planes.cells.run(set_content(a, "running.say", "0.1.0"))
        await planes.until(lambda: len(asks(planes)) == 1)
        task.cancel()
        await asyncio.wait([task])
    assert not asks(planes)


async def test_a_restart_ends_one_that_is_going_and_begins_it_again_each_time(planes, plane):
    a = planes.does("a", STAYS, plane)
    with planes.meanwhile(run(plane)):
        for times in range(3):
            await planes.went(a, *["cancelled"] * times, None)
            await planes.cells.run(restart(planes.ids(a)[-1]))
        await planes.went(a, *["cancelled"] * 3, None)


async def test_an_ask_by_an_older_run_is_about_the_one_that_is_going_now(planes):
    plane = planes.does("plane", supervise(again="always", **AT_ONCE))
    a = planes.does("a", log("a"), plane)
    b = planes.does("b", STAYS, plane)
    with planes.meanwhile(run(plane)):
        await planes.until(lambda: len(planes.ids(a)) > 3)
        await planes.cells.run(stop(planes.ids(a)[0]))
        # It is down for good once an ask that came later is done.
        await planes.went(b, None)
        first = planes.ids(b)[0]
        for times in (1, 2):
            await planes.cells.run(restart(first))
            await planes.went(b, *["cancelled"] * times, None)
        ran = planes.ids(a)
        await planes.went(planes.does("later", STAYS, plane), None)
        assert planes.ids(a) == ran


async def test_an_ask_about_one_that_was_detached_means_nothing_when_it_is_back(planes, plane):
    a = planes.does("a", STAYS, plane)
    with planes.meanwhile(run(plane)):
        await planes.went(a, None)
        await planes.cells.run(detach(a))
        await planes.went(a, "cancelled")
        await planes.cells.run(stop(planes.ids(a)[0]) >> attach(a, plane))
        await planes.went(a, "cancelled", None)


async def test_a_stop_and_a_restart_at_once_do_what_was_asked_last(planes, plane):
    a = planes.does("a", STAYS, plane)
    with planes.meanwhile(run(plane)):
        await planes.went(a, None)
        id = planes.ids(a)[-1]
        await planes.cells.run(stop(id) >> restart(id))
        await planes.went(a, "cancelled", None)
        id = planes.ids(a)[-1]
        await planes.cells.run(restart(id) >> stop(id) >> stop(id))
        await planes.until(lambda: None not in planes.exits(a))


async def test_one_that_is_down_by_itself_can_be_restarted(planes):
    plane = planes.does("plane", supervise(again="never"))
    a, b = planes.does("a", FAILS, plane), planes.does("b", log("b"), plane)
    with planes.meanwhile(run(plane)):
        await planes.went(a, "failed")
        await planes.went(b, "ok")
        await planes.cells.run(restart(planes.ids(a)[-1]) >> restart(planes.ids(b)[-1]))
        await planes.went(a, "failed", "failed")
        await planes.went(b, "ok", "ok")


@pytest.mark.parametrize("ask", [stop, restart])
async def test_one_that_waits_for_its_next_try_hears_an_ask(planes, ask):
    plane = planes.does("plane", supervise(shortest=60))
    a = planes.does("a", fails_first(1), plane)
    with planes.meanwhile(run(plane)):
        await planes.went(a, "failed")
        await planes.cells.run(ask(planes.ids(a)[-1]))
        await planes.went(planes.does("later", STAYS, plane), None)
        if ask is restart:
            await planes.went(a, "failed", None)
        assert len(planes.ids(a)) == 1 + (ask is restart)


async def test_an_edit_brings_back_one_that_is_stopped_and_so_does_a_new_run_of_the_plane(
    planes, plane
):
    a, b = planes.does("a", STAYS, plane), planes.does("b", STAYS, plane)
    with planes.meanwhile(run(plane)) as task:
        for kid in (a, b):
            await planes.went(kid, None)
            await planes.cells.run(stop(planes.ids(kid)[-1]))
            await planes.went(kid, "cancelled")
        await planes.cells.run(set_content(a, "running.say", "0.1.0"))
        await planes.went(a, "cancelled", "ok")
        assert planes.exits(b) == ["cancelled"]
        task.cancel()
        await asyncio.wait([task])
    with planes.meanwhile(run(plane)):
        await planes.went(b, "cancelled", None)


async def test_of_two_runs_of_a_plane_only_the_one_that_is_asked_does_it(planes, plane):
    a = planes.does("a", STAYS, plane)
    with planes.meanwhile(nu.ParallelAsync(run(plane), run(plane))):
        await planes.went(a, None, None)
        await planes.cells.run(stop(planes.ids(a)[0]))
        await planes.went(a, "cancelled", None)
        await planes.cells.run(restart(planes.ids(a)[0]))
        await planes.went(a, "cancelled", None, None)


@pytest.mark.parametrize("ask", [stop, restart])
async def test_a_root_run_and_one_that_is_not_there_are_refused(planes, ask):
    a = planes.does("a", log("a"))
    await planes.cells.run(run(a))
    for id in (planes.ids(a)[0], "nope", Run.from_id("nope")):
        with pytest.raises(Missing, match="no run that a cell began"):
            await planes.cells.run(ask(id))


# --- the rest ---


async def test_an_edit_reads_the_one_that_is_edited_and_no_other(planes, plane):
    a, *others = kids = [planes.does(f"k{n}", STAYS, plane) for n in range(20)]
    held = planes.cells.run_sync(kv.atomic(Space.content[a].extract()))
    with planes.meanwhile(run(plane)):
        for kid in kids:
            await planes.went(kid, None)
        # Once to have all that began come to rest, once to see.
        for times in (1, 2):
            planes.cells.keys.clear()
            await planes.cells.run(set_content(a, **held | {"version": str(times)}))
            await planes.went(a, *["cancelled"] * times, None)
        assert not set(planes.cells.read("content")) & set(others)


async def test_a_rule_for_the_children_is_followed(planes, plane):
    a = planes.does("a", log("a"), plane)
    noted = {"plane > *": lambda program: log("before") >> program}
    with planes.meanwhile(rules(noted, body=run(plane))):
        await planes.went(a, "ok")
    assert planes.said == ["before", "a"]


async def test_many_run_at_once_whatever_the_budget_of_threads(planes, plane):
    kids = [planes.does(f"k{n}", STAYS, plane) for n in range(6)]
    task = asyncio.create_task(nu.arun(run(plane), planes.cells.ctx, max_parallel=2))
    for kid in kids:
        await planes.went(kid, None)
    task.cancel()
    await asyncio.wait([task])


async def test_as_a_spec_it_needs_no_code(planes):
    assert find_spec("nuspace_std.supervise").body is supervise
    args = 'args = {"again": "never"}'
    given = {"spec": "nuspace_std.supervise", "version": "0.1.0", "args": args}
    plane = planes.cells.made(add, ROOT, "plane", **given)
    a = planes.does("a", FAILS, plane)
    with planes.meanwhile(run(plane)):
        await planes.went(a, "failed")


async def test_another_again_and_no_state_are_told_to_who_runs_it(runs):
    runs.does("a", STAYS, plane := runs.does("plane", supervise()))
    with pytest.raises(LookupError, match="State"):
        await runs.run(plane)
    with pytest.raises(ValueError, match="not sometimes"):
        await runs.run(runs.does("other", supervise(again="sometimes")))
