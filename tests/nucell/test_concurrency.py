"""Many writers on one sqlite store: as tasks, as threads and as processes."""

from __future__ import annotations

import asyncio
import multiprocessing
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING

import cloudpickle
import pytest
from model import hang, run_terms

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, make
from nucell.errors import Exists, Missing, NucellError, Refused
from nucell.store import ROOT, init_store


if TYPE_CHECKING:
    from collections.abc import Callable


pytestmark = pytest.mark.timeout(120)

#: How often each race is run. Every round has a parent of its own.
ROUNDS = 6

SPAWN = multiprocessing.get_context("spawn")


# --- the ways to run terms at once: each gets rounds of terms and returns what each one raised ---


async def as_tasks(system, path, rounds):
    async def outcome(term):
        try:
            await nu.arun(term, system.ctx)
        except Exception as error:
            return error

    return [await asyncio.gather(*map(outcome, terms)) for terms in rounds]


async def as_threads(system, path, rounds):
    raised = [[None] * len(terms) for terms in rounds]
    together = threading.Barrier(len(rounds[0]), timeout=30)

    def work(n):
        for round, terms in enumerate(rounds):
            together.wait()
            try:
                nu.run(terms[n], system.ctx)
            except Exception as error:
                raised[round][n] = error

    threads = [threading.Thread(target=work, args=(n,)) for n in range(len(rounds[0]))]
    for thread in threads:
        thread.start()
    for thread in threads:
        await asyncio.to_thread(thread.join)
    return raised


async def as_processes(system, path, rounds):
    together = SPAWN.Barrier(len(rounds[0]))
    lines = [(terms, SPAWN.Queue()) for terms in zip(*rounds, strict=True)]
    processes = [
        SPAWN.Process(
            target=run_terms, args=(path, cloudpickle.dumps(terms), together, results), daemon=True
        )
        for terms, results in lines
    ]
    for process in processes:
        process.start()
    raised = [await asyncio.to_thread(results.get, timeout=90) for _, results in lines]
    for process in processes:
        process.join(30)
    return list(zip(*raised, strict=True))


WAYS = {"tasks": as_tasks, "threads": as_threads, "processes": as_processes}


# --- the races ---


@dataclass
class Race:
    """What runs at once under a parent ``p`` with the cells ``a``, ``b``, ``c`` and a loose ``x``."""

    #: The terms, given a function from a name to its cell.
    terms: Callable
    #: How many go through.
    winners: int
    #: What the others raise.
    error: type[Exception] | None = None
    #: The names under ``p`` afterwards, as one of these trees.
    trees: tuple[dict, ...] = ()


def count_up(cell):
    counted = nu.int(cell.attributes.get_item("n", 0)) + 1
    return Cell.from_id(cell).set_attribute("n", counted)


RACES = {
    "adding one name": Race(
        lambda cell: [add(cell("p"), "new") for _ in range(4)],
        winners=1,
        error=Exists,
        trees=({"a": {}, "b": {}, "c": {}, "new": {}},),
    ),
    "taking one name in different ways": Race(
        lambda cell: [
            add(cell("p"), "x"),
            cell("p").prepend(cell("x")),
            cell("a").set_name("x"),
            cell("b").set_name("x"),
        ],
        winners=1,
        error=Exists,
        trees=(
            {"a": {}, "b": {}, "c": {}, "x": {}},
            {"x": {}, "a": {}, "b": {}, "c": {}},
            {"x": {}, "b": {}, "c": {}},
            {"a": {}, "x": {}, "c": {}},
        ),
    ),
    "two moves that make a cycle": Race(
        lambda cell: [cell("b").append(cell("a")), cell("a").append(cell("b"))],
        winners=1,
        error=Refused,
        trees=({"b": {"a": {}}, "c": {}}, {"a": {"b": {}}, "c": {}}),
    ),
    "three moves that make a cycle": Race(
        lambda cell: [
            cell("b").append(cell("a")),
            cell("c").append(cell("b")),
            cell("a").append(cell("c")),
        ],
        winners=2,
        error=Refused,
        trees=({"c": {"b": {"a": {}}}}, {"a": {"c": {"b": {}}}}, {"b": {"a": {"c": {}}}}),
    ),
    "detach against append": Race(
        lambda cell: [
            cell("a").detach(),
            cell("b").append(cell("a")),
            cell("a").detach(),
            cell("c").append(cell("a")),
        ],
        winners=4,
        trees=(
            {"b": {}, "c": {}},
            {"b": {"a": {}}, "c": {}},
            {"b": {}, "c": {"a": {}}},
        ),
    ),
    "a cell under one that is taken out": Race(
        lambda cell: [cell("a").detach(), add(cell("a"), "new"), cell("a").append(cell("b"))],
        winners=3,
        trees=({"c": {}},),
    ),
    "one cell given different specs": Race(
        lambda cell: [
            cell("a").set_content("x.one", "1"),
            cell("a").set_content("x.two", "1"),
            cell("a").set_content("x.one", "2", "{}"),
            cell("a").set_content("x", "1"),
        ],
        winners=3,
        error=Refused,
        trees=({"a": {}, "b": {}, "c": {}},),
    ),
}


async def rounds_of_cells(system):
    """The ids of each round, by name."""
    rounds = []
    for number in range(ROUNDS):
        parent = await system.made(add, ROOT, f"p{number}")
        ids = {name: await system.made(add, parent, name) for name in "abc"}
        loose = await system.made(make)
        await system.run(Cell.from_id(loose).set_name("x"))
        rounds.append({"p": parent, "x": loose, **ids})
    return rounds


@pytest.fixture
def store(open_store, tmp_path):
    with open_store("sqlite", "shared") as system:
        yield system, str(tmp_path / "shared")


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("race", RACES)
async def test_a_race_has_its_winners_and_the_rest_are_refused(store, race, way):
    (system, path), race = store, RACES[race]
    await system.run(init_store())
    rounds = await rounds_of_cells(system)
    terms = [race.terms(lambda name, ids=ids: Cell.from_id(ids[name])) for ids in rounds]
    for raised in await WAYS[way](system, path, terms):
        lost = [type(error) for error in raised if error]
        assert lost == [race.error] * (len(raised) - race.winners), raised
    tree = await system.tree()
    for number in range(ROUNDS):
        assert tree[f"p{number}"] in race.trees


@pytest.mark.parametrize("way", WAYS)
async def test_writers_of_one_cell_do_not_undo_each_other(store, way):
    """Each sets an attribute of its own, and all count one up, from what is there then."""
    system, path = store
    await system.run(init_store() >> add(ROOT, "a"))
    a = Cell.from_path("/a")
    rounds = [
        [a.set_attribute(f"w{n}-{number}", n) >> count_up(a) for n in range(4)]
        for number in range(ROUNDS)
    ]
    raised = await WAYS[way](system, path, rounds)
    assert not any(error for errors in raised for error in errors)
    own = {f"w{n}-{number}": n for n in range(4) for number in range(ROUNDS)}
    assert await system.run(a.attributes) == own | {"n": 4 * ROUNDS}
    await system.stored()


@pytest.mark.parametrize("way", WAYS)
async def test_a_new_system_opened_by_many_at_once_gets_one_root(store, way):
    system, path = store
    ((*raised,),) = await WAYS[way](system, path, [[init_store()] * 4])
    assert raised == [None] * 4
    assert set((await system.stored())["cells"]) == {ROOT}


async def test_a_mix_of_changes_from_everywhere_keeps_the_store_whole(store):
    """Threads and processes on ten cells, while another reads: it never sees half a change."""
    system, path = store
    await system.run(init_store())
    ids = [await system.made(add, ROOT, f"n{n}") for n in range(10)]

    def line(n):
        for number in range(15):
            cell, other = ids[(n + number) % 10], ids[(3 * n + 7 * number) % 10]
            yield (
                Cell.from_id(other).prepend(cell),
                Cell.from_id(ROOT).append(cell),
                Cell.from_id(cell).detach(),
                Cell.from_id(cell).set_name(f"n{number % 4}"),
                kv.atomic(
                    Cell.from_id(ROOT).append(cell)
                    >> add(cell, "x")
                    >> Cell.from_id(other).detach()
                ),
            )[(n + number) % 5]

    rounds = [list(zip(*map(line, range(at, at + 3)), strict=True)) for at in (0, 3)]
    writers = asyncio.gather(
        as_threads(system, path, rounds[0]), as_processes(system, path, rounds[1])
    )
    while not writers.done():
        await system.stored()
        await asyncio.sleep(0.01)
    by_threads, by_processes = await writers
    raised = [error for errors in [*by_threads, *by_processes] for error in errors if error]
    assert all(isinstance(error, NucellError) for error in raised), raised
    assert not any(isinstance(error, Missing) for error in raised)
    await system.stored()


# --- cut off in the middle ---


HALF = add(ROOT, "half") >> Cell.from_path("/b").append(Cell.from_path("/a"))


async def test_a_process_killed_in_the_middle_leaves_nothing_of_the_change(store, tmp_path):
    system, path = store
    await system.run(init_store() >> add(ROOT, "a") >> add(ROOT, "b"))
    before, flag = await system.stored(), tmp_path / "in-the-middle"
    stuck = kv.atomic(HALF >> nu.IfDo(hang(str(flag)), nu.Noop()) >> Cell.from_path("/b").detach())
    args = path, cloudpickle.dumps([stuck]), SPAWN.Barrier(1), SPAWN.Queue()
    process = SPAWN.Process(target=run_terms, args=args, daemon=True)
    process.start()
    while not flag.exists():
        assert process.is_alive()
        await asyncio.sleep(0.02)
    process.kill()
    process.join(30)
    assert await system.stored() == before
    await system.run(add(ROOT, "after"))
    assert list(await system.tree()) == ["a", "b", "after"]


async def test_a_task_cancelled_in_the_middle_leaves_nothing_of_the_change(store):
    system, _ = store
    await system.run(init_store() >> add(ROOT, "a") >> add(ROOT, "b"))
    before, reached = await system.stored(), asyncio.Event()

    @nu.host
    def Reached():  # noqa: N802
        reached.set()
        return True

    stuck = kv.atomic(HALF >> nu.IfDo(Reached(), nu.Noop()) >> nu.Delay(600))
    task = asyncio.create_task(system.run(stuck))
    await reached.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await system.stored() == before
    await system.run(add(ROOT, "after"))
    assert list(await system.tree()) == ["a", "b", "after"]
