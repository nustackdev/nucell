"""``state``: what a cell keeps, in a store beside the system."""

from __future__ import annotations

import pytest
from cell_model import Held
from run_specs import ME, log

import nu
import nustd.kv as kv
from nucell.cell import Cell
from nucell.errors import Missing
from nucell.run import run
from nucell.store import ROOT
from nucell_std.state import State, state


pytestmark = pytest.mark.timeout(30)


class Counter(nu.Shape):
    value = kv.IntRef.slot()


MINE = state(Counter).value
COUNT = kv.atomic(MINE.set(MINE.fallback(0) + 1))


def count_of(cell):
    return kv.atomic(state(Counter, cell).value)


async def said(runs, program):
    """What is said while ``program`` runs with a new ``State`` store."""
    await runs.cells.run(nu.With(kv.memory_navigator(tags=(State,)), body=program))
    return runs.said


async def test_it_is_kept_between_two_runs_and_apart_from_other_cells(runs):
    a, b, c = (runs.does(name, COUNT) for name in "abc")
    program = run(a) >> run(b) >> run(a) >> log(count_of(a), count_of(b), count_of(c))
    assert await said(runs, program) == [2, 1, None]


async def test_a_cell_watches_another_that_never_kept_anything(runs):
    theirs = state(Counter, ME / "../a").value
    a = runs.does("a", COUNT)
    heard = nu.WaitUntil(kv.atomic(theirs.on_change()), kv.atomic(theirs.fallback(0) > 1))
    b = runs.does("b", log("watching") >> heard >> log(kv.atomic(theirs)))
    counting = nu.Delay(0.05) >> run(a) >> run(a)
    assert await said(runs, nu.ParallelAsync(run(b), counting)) == ["watching", 2]


async def test_it_stays_when_the_cell_is_detached_and_attached_elsewhere(runs):
    a, b = runs.does("a", COUNT), runs.does("b", COUNT)
    moved = state(Counter, Cell.from_path("/b/a")).value
    program = (
        run(a)
        >> Cell.from_id(a).detach()
        >> run(a)
        >> log(count_of(a))
        >> Cell.from_id(b).append(a)
        >> log(kv.atomic(moved))
    )
    assert await said(runs, program) == [2, 2]


async def test_the_cell_may_come_from_a_ref(runs):
    a = runs.does("a", COUNT)
    found = state(Counter, Cell.from_path(Held.text)).value
    each = nu.ForEachDo(Cell.from_id(ROOT).children(), lambda id: log(count_of(id)))
    program = Held.text.set("/a") >> kv.atomic(found.set(5)) >> run(a) >> each
    assert await said(runs, program) == [6]


@pytest.mark.parametrize("cell", [Cell.from_path("/nope"), "nope", "/a/path"])
@pytest.mark.parametrize(
    "use",
    [
        lambda count: count.set(1),
        lambda count: log(count),
        lambda count: nu.ReactOnce(count.on_change(), nu.Noop()),
    ],
    ids=["write", "read", "watch"],
)
async def test_a_cell_that_is_not_there_is_missing_and_nothing_is_written(runs, cell, use):
    missing = nu.TryCatch(
        kv.atomic_steps(use(state(Counter, cell).value)), errors=Missing, catch=log("missing")
    )
    kept = log(kv.atomic(State.cells.exists()))
    assert await said(runs, missing >> kept) == ["missing", False]


async def test_the_cell_is_looked_up_in_the_bracket_around_it(runs):
    """A lookup with a bracket of its own could find two cells for one path in one write."""
    a = runs.does("a", COUNT)
    alone = kv.Transaction(state(Counter, a).value.set(1), scope=State)
    with pytest.raises(LookupError, match="Store"):
        await said(runs, alone)
    assert await said(runs, kv.atomic(alone) >> log(count_of(a))) == [1]


async def test_only_a_program_that_uses_it_needs_the_store(runs):
    assert await runs.run(runs.does("a", log("hi"))) == ["hi"]
    with pytest.raises(LookupError, match="State"):
        await runs.run(runs.does("b", COUNT))
