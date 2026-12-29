"""``supervise``: the children of a cell are kept running, and follow what happens to them."""

from __future__ import annotations

import asyncio

import pytest
from run_specs import log

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.combiners import children_by_class
from nucell.errors import Missing
from nucell.run import Here, Run, Runs, rules, run
from nucell.spec import find_spec
from nucell.store import ROOT, Store
from nucell_std.orchestration import restart, restart_child, stop, supervise
from nucell_std.state import State, state


pytestmark = pytest.mark.timeout(30)

#: Waits that take no time.
AT_ONCE = {"shortest": 0, "longest": 0}

STAYS = nu.Park()
FAILS = nu.raise_(KeyError, "x")


def fails_first(times):
    """Fails in the first ``times`` runs of its cell, then stays."""
    return nu.IfDo(Runs.by_cell(Here.cell).count() <= times, FAILS) >> STAYS


@pytest.fixture
def parent(parents):
    """``/parent``, which supervises its children."""
    return parents.does("parent", supervise(**AT_ONCE))


async def test_all_children_run_at_once_as_children_of_its_run(parents, parent):
    kids = [parents.does(name, STAYS, parent) for name in "abc"]
    below = parents.does("below", STAYS, kids[0])
    with parents.meanwhile(run(parent)) as task:
        for kid in kids:
            await parents.went(kid, None)
        (its_run,) = parents.ids(parent)
        began = parents.cells.run_sync(Run.from_id(its_run).children().to_list())
        assert sorted(began) == sorted(id for kid in kids for id in parents.ids(kid))
        assert not parents.ids(below)
        task.cancel()
        await asyncio.wait([task])
    # When it ends, so has all it runs.
    assert [parents.exits(kid) for kid in kids] == [["cancelled"]] * 3


async def test_with_no_children_it_waits_for_the_first(parents, parent):
    with parents.meanwhile(run(parent)):
        await parents.went(parent, None)
        await parents.went(parents.does("a", STAYS, parent), None)


async def test_one_that_comes_in_starts_and_one_that_is_taken_out_ends(parents, parent):
    a, b = parents.does("a", STAYS, parent), parents.does("b", STAYS)
    with parents.meanwhile(run(parent)):
        await parents.went(a, None)
        await parents.cells.run(Cell.from_id(parent).append(b))
        await parents.went(b, None)
        await parents.cells.run(Cell.from_id(a).detach())
        await parents.went(a, "cancelled")
        await parents.cells.run(Cell.from_id(parent).append(a))
        await parents.went(a, "cancelled", None)
        assert parents.exits(b) == [None]


@pytest.mark.parametrize("what", ["spec", "version", "args"])
async def test_new_content_ends_it_and_starts_it_again(parents, parent, what):
    a, b = parents.does("a", STAYS, parent), parents.does("b", STAYS, parent)
    old = parents.cells.run_sync(kv.atomic(Store.cell_content[a].extract()))
    new = {"spec": "running.say", "version": "0.2.0", "args": old["args"] + "\n"}[what]
    with parents.meanwhile(run(parent)):
        await parents.went(a, None)
        await parents.went(b, None)
        await parents.cells.run(Cell.from_id(a).set_content(**old | {what: new}))
        await parents.until(lambda: len(parents.ids(a)) == 2)
        assert parents.exits(a)[0] == "cancelled"
        assert parents.exits(b) == [None]


async def test_the_same_content_a_name_a_class_or_an_attribute_change_nothing(parents, parent):
    a, b = parents.does("a", STAYS, parent), parents.does("b", STAYS, parent)
    same = parents.cells.run_sync(kv.atomic(Store.cell_content[a].extract()))
    with parents.meanwhile(run(parent)):
        await parents.went(a, None)
        await parents.went(b, None)
        await parents.cells.run(Cell.from_id(a).set_content(**same))
        cell = Cell.from_id(a)
        await parents.cells.run(
            cell.set_name("c") >> cell.add_class("web") >> cell.set_attribute("n", 1)
        )
        await parents.cells.run(Cell.from_id(b).after(a))
        # What came later is done, so these would have been too.
        await parents.went(parents.does("last", STAYS, parent), None)
        assert parents.exits(a) == parents.exits(b) == [None]


async def test_one_that_ends_well_stays_down_and_an_edit_brings_it_back(parents, parent):
    a, b = parents.does("a", log("a"), parent), parents.does("b", STAYS, parent)
    with parents.meanwhile(run(parent)):
        await parents.went(a, "ok")
        await parents.went(b, None)
        await parents.cells.run(Cell.from_id(a).set_content("running.say", "0.1.0"))
        await parents.went(a, "ok", "ok")


async def test_one_with_no_content_starts_when_it_gets_some(parents, parent):
    a, b = parents.cells.made(add, parent, "a"), parents.does("b", STAYS, parent)
    with parents.meanwhile(run(parent)):
        await parents.went(b, None)
        assert not parents.ids(a)
        await parents.cells.run(Cell.from_id(a).set_content("running.say", "0.1.0"))
        await parents.went(a, "ok")


async def test_with_always_one_that_ends_well_runs_again(parents):
    parent = parents.does("parent", supervise(again="always", **AT_ONCE))
    a = parents.does("a", log("a"), parent)
    with parents.meanwhile(run(parent)):
        await parents.until(lambda: len(parents.ids(a)) > 3)


async def test_one_that_fails_runs_again_and_the_others_do_not_notice(parents, parent):
    a, b = parents.does("a", fails_first(3), parent), parents.does("b", STAYS, parent)
    with parents.meanwhile(run(parent)):
        await parents.went(a, "failed", "failed", "failed", None)
        await parents.went(b, None)


@pytest.mark.parametrize("given", [{"again": "never"}, {"tries": 2}])
async def test_one_that_is_not_tried_again_stays_down_and_the_failure_never_goes_up(parents, given):
    parent = parents.does("parent", supervise(**AT_ONCE | given))
    a, b = parents.does("a", FAILS, parent), parents.does("b", STAYS, parent)
    failures = ["failed"] * given.get("tries", 1)
    with parents.meanwhile(run(parent)) as task:
        await parents.went(a, *failures)
        await parents.went(parents.does("later", STAYS, parent), None)
        assert parents.exits(a) == failures
        assert parents.exits(b) == [None]
        assert not task.done()


# --- which cells ---


class _View(nu.Shape):
    ids = kv.ListRef.slot(str)


async def test_only_the_cells_given_run(parents):
    elsewhere = parents.does("elsewhere", STAYS)
    parent = parents.does("parent", supervise(cells=[elsewhere]))
    a = parents.does("a", STAYS, parent)
    with parents.meanwhile(run(parent)):
        await parents.went(elsewhere, None)
        assert not parents.ids(a)


async def test_an_id_that_is_no_cell_is_left_out(parents):
    elsewhere = parents.does("elsewhere", STAYS)
    parent = parents.does("parent", supervise(cells=["nope", elsewhere]))
    with parents.meanwhile(run(parent)):
        await parents.went(elsewhere, None)
        assert parents.exits(parent) == [None]


async def test_one_given_by_its_path_ends_when_it_is_taken_out_and_no_other_does(parents):
    paths = nu.List.of(Cell.from_path("/parent/a"), Cell.from_path("/parent/b"))
    parent = parents.does("parent", supervise(cells=paths))
    a, b = parents.does("a", STAYS, parent), parents.does("b", STAYS, parent)
    with parents.meanwhile(run(parent)):
        await parents.went(a, None)
        await parents.went(b, None)
        await parents.cells.run(Cell.from_id(a).detach())
        await parents.went(a, "cancelled")
        await parents.cells.run(Cell.from_id(parent).append(a))
        await parents.went(a, "cancelled", None)
        assert parents.exits(b) == [None]


async def test_cells_that_are_read_from_the_children_follow_them(parents):
    parent = parents.does(
        "parent", supervise(cells=children_by_class(Cell.from_id(Here.cell), ["web"]))
    )
    a = parents.does("a", STAYS, parent)
    with parents.meanwhile(run(parent)):
        b = parents.cells.made(add, parent, "b", cls=["web"], spec="running.say", version="0.1.0")
        await parents.went(b, "ok")
        assert not parents.ids(a)


async def test_cells_follow_a_change_that_is_given(parents):
    view = state(_View, ROOT).ids
    # A list that was never written, and at the end is erased.
    cells, change = nu.Fallback(kv.atomic(view), []), kv.atomic(view.on_change())
    parent = parents.does("parent", supervise(cells=cells, change=change))
    a, b, c = (parents.does(name, STAYS, parent) for name in "abc")
    with parents.meanwhile(run(parent)):
        await parents.cells.run(kv.atomic(view.set([a, b])))
        await parents.went(a, None)
        await parents.went(b, None)
        await parents.cells.run(kv.atomic(view.set([b, c])))
        await parents.went(c, None)
        await parents.went(a, "cancelled")
        assert parents.exits(b) == [None]
        await parents.cells.run(kv.atomic(view.erase()))
        await parents.went(b, "cancelled")


# --- stop and restart ---


def asks(parents):
    """All that is asked of anybody."""
    kept = parents.cells.run_sync(kv.atomic(nu.If(State.cells.exists(), State.cells.extract(), {})))
    rows = [row for held in kept.values() for row in held.get("run_asks", {}).values()]
    return [ask[0] for row in rows for ask in row.get("by_run", {}).values()]


async def test_one_that_is_stopped_stays_down_until_it_is_restarted(parents, parent):
    a, b = parents.does("a", STAYS, parent), parents.does("b", STAYS, parent)
    with parents.meanwhile(run(parent)):
        await parents.went(a, None)
        await parents.went(b, None)
        await parents.cells.run(stop(parents.ids(a)[-1]))
        await parents.went(a, "cancelled")
        await parents.went(parents.does("later", STAYS, parent), None)
        assert parents.exits(a) == ["cancelled"]
        await parents.cells.run(restart(parents.ids(a)[-1]))
        await parents.went(a, "cancelled", None)
        assert parents.exits(b) == [None]


@pytest.mark.parametrize("ask", [stop, restart])
async def test_an_ask_goes_when_the_child_is_edited_or_the_parent_ends(parents, parent, ask):
    a, b = parents.does("a", STAYS, parent), parents.does("b", STAYS, parent)
    with parents.meanwhile(run(parent)) as task:
        for kid in (a, b):
            await parents.went(kid, None)
            await parents.cells.run(ask(parents.ids(kid)[0]))
        await parents.until(lambda: None not in (parents.exits(a)[0], parents.exits(b)[0]))
        await parents.cells.run(Cell.from_id(a).set_content("running.say", "0.1.0"))
        await parents.until(lambda: len(asks(parents)) == 1)
        task.cancel()
        await asyncio.wait([task])
    assert not asks(parents)


async def test_a_restart_ends_one_that_is_going_and_begins_it_again_each_time(parents, parent):
    a = parents.does("a", STAYS, parent)
    with parents.meanwhile(run(parent)):
        for times in range(3):
            await parents.went(a, *["cancelled"] * times, None)
            await parents.cells.run(restart(parents.ids(a)[-1]))
        await parents.went(a, *["cancelled"] * 3, None)


async def test_an_ask_by_an_older_run_is_about_the_one_that_is_going_now(parents):
    parent = parents.does("parent", supervise(again="always", **AT_ONCE))
    a = parents.does("a", log("a"), parent)
    b = parents.does("b", STAYS, parent)
    with parents.meanwhile(run(parent)):
        await parents.until(lambda: len(parents.ids(a)) > 3)
        await parents.cells.run(stop(parents.ids(a)[0]))
        # It is down for good once an ask that came later is done.
        await parents.went(b, None)
        first = parents.ids(b)[0]
        for times in (1, 2):
            await parents.cells.run(restart(first))
            await parents.went(b, *["cancelled"] * times, None)
        ran = parents.ids(a)
        await parents.went(parents.does("later", STAYS, parent), None)
        assert parents.ids(a) == ran


async def test_an_ask_about_one_that_was_taken_out_means_nothing_when_it_is_back(parents, parent):
    a = parents.does("a", STAYS, parent)
    with parents.meanwhile(run(parent)):
        await parents.went(a, None)
        await parents.cells.run(Cell.from_id(a).detach())
        await parents.went(a, "cancelled")
        await parents.cells.run(stop(parents.ids(a)[0]) >> Cell.from_id(parent).append(a))
        await parents.went(a, "cancelled", None)


async def test_a_stop_and_a_restart_at_once_do_what_was_asked_last(parents, parent):
    a = parents.does("a", STAYS, parent)
    with parents.meanwhile(run(parent)):
        await parents.went(a, None)
        id = parents.ids(a)[-1]
        await parents.cells.run(stop(id) >> restart(id))
        await parents.went(a, "cancelled", None)
        id = parents.ids(a)[-1]
        await parents.cells.run(restart(id) >> stop(id) >> stop(id))
        await parents.until(lambda: None not in parents.exits(a))


async def test_one_that_is_down_by_itself_can_be_restarted(parents):
    parent = parents.does("parent", supervise(again="never"))
    a, b = parents.does("a", FAILS, parent), parents.does("b", log("b"), parent)
    with parents.meanwhile(run(parent)):
        await parents.went(a, "failed")
        await parents.went(b, "ok")
        await parents.cells.run(restart(parents.ids(a)[-1]) >> restart(parents.ids(b)[-1]))
        await parents.went(a, "failed", "failed")
        await parents.went(b, "ok", "ok")


async def test_a_child_is_restarted_by_its_cell_also_one_that_can_not_be_built(parents):
    asked = nu.ReactEvery(
        Cell.from_id(Here.cell).on_change(),
        lambda _: restart_child(Cell.from_id(Here.cell).attributes["again"]),
    )
    parent = parents.does("parent", nu.ParallelAsync(supervise(again="never"), asked))
    a = parents.cells.made(add, parent, "a", spec="running.not_there", version="0.1.0")
    b = parents.does("b", STAYS, parent)
    with parents.meanwhile(run(parent)):
        await parents.went(a, "failed")
        await parents.went(b, None)
        await parents.cells.run(Cell.from_id(parent).set_attribute("again", a))
        await parents.went(a, "failed", "failed")
        await parents.cells.run(restart_child(b, by=parents.ids(parent)[0]))
        await parents.went(b, "cancelled", None)
        for child, by in (("nope", parents.ids(parent)[0]), (b, "nope")):
            with pytest.raises(Missing):
                await parents.cells.run(restart_child(child, by=by))


@pytest.mark.parametrize("ask", [stop, restart])
async def test_one_that_waits_for_its_next_try_hears_an_ask(parents, ask):
    parent = parents.does("parent", supervise(shortest=60))
    a = parents.does("a", fails_first(1), parent)
    with parents.meanwhile(run(parent)):
        await parents.went(a, "failed")
        await parents.cells.run(ask(parents.ids(a)[-1]))
        await parents.went(parents.does("later", STAYS, parent), None)
        if ask is restart:
            await parents.went(a, "failed", None)
        assert len(parents.ids(a)) == 1 + (ask is restart)


async def test_an_edit_brings_back_one_that_is_stopped_and_so_does_a_new_run_of_the_parent(
    parents, parent
):
    a, b = parents.does("a", STAYS, parent), parents.does("b", STAYS, parent)
    with parents.meanwhile(run(parent)) as task:
        for kid in (a, b):
            await parents.went(kid, None)
            await parents.cells.run(stop(parents.ids(kid)[-1]))
            await parents.went(kid, "cancelled")
        await parents.cells.run(Cell.from_id(a).set_content("running.say", "0.1.0"))
        await parents.went(a, "cancelled", "ok")
        assert parents.exits(b) == ["cancelled"]
        task.cancel()
        await asyncio.wait([task])
    with parents.meanwhile(run(parent)):
        await parents.went(b, "cancelled", None)


async def test_of_two_runs_of_a_parent_only_the_one_that_is_asked_does_it(parents, parent):
    a = parents.does("a", STAYS, parent)
    with parents.meanwhile(nu.ParallelAsync(run(parent), run(parent))):
        await parents.went(a, None, None)
        await parents.cells.run(stop(parents.ids(a)[0]))
        await parents.went(a, "cancelled", None)
        await parents.cells.run(restart(parents.ids(a)[0]))
        await parents.went(a, "cancelled", None, None)


@pytest.mark.parametrize("ask", [stop, restart])
async def test_a_root_run_and_one_that_is_not_there_are_refused(parents, ask):
    a = parents.does("a", log("a"))
    await parents.cells.run(run(a))
    for id in (parents.ids(a)[0], "nope", Run.from_id("nope")):
        with pytest.raises(Missing, match="no run that a cell began"):
            await parents.cells.run(ask(id))


# --- the rest ---


async def test_an_edit_reads_the_one_that_is_edited_and_no_other(parents, parent):
    a, *others = kids = [parents.does(f"k{n}", STAYS, parent) for n in range(20)]
    held = parents.cells.run_sync(kv.atomic(Store.cell_content[a].extract()))
    with parents.meanwhile(run(parent)):
        for kid in kids:
            await parents.went(kid, None)
        # Once to have all that began come to rest, once to see.
        for times in (1, 2):
            parents.cells.keys.clear()
            await parents.cells.run(Cell.from_id(a).set_content(**held | {"version": str(times)}))
            await parents.went(a, *["cancelled"] * times, None)
        assert not set(parents.cells.read("cell_content")) & set(others)


async def test_a_rule_for_the_children_is_followed(parents, parent):
    a = parents.does("a", log("a"), parent)
    inside = lambda cell: cell.parent().name == "parent"  # noqa: E731
    noted = [(inside, lambda program: log("before") >> program)]
    with parents.meanwhile(rules(noted, body=run(parent))):
        await parents.went(a, "ok")
    assert parents.said == ["before", "a"]


async def test_many_run_at_once_whatever_the_budget_of_threads(parents, parent):
    kids = [parents.does(f"k{n}", STAYS, parent) for n in range(6)]
    task = asyncio.create_task(nu.arun(run(parent), parents.cells.ctx, max_parallel=2))
    for kid in kids:
        await parents.went(kid, None)
    task.cancel()
    await asyncio.wait([task])


async def test_as_a_spec_it_needs_no_code(parents):
    assert find_spec("nucell_std.supervise").body is supervise
    args = 'args = {"again": "never"}'
    given = {"spec": "nucell_std.supervise", "version": "0.1.0", "args": args}
    parent = parents.cells.made(add, ROOT, "parent", **given)
    a = parents.does("a", FAILS, parent)
    with parents.meanwhile(run(parent)):
        await parents.went(a, "failed")


async def test_another_again_and_no_state_are_told_to_who_runs_it(runs):
    runs.does("a", STAYS, parent := runs.does("parent", supervise()))
    with pytest.raises(LookupError, match="State"):
        await runs.run(parent)
    with pytest.raises(ValueError, match="not sometimes"):
        await runs.run(runs.does("other", supervise(again="sometimes")))
