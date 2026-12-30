"""A part of many: the first so many, the next ones, from the end, and how little of the store that reads."""

from __future__ import annotations

from random import Random

import cloudpickle
import pytest
from cell_model import grow, none, seeded
from model import STORES, part, play, random_steps
from run_model import begin_and_end

import nu
import nustd.kv as kv
from nucell.cell import Cell, Cells, add
from nucell.errors import Missing
from nucell.run import Run, Runs, begin, end
from nucell.store import EXITS, GOING, ROOT


pytestmark = pytest.mark.timeout(120)

BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)
WAYS = pytest.mark.parametrize("how", ["sync", "async"])
SQLITE = pytest.mark.parametrize("cells", ["sqlite"], indirect=True)

ROOT_CELL = Cell.from_id(ROOT)


def web(c):
    return c.cls.contains("web")


async def pages(read, some, size, **how):
    """All that ``some`` gives, asked for a few at a time, each time after the last one."""
    found, last = [], None
    while got := await read(some(after=last, **how).take(size).to_list()):
        assert len(got) <= size
        found, last = found + got, got[-1]
    return found


# --- against the spec ---


@BOTH
@WAYS
@pytest.mark.parametrize("seed", range(3))
async def test_a_few_at_a_time_give_all_cells_once_and_in_order(cells, read, seed):
    rng = seeded(seed)
    tree = grow(cells, rng, size=30)
    tops = sorted(id for id in tree.cells if tree.is_top(id))
    webs = sorted(tree.with_class(list(tree.cells), ["web"]))
    rows = [(Cell.from_id(id).children, tree.children(id)) for id in tree.cells]
    by_class = lambda **how: Cells.by_class("web", **how)  # noqa: E731
    for some, ids in [*rows, (Cells.tops, tops), (by_class, webs)]:
        for reverse, spec in ((False, ids), (True, ids[::-1])):
            size = rng.randrange(1, 4)
            many = some(reverse=reverse)
            assert await pages(read, some, size, reverse=reverse) == spec
            assert await read(many.to_list()) == spec
            assert await read(many.take(size).to_list()) == spec[:size]
            assert none(await read(many.last())) == (spec[-1] if spec else None)
            is_web = [id for id in spec if "web" in tree.cells[id][1]]
            assert await read(many.filter(web).take(size).to_list()) == is_web[:size]
            assert none(await read(many.filter(web).last())) == (is_web[-1] if is_web else None)
            if spec:
                past = some(after=spec[0], reverse=reverse)
                assert none(await read(past.last())) == (spec[-1] if spec[1:] else None)
                left = past.exclude(spec[::2]).take(size)
                assert await read(left.to_list()) == spec[1::2][:size]


@BOTH
@WAYS
async def test_a_few_at_a_time_give_all_runs_once_and_in_order(cells, read):
    past = begin_and_end(cells, seeded(1), size=40)

    def by(lookup, word):
        return lambda **how: getattr(Runs, lookup)(word, **how), getattr(past, lookup)(word)

    for some, ids in (
        (Runs.tops, past.tops()),
        *(by("by_cell", cell) for cell in {record[0] for record in past.records.values()}),
        *(by("by_spec", spec) for spec in ("running.say", "running.kinds")),
        *(by("by_state", state) for state in (GOING, *EXITS)),
        *((Run.from_id(id).children, past.children(id)) for id in past.records),
    ):
        assert await pages(read, some, 3) == ids
        assert await pages(read, some, 3, reverse=True) == ids[::-1]


@pytest.mark.parametrize("store", STORES)
@pytest.mark.parametrize("how", ["sync", "async"])
async def test_going_on_while_cells_come_go_and_move(open_store, store, how):
    """Each time after the last one of what was read some changes ago."""
    random = Random(f"parts-{store}-{how}")  # noqa: S311
    seen = {"gone": 0, "there": 0}

    with open_store(store, sync=how == "sync") as system:
        cursors = {}

        async def then(model):
            ids = system.memory["ids"]
            webs = sorted(ids[cell] for cell, facts in model.cells.items() if "web" in facts["cls"])
            tops = sorted(ids[cell] for cell in model.cells if model.parent(cell) is None)
            for row, some, now, by_id in (
                *(
                    (cell, Cell.from_id(ids[cell]).children, [ids[c] for c in below], False)
                    for cell, below in [*model.children.items()][:5]
                ),
                ("tops", Cells.tops, tops, True),
                ("web", lambda **how: Cells.by_class("web", **how), webs, True),
            ):
                reverse, limit = random.random() < 0.5, random.randrange(1, 4)
                after = cursors.get(row)
                due = part(now, limit, after, by_id=by_id, reverse=reverse)
                term = some(after=after, reverse=reverse).take(limit).to_list()
                if due is None:
                    seen["gone"] += 1
                    with pytest.raises(Missing, match=f"no cell {after} among these"):
                        await system.run(term)
                else:
                    seen["there"] += after is not None
                    assert await system.run(term) == due, (row, after, reverse)
                if due is None or random.random() < 0.5:
                    cursors[row] = due[-1] if due else None

        await play(random_steps(random, 150), system, then)
    assert seen["gone"] > 1
    assert seen["there"] > 25


# --- what can and can't be asked ---


@pytest.fixture
def row(cells):
    """The ids of ``/n0`` to ``/n5``, the odd ones with ``web`` in their class."""
    return [cells.made(add, ROOT, f"n{n}", cls=["web"] * (n % 2)) for n in range(6)]


@WAYS
async def test_the_first_the_next_and_whether_there_are_more(row, read):
    children, second = ROOT_CELL.children, Cell.from_path("/n1")
    for some, found in (
        (children().take(4), row[:4]),
        (children(after=children().take(4).last()).take(4), row[4:]),
        (children(reverse=True).take(2), [row[5], row[4]]),
        (children(after=row[4], reverse=True).take(2), [row[3], row[2]]),
        (children().take(None), row),
        (children().take(0), []),
        (children().take(nu.Int(1) + 1), row[:2]),
        (children(after=None), row),
        (children(after=nu.Literal(None)), row),
        (children(after=second), row[2:]),
        (children(after=second.next().id, reverse=nu.Int(1) == 1), [row[1], row[0]]),
        (Cell.from_path("/nope").children(after=second), []),
        (Cells.by_class("nope", after=second), []),
        (ROOT_CELL.descendants().take(2), row[:2]),
        (Cells.of(row[::-1]).take(2), [row[5], row[4]]),
    ):
        assert await read(some.to_list()) == found
        assert await read(some.reversed().to_list()) == found[::-1]
        assert none(await read(some.last())) == (found[-1] if found else None)
        assert await read(some.exists()) is bool(found)
    with pytest.raises(ValueError, match="islice"):
        await read(children().take(-1).to_list())


@WAYS
async def test_after_one_that_moved_left_or_never_was(cells, row, read):
    children = ROOT_CELL.children
    await read(ROOT_CELL.append(row[1]))
    assert await read(children(after=row[1]).to_list()) == []
    assert none(await read(children(after=row[1]).last())) is None
    await read(Cell.from_id(row[0]).append(row[2]))
    for gone, said in ((row[2], row[2]), ("nope", "nope"), (Cell.from_path("/nope"), "nope")):
        for reverse in (False, True):
            some = children(after=gone, reverse=reverse)
            for term in (some.take(2).to_list(), some.filter(web).to_list(), some.last()):
                with pytest.raises(Missing, match=said):
                    await read(term)
    # In the order of their ids one that is gone still says where to go on.
    webs = sorted(row[1::2])
    await read(Cell.from_id(webs[0]).remove_class("web"))
    assert await read(Cells.by_class("web", after=webs[0]).to_list()) == webs[1:]


async def test_a_run_that_ended_is_not_among_the_going_ones(cells):
    past = begin_and_end(cells, seeded(2), size=20)
    first = past.by_state(GOING)[0]
    going = Runs.by_state(GOING, after=first).take(3).to_list()
    assert await cells.run(going) == past.by_state(GOING)[1:4]
    await cells.run(end(first, "ok"))
    with pytest.raises(Missing, match=f"no run {first} among these"):
        await cells.run(going)


@WAYS
async def test_a_part_goes_on_like_any_cells(cells, row, read):
    children = ROOT_CELL.children
    names = children(reverse=True).filter(web).take(2).map(lambda c: c.name)
    assert await read(kv.atomic(names.to_list())) == ["n5", "n3"]
    assert await read(children().take(3).filter(web).to_list()) == [row[1]]
    nexts = children().take(2).map(lambda a: children(after=a).first().name)
    assert await read(nexts.to_list()) == ["n1", "n2"]
    await read(children().take(2).detach())
    assert await read(children().to_list()) == row[2:]


@BOTH
@WAYS
async def test_in_an_atomic_it_sees_what_was_written_before_it(cells, row, read):
    def two(last: nu.Ref) -> nu.Nu:
        after = ROOT_CELL.children(after=Cell.from_path("/n1")).take(2)
        return add(last, "x", first=True) >> Cell(last).append(after.to_list())

    await read(kv.atomic(nu.let(two, last=row[5])))
    assert await read(ROOT_CELL.children().to_list()) == [row[0], row[1], row[4], row[5]]
    names = Cell.from_id(row[5]).children().map(lambda c: c.name)
    assert await read(names.to_list()) == ["x", "n2", "n3"]


# --- what is read ---


@SQLITE
@WAYS
async def test_of_a_row_no_more_is_read_than_is_given(cells, read):
    """Each child is two keys in a scan of the row: its place and itself."""
    wide = Cell.from_id(cells.made(add, ROOT, "wide"))
    many = nu.ForRangeDo(0, 600, lambda n: add(wide, nu.Str("n") + nu.str(n), cls=["web"]))
    await cells.run(kv.atomic(many))
    row = await cells.run(wide.children().to_list())
    webs, middle, past = sorted(row), wide / "n300", row[300]
    for term, due in (
        (wide.children(), row),
        (wide.children(after=past), row[301:]),
        (wide.children(reverse=True), row[::-1]),
        (wide.children(after=past, reverse=True), row[:300][::-1]),
        (wide.children(after=past).filter(web), row[301:]),
        (Cells.by_class("web", after=webs[300]), webs[301:]),
        (Cells.by_class("web", reverse=True), webs[::-1]),
        (middle.next_all(), row[301:]),
        (middle.previous_all(), row[:300][::-1]),
        (wide.descendants(), row),
    ):
        for whole in (term.take(20).to_list(), kv.atomic(term.take(20).to_list())):
            cells.scanned.clear()
            assert await read(whole) == due[:20]
            assert 20 <= len(cells.scanned) < 130
    for one in (
        wide.children().last(),
        wide.children(reverse=True).last(),
        Cells.by_class("web").last(),
        wide.children(after=past).exists(),
        middle.next(),
        middle.previous(),
    ):
        cells.scanned.clear()
        await read(one)
        assert 0 < len(cells.scanned) < 15


@SQLITE
@WAYS
async def test_of_runs_no_more_is_read_than_is_given(cells, read):
    await cells.run(kv.atomic(nu.ForRangeDo(0, 300, lambda _: begin(ROOT))))
    for some in (
        Runs.tops,
        lambda **how: Runs.by_cell(ROOT, **how),
        lambda **how: Runs.by_state(GOING, **how),
    ):
        row = await cells.run(some().to_list())
        for term, due in (
            (some(after=row[150]), row[151:]),
            (some(reverse=True), row[::-1]),
            (some(after=row[150], reverse=True), row[:150][::-1]),
        ):
            cells.scanned.clear()
            assert await read(term.take(20).to_list()) == due[:20]
            assert 20 <= len(cells.scanned) < 70
        cells.scanned.clear()
        assert await read(some().last()) == row[-1]
        assert 0 < len(cells.scanned) < 15


# --- the terms ---

A, B = Cell.from_id("a"), Cell.from_id("b")

TERMS = {
    "children": A.children(after="x"),
    "children of a run": Run.from_id("a").children(reverse=True),
    "tops": Cells.tops(after=B),
    "by class": Cells.by_class("a", after=B),
    "by cell": Runs.by_cell(A, reverse=True),
    "filter": A.children(after=B).filter(web),
    "exclude some": A.children().exclude(B.children()),
    "take": A.children().filter(web).take(3),
    "last": A.children().last(),
    "next all": A.next_all(),
}


@pytest.mark.parametrize("term", TERMS.values(), ids=TERMS)
def test_all_that_a_term_is_made_of_is_a_child(term):
    """What a field holds nu doesn't see. A transform would leave it as it was."""

    def fine(value):
        if isinstance(value, dict):
            return fine([*value, *value.values()])
        if isinstance(value, (list, tuple, set, frozenset)):
            return all(map(fine, value))
        return not isinstance(value, nu.Nu) and (isinstance(value, type) or not callable(value))

    for node in nu.tree.preorder(term):
        for name, value in nu.tree.fields(node).items():
            assert fine(value), f"{type(node).__name__}.{name} holds {value!r}"
    assert nu.tree.equal(cloudpickle.loads(cloudpickle.dumps(term)), term)


@WAYS
async def test_what_is_built_from_a_changed_term_is_of_the_change(cells, row, read):
    def swap(term, old, new):
        def is_old(node):
            return isinstance(node, nu.Literal) and node.value == old

        return nu.tree.replace(term, is_old, lambda _: nu.Literal(new))

    ids = [cells.made(add, row[0], name, cls=["web"]) for name in "xyz"]
    children = swap(Cell.from_id(row[1]).children(), row[1], row[0])
    assert isinstance(children, Cells)
    for built, found in (
        (children, ids),
        (children.filter(web), ids),
        (children.take(2), ids[:2]),
        (children.reversed(), ids[::-1]),
        (swap(Cells.by_class("nope"), "nope", "web").filter(ids), sorted(ids)),
        (swap(Cell.from_id(row[0]).children(after="old"), "old", ids[0]).filter(web), ids[1:]),
    ):
        assert await read(built.to_list()) == found
        assert none(await read(Cells(built).last())) == found[-1]
    assert await read(children.last()) == ids[-1]
