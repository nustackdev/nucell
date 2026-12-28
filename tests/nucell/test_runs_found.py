"""Finding runs without a scan: the indexes, what is looked up in them, and the watches."""

from __future__ import annotations

import asyncio
import multiprocessing

import cloudpickle
import pytest
from cell_model import PATIENCE, Held, none, seeded
from model import run_terms
from run_model import begin_and_end, check_indexes, content
from run_specs import log

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.errors import Refused
from nucell.run import Run, Runs, begin, end, run
from nucell.store import EXITS, GOING, ROOT, Store, init_store


pytestmark = pytest.mark.timeout(120)

BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)
WAYS = pytest.mark.parametrize("how", ["sync", "async"])

EVERYTHING = kv.atomic(nu.Tuple.of(Store.runs, Store.run_content, Store.indexes.runs))

STATES = (GOING, *EXITS)


# --- the lookups ---


@BOTH
@WAYS
@pytest.mark.parametrize("seed", range(4))
async def test_each_finds_what_a_scan_finds_and_in_order(cells, read, seed):
    past = begin_and_end(cells, seeded(seed), size=10 + 15 * seed)
    records, contents, indexes = await read(EVERYTHING)
    check_indexes(records, contents, indexes)
    assert contents == past.contents()
    made = {record[0] for record in past.records.values()}
    for lookup, keys in {
        "by_cell": {*made, ROOT, "nope", ""},
        "by_spec": {"running.say", "running.kinds", "running.nope", ""},
        "by_state": {*STATES, "nope", ""},
    }.items():
        for key in keys:
            found = await read(getattr(Runs, lookup)(key).to_list())
            assert found == getattr(past, lookup)(key), f"{lookup} {key} in\n{past}"
        assert await read(getattr(Runs, lookup)(nu.NullForm()).to_list()) == []
    assert await read(Runs.tops().to_list()) == past.tops()
    states = Runs.of(list(past.records)).map(lambda run: run.state)
    assert await read(states.to_list()) == [record[2] for record in past.records.values()]
    # On from what is found, as from any.
    below = Runs.by_state(GOING).top().descendants()
    going = past.by_state(GOING)
    assert await read(below.to_list()) == past.of_many("below", past.of_many("top", going))


@BOTH
@WAYS
async def test_before_the_first_run_nothing_is_found(cells, read):
    for some in (Runs.tops(), Runs.by_cell(ROOT), Runs.by_spec("a.b"), Runs.by_state(GOING)):
        assert await read(some.to_list()) == []
        assert await read(some.exists()) is False
        assert none(await read(some.last().error)) is None
    assert none(await read(Run.from_id("nope").state)) is None


@BOTH
async def test_a_run_goes_from_going_to_how_it_ended(cells, runs):
    here = nu.List.of(*(Runs.by_state(state).count() for state in STATES))
    ends = runs.does("ends", log(here))
    fails = runs.does("fails", nu.Raise("x"))
    parks = runs.does("parks", log(here) >> nu.Park())
    await runs.run(ends)
    with pytest.raises(RuntimeError):
        await runs.run(fails)
    with runs.meanwhile(run(parks)) as task:
        await runs.until(lambda: len(runs.said) == 2)
        going = Runs.by_state(GOING).map(lambda run: run.cell.path())
        assert await cells.run(going.to_list()) == ["/parks"]
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    assert runs.said == [[1, 0, 0, 0], [1, 1, 1, 0]]
    assert await cells.run(here) == [0, 1, 1, 1]
    check_indexes(*await cells.run(EVERYTHING))


async def test_an_end_that_is_refused_moves_nothing(cells):
    id = cells.made(begin, ROOT)
    for refused in (end(id, "fine"), end(id, "ok", error="x"), end(id, GOING)):
        with pytest.raises(Refused):
            await cells.run(refused)
    await cells.run(end(id, "ok"))
    with pytest.raises(Refused):
        await cells.run(end(id, "failed"))
    assert await cells.run(Runs.by_state("ok").to_list()) == [id]
    check_indexes(*await cells.run(EVERYTHING))


# --- the watches ---


@BOTH
async def test_each_watch_hears_who_comes_and_goes(cells):
    """All are open before anything is in the row they are on."""
    a, b = (cells.made(add, ROOT, name, **content("say")) for name in "ab")
    heard = {}
    for name, watch in {
        "tops": Runs.on_tops_change(),
        "cell a": Runs.on_by_cell_change(a),
        "spec": Runs.on_by_spec_change("running.say"),
        "other spec": Runs.on_by_spec_change("running.kinds"),
        **{state: Runs.on_by_state_change(state) for state in STATES},
    }.items():
        heard[name] = []
        await cells.listen(watch, heard[name].append)

    async def told(change=None):
        """What each was told of ``change``, by run. Without one, since the last time."""
        if change is not None:
            await cells.run(change)
        cells.settle()
        got = {name: set(ids) for name, ids in heard.items() if ids}
        for ids in heard.values():
            ids.clear()
        return got

    one = cells.made(begin, a)
    assert await told() == {name: {one} for name in ("tops", "cell a", "spec", GOING)}
    two = cells.made(begin, b, parent=one)
    assert await told() == {name: {two} for name in ("spec", GOING)}
    bare = cells.made(begin, ROOT)
    assert await told() == {name: {bare} for name in ("tops", GOING)}
    for id, exit in zip((one, two, bare), EXITS, strict=True):
        assert await told(end(id, exit)) == {GOING: {id}, exit: {id}}
    with pytest.raises(Refused):
        await cells.run(end(one, "ok"))
    assert await told() == {}
    await cells.run(Cell.from_id(b).set_content(**content("kinds")))
    three = cells.made(begin, b)
    assert await told() == {name: {three} for name in ("tops", "other spec", GOING)}


@BOTH
async def test_a_program_keeps_up_with_what_is_going(cells):
    """A level flow on a row that isn't there yet."""
    going = Runs.by_state(GOING)
    keeps = nu.Reconcile(Runs.on_by_state_change(GOING), Held.log.set(going.to_list()))
    task = asyncio.create_task(cells.run(keeps))

    async def until(ids):
        while cells.held.get("log") != ids:
            assert not task.done(), task.result()
            await asyncio.sleep(0.002)

    try:
        ids = [cells.made(begin, ROOT) for _ in range(3)]
        await asyncio.wait_for(until(ids), PATIENCE)
        await cells.run(end(ids[1], "ok"))
        await asyncio.wait_for(until([ids[0], ids[2]]), PATIENCE)
    finally:
        task.cancel()


# --- side by side, and what it costs ---


def test_two_that_begin_write_no_key_of_each_other(traced):
    """So no two writers wait for one row, or lose to each other, once the rows are there."""
    a = Cell.from_path("/a")
    traced.trace(
        add(ROOT, "a", **content("say")) >> begin(a) >> begin(a, parent=Runs.tops().last())
    )
    for op in (begin(a), begin(a, parent=Runs.tops().last())):
        traced.trace(op)
        first = traced.written
        traced.trace(op)
        assert first
        assert not first & traced.written


def test_a_run_costs_the_same_after_many(traced):
    """To begin and to end one, whatever ran before."""
    a = Cell.from_path("/a")
    traced.trace(add(ROOT, "a", **content("say")) >> begin(a))
    last = Runs.by_state(GOING).last()

    def cost():
        calls = []
        for op in (begin(a), begin(a, parent=Runs.tops().first()), end(last, "ok")):
            traced.trace(op)
            calls.append(traced.calls)
        return calls

    cost()
    before = cost()
    traced.trace(kv.atomic(nu.ForRangeDo(0, 300, lambda _: begin(a))))
    traced.trace(kv.atomic(Runs.by_state(GOING).each(lambda run: end(run, "ok"))))
    traced.trace(begin(a))
    cost()
    after = cost()
    assert all(now <= was * 1.2 for was, now in zip(before, after, strict=True)), (before, after)


async def test_processes_that_begin_and_end_at_once_leave_every_index_right(open_store, tmp_path):
    spawn = multiprocessing.get_context("spawn")
    a = Cell.from_path("/a")
    line = begin(a, into=Held.id) >> begin(a, parent=Held.id) >> end(Held.id, "ok")
    terms = [nu.let(Held, line, id="", text="", log=nu.List.of())] * 20
    with open_store("sqlite", "shared") as system:
        await system.run(init_store() >> add(ROOT, "a", **content("say")))
        together, results = spawn.Barrier(4), spawn.Queue()
        args = str(tmp_path / "shared"), cloudpickle.dumps(terms), together, results
        processes = [spawn.Process(target=run_terms, args=args, daemon=True) for _ in range(4)]
        for process in processes:
            process.start()
        for _ in processes:
            raised = await asyncio.to_thread(results.get, timeout=90)
            assert not any(raised), raised
        for process in processes:
            process.join(30)
        check_indexes(*await system.run(EVERYTHING))
        states = nu.List.of(*(Runs.by_state(state).count() for state in STATES))
        assert await system.run(states) == [80, 80, 0, 0]
        assert await system.run(Runs.tops().children().count()) == 80
