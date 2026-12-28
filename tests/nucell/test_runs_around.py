"""Going from one run to the ones around it, and from many as from one, against a plain tree."""

from __future__ import annotations

import pytest
from cell_model import TO_MANY, TO_ONE, Held, none, seeded
from run_model import begin_and_end, content

import nu
import nustd.kv as kv
from nucell.cell import Cell, Cells, add
from nucell.errors import Missing
from nucell.run import Run, Runs, begin, end
from nucell.store import ROOT


BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)
WAYS = pytest.mark.parametrize("how", ["sync", "async"])


@pytest.fixture
def ids(cells):
    """The runs by name, each of the cell with the first letter of it::

    a           failed
    ├── b1      ok
    │   └── c1  going
    └── b2      going
    a2          going
    """
    ids = {name: cells.made(add, ROOT, name, **content("say")) for name in "ABC"}
    for name, parent in (("a", None), ("b1", "a"), ("c1", "b1"), ("a2", None), ("b2", "a")):
        ids[name] = cells.made(begin, ids[name[0].upper()], parent=ids.get(parent))
    cells.run_sync(end(ids["b1"], "ok") >> end(ids["a"], "failed", error="why"))
    return ids


# --- walks and questions ---


@BOTH
@WAYS
@pytest.mark.parametrize("seed", range(4))
async def test_every_walk_and_question_on_random_runs(cells, read, seed):
    rng = seeded(seed)
    past = begin_and_end(cells, rng, size=6 + 8 * seed)
    ids = list(past.records)
    for id in rng.sample(ids, 6):
        run, said = Run.from_id(id), f"seed {seed}, from {id} in\n{past}"
        for step in TO_ONE:
            assert none(await read(getattr(run, step)())) == getattr(past, step)(id), (step, said)
        for step in TO_MANY:
            found = await read(getattr(run, step)().to_list())
            assert found == getattr(past, step)(id), (step, said)
        for depth in (None, -1, 0, 1, 2, 3, 99):
            found = await read(run.descendants(depth).to_list())
            assert found == past.descendants(id, depth), (depth, said)
        assert await read(run.is_top()) is past.is_top(id), said
        for other in rng.sample(ids, 4):
            assert await read(run.contains(other)) is past.contains(id, other), (other, said)
            assert await read(run.is_before(other)) is past.is_before(id, other), (other, said)


@BOTH
@WAYS
@pytest.mark.parametrize("seed", range(4))
async def test_any_chain_on_random_runs(cells, read, seed):
    """Some runs, then up to four steps, each a walk, a test or a union."""
    rng = seeded(seed)
    past = begin_and_end(cells, rng, size=6 + 8 * seed)
    ids = list(past.records)

    def link(chain, found):
        kinds = ("walk", "walk", "depth", "function", "runs", "union")
        kind, away = rng.choice(kinds), rng.random() < 0.5
        other = rng.choices(ids, k=2)
        if kind == "walk":
            step = rng.choice(TO_ONE + TO_MANY)
            return getattr(chain, step)(), past.of_many(step, found), step
        if kind == "depth":
            depth = rng.randrange(4)
            return (
                chain.descendants(depth=depth),
                past.of_many("descendants", found, depth),
                f"{depth} levels",
            )
        if kind == "union":
            return chain.union(other), list(dict.fromkeys(found + other)), f"union {other}"
        test, fit = {
            "function": (lambda run: run.exit == "ok", lambda id: past.records[id][2] == "ok"),
            "runs": (Runs.of(other), lambda id: id in other),
        }[kind]
        kept = [id for id in found if fit(id) is not away]
        return (chain.exclude if away else chain.filter)(test), kept, f"{kind} {away} {other}"

    for _ in range(10):
        start = rng.choices(ids, k=3)
        chain, found, said = Runs.of(start), list(dict.fromkeys(start)), [f"from {start}"]
        for _ in range(rng.randrange(1, 5)):
            chain, found, step = link(chain, found)
            said.append(step)
        said = f"seed {seed}: {', '.join(said)} in\n{past}"
        assert await read(chain.to_list()) == found, said
        assert await read(chain.count()) == len(found), said
        assert await read(chain.exists()) is bool(found), said
        assert none(await read(chain.first())) == (found[0] if found else None), said
        assert none(await read(chain.last())) == (found[-1] if found else None), said
        assert none(await read(chain.nth(1))) == (found[1] if len(found) > 1 else None), said
        cells_of = await read(chain.map(lambda run: run.cell).to_list())
        assert cells_of == [past.records[id][0] for id in found], said


@WAYS
async def test_from_no_run_there_is_nowhere_to_go(ids, read):
    for gone in (Run.from_id("nope"), Run.from_id(ids["a"]).parent(), Run.from_id(ids["A"])):
        for step in TO_ONE:
            assert none(await read(getattr(gone, step)())) is None
        for step in TO_MANY:
            assert await read(getattr(gone, step)().to_list()) == []
        assert await read(gone.is_top()) is False
        for one, other in ((gone, ids["a"]), (Run.from_id(ids["a"]), gone), (gone, gone)):
            assert await read(one.contains(other)) is False
            assert await read(one.is_before(other)) is False
    given = Runs.of("nope", ids["A"], Run.from_id("nope"), ids["b1"], [ids["a"], ids["b1"]])
    assert await read(given.to_list()) == [ids["b1"], ids["a"]]


async def test_a_test_is_a_function_or_some_runs(cells, ids):
    """There is no selector for runs."""
    some = Runs.of(ids["a"], ids["b1"])
    assert await cells.run(some.filter([ids["b1"], "nope"]).to_list()) == [ids["b1"]]
    for test in ("ok", nu.Str("ok"), Cell.from_id(ids["A"]), Cells.tops(), 3):
        for keep in (some.filter, some.exclude):
            with pytest.raises(TypeError, match="a test is a function, a Run or some to be one"):
                keep(test)


# --- functions in functions ---


@BOTH
@WAYS
async def test_each_function_has_its_own_run(ids, read):
    top = Runs.of(ids["a"], ids["a2"])
    two = top.map(lambda a: a.children().map(lambda b: a.id + b.id + a.id).to_list())
    a, b1, b2, c1 = (ids[name] for name in ("a", "b1", "b2", "c1"))
    assert await read(two.to_list()) == [[a + b1 + a, a + b2 + a], []]
    three = top.map(
        lambda a: a.children().map(
            lambda b: b.children().map(lambda c: a.id + b.id + c.id + b.id + a.id)
        )
    )
    assert await read(three.flatten().flatten().to_list()) == [a + b1 + c1 + b1 + a]
    kept = top.filter(
        lambda a: (
            a.children()
            .filter(lambda b: b.children().filter(lambda c: a.contains(c)).exists())
            .exists()
        )
    )
    assert await read(kept.to_list()) == [a]


@BOTH
@WAYS
async def test_cells_and_runs_in_the_functions_of_each_other(ids, read):
    """Two and three deep. Each still reads all that is around it."""
    below = Cell.from_id(ROOT).children()
    of_cells = below.map(
        lambda cell: Runs.by_cell(cell).map(lambda run: cell.name + run.cell.name).to_list()
    )
    assert await read(of_cells.to_list()) == [["AA", "AA"], ["BB", "BB"], ["CC"]]
    of_runs = Runs.of(ids["a"], ids["c1"]).map(
        lambda run: (
            run.cell.siblings()
            .map(
                lambda cell: (
                    Runs.by_cell(cell)
                    .filter(lambda other: run.contains(other))
                    .map(lambda other: run.cell.name + cell.name + other.cell.name)
                    .to_list()
                )
            )
            .to_list()
        )
    )
    assert await read(of_runs.to_list()) == [[["ABB", "ABB"], ["ACC"]], [[], []]]
    three = below.map(
        lambda cell: Runs.by_cell(cell).map(
            lambda run: Cells.of(run.cell).map(lambda same: cell.name + run.id + same.name)
        )
    )
    found = [
        name[0].upper() + ids[name] + name[0].upper() for name in ("a", "a2", "b1", "b2", "c1")
    ]
    assert await read(three.flatten().flatten().to_list()) == found


@WAYS
async def test_each_may_begin_and_end_runs(ids, read):
    """All are found before the first is done."""
    going = Runs.by_cell(ids["B"]).union(ids["a2"]).filter(lambda run: run.exit.is_null())
    await read(going.each(lambda run: end(run, "ok") >> begin(run.cell, parent=run)))
    made = Runs.of(ids["b2"], ids["a2"]).children()
    assert await read(made.map(lambda run: run.cell).to_list()) == [ids["B"], ids["A"]]
    assert await read(made.parent().map(lambda run: run.exit).to_list()) == ["ok", "ok"]


# --- watches ---


@BOTH
async def test_a_watch_of_children_hears_each_that_is_started(cells, ids):
    heard = []
    await cells.listen(Run.from_id(ids["c1"]).on_children_change(), heard.append)
    cells.made(begin, ROOT, parent=ids["b1"])
    await cells.run(end(ids["c1"], "ok"))
    cells.settle()
    assert heard == []
    made = {cells.made(begin, ROOT, parent=ids["c1"]) for _ in range(3)}
    cells.settle()
    assert set(heard) == made


async def test_a_watch_on_what_is_not_there_is_missing(cells, ids):
    for watch, why in (
        (Run.from_id("nope").on_children_change(), "no run nope"),
        (Run.from_id(ids["a"]).parent().on_change(), f"no run above {ids['a']}, which has no"),
        (Runs.on_by_cell_change(Cell.from_path("/nope")), "no cell at /nope: no nope in root"),
    ):
        with pytest.raises(Missing, match=why):
            await cells.run(watch)


@pytest.mark.parametrize("what", ["cell", "spec", "state"])
async def test_a_watch_by_nothing_is_missing_and_by_what_nobody_has_is_not(cells, what):
    watch = getattr(Runs, f"on_by_{what}_change")
    with pytest.raises(Missing, match=f"no {what} "):
        await cells.run(watch(nu.NullForm()))
    await cells.listen(watch("nope"), print)


# --- one state ---


@BOTH
async def test_in_an_atomic_all_of_it_sees_what_was_written(cells, ids):
    begun = begin(ids["A"], parent=ids["c1"], into=Held.id)
    line = Run.from_id(Held.id).ancestors().to_list()
    await cells.run(kv.atomic(begun >> Held.log.set(line)))
    assert await cells.run(Held.log) == [ids["c1"], ids["b1"], ids["a"]]
    await cells.run(kv.atomic(begun >> Held.log.set(Runs.by_cell(ids["A"]).to_list())))
    assert await cells.run(Held.log.len()) == 4


@BOTH
async def test_a_loop_over_runs_may_begin_more(cells, ids):
    """It goes on with what was there when it started."""
    again = nu.ForEachDo(Runs.by_cell(ids["A"]), lambda run: begin(ids["A"], parent=run))
    await cells.run(again)
    assert await cells.run(Runs.by_cell(ids["A"]).count()) == 4
