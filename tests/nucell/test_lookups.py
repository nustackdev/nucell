"""Finding cells by an index of the whole store, and being told of what comes and goes there.

That every index holds what it has to is checked after each change of the random
runs, in ``test_model``. Here is what the lookups make of them.
"""

from __future__ import annotations

import asyncio
from random import Random

import pytest
from cell_model import PATIENCE, Held
from model import LISTED, STORES, listed, play, random_steps

import nu
import nustd.kv as kv
from nucell.cell import Cell, Cells, add, make
from nucell.errors import Exists, Missing, Refused
from nucell.run import Run, Runs, begin
from nucell.store import GOING, ROOT


pytestmark = pytest.mark.timeout(60)

BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)

CARD = {"cls": ["card", "web"], "attributes": {"size": 1}, "spec": "x.card", "version": "1"}

#: Each lookup by a word: the word that ``CARD`` or its name is found by.
WORDS = {"by_name": "card", "by_class": "web", "by_attribute": "size", "by_spec": "x.card"}


def by(what, word):
    return getattr(Cells, what)(word)


def on(what, word):
    return getattr(Cells, f"on_{what}_change")(word)


# --- lookups ---


@pytest.mark.parametrize("store", STORES)
@pytest.mark.parametrize("how", ["sync", "async"])
async def test_after_random_changes_a_lookup_finds_what_a_scan_does(open_store, store, how):
    with open_store(store, sync=how == "sync") as system:
        steps = random_steps(Random(f"lookups-{store}-{how}"), 150)  # noqa: S311
        await play(steps, system)
        stored = await system.stored()
        scan = listed(stored)
        assert all(scan.values())
        for what, rows in scan.items():
            for word in [*rows, "never-used"]:
                found = await system.run(by(what, word).to_list())
                assert len(set(found)) == len(found)
                assert set(found) == set(rows.get(word, {"ids": {}})["ids"]), (what, word)
        below = {id for row in stored["cell_children"].values() for id in row["ids"]}
        assert set(await system.run(Cells.tops().to_list())) == set(stored["cells"]) - below


@pytest.mark.parametrize("what", LISTED)
async def test_a_lookup_that_finds_nothing_is_empty(system, ids, what):
    gone = await system.made(make, "card", **CARD)
    cell = Cell.from_id(gone)
    empty = cell.set_name(None) >> cell.set_class([]) >> cell.set_attributes({})
    await system.run(empty >> cell.set_content("x.other", "1"))
    for word in (WORDS[what], "never", "", Cell.from_path("/nope").name):
        found = by(what, word)
        assert await system.run(found.to_list()) == []
        assert not await system.run(found.exists())
        assert await system.run(found.first().name.fallback(None)) is None


async def test_a_lookup_goes_through_the_whole_store(system, ids):
    loose = await system.made(make, "card", **CARD)
    inside = await system.made(add, loose, "card", **CARD)
    placed = await system.made(add, ids["ideas"], "card", **CARD)
    for what, word in WORDS.items():
        assert set(await system.run(by(what, word).to_list())) == {loose, inside, placed}
    assert set(await system.run(Cells.tops().to_list())) == {ROOT, loose}


async def test_what_is_found_is_like_any_cells(system, ids):
    await system.run(add(ids["ideas"], "card", **CARD) >> make("card", **CARD))
    paths = Cells.by_class("web").filter(lambda c: c.is_top().not_()).map(lambda c: c.path())
    assert await system.run(kv.atomic(paths.to_list())) == ["/team/ideas/card"]
    assert set(await system.run(Cells.by_name("card").top().to_list())) == set(
        await system.run(Cells.tops().to_list())
    )
    await system.run(Cells.by_class("web").add_class("seen"))
    assert await system.run(Cells.by_class("seen").count()) == 2


async def test_a_walk_from_tops_goes_into_each_tree(system, ids):
    loose = await system.made(make, "loose", cls=["web"])
    inside = await system.made(add, loose, "a", cls=["web"])
    placed = await system.made(add, ids["ideas"], "b", cls=["web"])
    below = Cells.tops().descendants().filter(lambda c: c.cls.contains("web"))
    assert set(await system.run(below.to_list())) == {inside, placed}


async def test_the_word_can_be_a_term_also_for_each_of_many(system, ids):
    twin = await system.made(make, "ideas")
    same = Cell.from_id(ids["team"]).children().map(lambda c: Cells.by_name(c.name).count())
    assert await system.run(same.to_list()) == [2, 1]
    assert await system.run(Cells.by_name(Cell.from_id(twin).name).to_set()) == {twin, ids["ideas"]}


async def test_a_lookup_reads_only_its_index(cells):
    cells.made(add, ROOT, "card", **CARD)
    for found in (Cells.tops(), *(by(*lookup) for lookup in WORDS.items())):
        cells.keys.clear()
        assert cells.run_sync(found.to_list())
        assert {key[1:3] for key in cells.keys if len(key) > 2} == {("indexes", "cells")}


@pytest.mark.parametrize("cells", ["sqlite"], indirect=True)
def test_the_last_is_found_without_the_others(cells):
    """In a lookup, among the tops and among children, for cells and runs alike."""
    first = cells.made(begin, ROOT, parent=None)
    some = {
        "Cells.tops": Cells.tops(),
        **{what: by(what, word) for what, word in WORDS.items()},
        "a cell": Cell.from_id(ROOT).children(),
        "Runs.tops": Runs.tops(),
        "by_cell": Runs.by_cell(ROOT),
        "by_state": Runs.by_state(GOING),
        "a run": Run.from_id(first).children(),
    }

    def scanned(start, stop):
        """How many keys each came by, once there are that many."""
        for n in range(start, stop):
            cells.made(make, "card", **CARD)
            cells.made(add, ROOT, f"n{n}")
            cells.made(begin, ROOT)
            cells.made(begin, ROOT, parent=first)
        counts = {}
        for name, these in some.items():
            ids = cells.run_sync(these.to_list())
            assert len(ids) >= stop
            cells.scanned.clear()
            assert cells.run_sync(these.last()) == ids[-1], name
            counts[name] = len(cells.scanned)
        return counts

    assert scanned(0, 3) == scanned(3, 40)


# --- watches ---


@pytest.fixture
def told(cells):
    """Open a watch. Gives a function that runs a change and yields whom the watch was told of."""

    async def told(watch):
        heard = []
        await cells.listen(watch, heard.append)

        async def change(term, refused=None):
            heard.clear()
            if refused:
                with pytest.raises(refused):
                    await cells.run(term)
            else:
                await cells.run(term)
            cells.settle()
            return set(heard)

        return change

    return told


@BOTH
@pytest.mark.parametrize("what", LISTED)
async def test_a_watch_is_told_of_who_comes_and_who_goes(cells, told, what):
    """It is opened before any cell ever had the word."""
    changed = await told(on(what, WORDS[what]))
    other = cells.made(make, "other")
    get, lose = {
        "by_name": (lambda c: c.set_name("card"), lambda c: c.set_name("other")),
        "by_class": (lambda c: c.add_class("web"), lambda c: c.remove_class("web")),
        "by_attribute": (
            lambda c: c.set_attribute("size", 1),
            lambda c: c.remove_attribute("size"),
        ),
        "by_spec": (
            lambda c: c.set_content("x.card", "1"),
            lambda c: c.set_content("x.other", "1"),
        ),
    }[what]
    cell = Cell.from_id(other)
    assert await changed(get(cell)) == {other}
    assert await changed(get(cell)) == set()
    assert await changed(cell.set_attribute("color", 1) >> cell.add_class("x")) == set()
    assert await changed(lose(cell)) == {other}
    assert await changed(lose(cell)) == set()
    await changed(add(cell, "card", **CARD, into=Held.id))
    first = cells.held["id"]
    swap = get(cell) >> lose(Cell.from_id(first))
    assert await changed(kv.atomic(swap)) == {other, first}
    assert await changed(kv.atomic(lose(cell) >> Cell.from_id(ROOT).detach()), Refused) == set()
    assert cells.run_sync(by(what, WORDS[what]).to_list()) == [other]


@BOTH
async def test_every_new_cell_of_one_commit_is_told(cells, told):
    changed = await told(Cells.on_by_class_change("web"))
    many = nu.ForRangeDo(0, 50, lambda n: add(ROOT, nu.Str("n") + nu.str(n), cls=["web"]))
    heard = await changed(kv.atomic(many))
    assert heard == set(cells.run_sync(Cells.by_class("web").to_list()))
    assert len(heard) == 50
    assert await changed(Cells.by_class("web").toggle_class("web")) == heard


async def test_another_value_or_version_tells_nobody(cells, told):
    card = Cell.from_id(cells.made(make, "card", **CARD))
    for what, change in {
        "by_attribute": card.set_attribute("size", 2),
        "by_spec": card.set_content("x.card", "2", "args = {}"),
        "by_class": card.set_class(["new", "web", "web"]),
    }.items():
        changed = await told(on(what, WORDS[what]))
        assert await changed(change) == set()


async def test_a_copy_under_another_name_says_nothing_of_the_first(cells, told):
    card = Cell.from_id(cells.made(make, "card", **CARD))
    first = await told(Cells.on_by_name_change("card"))
    second = await told(Cells.on_by_name_change("twin"))
    assert await first(card.clone(name="twin", into=Held.id)) == set()
    assert await second(card.clone(name="twin", into=Held.id)) == {cells.held["id"]}
    assert await first(card.clone(into=Held.id)) == {cells.held["id"]}


@BOTH
async def test_a_watch_of_the_tops_is_told_of_trees_that_come_and_go(cells, told):
    changed = await told(Cells.on_tops_change())
    root = Cell.from_id(ROOT)
    heard = await changed(make("team", into=Held.id))
    team = cells.held["id"]
    assert heard == {team}
    assert await changed(add(team, "ideas", into=Held.id)) == set()
    ideas = cells.held["id"]
    assert await changed(root.append(team)) == {team}
    assert await changed(root.append(ideas)) == set()
    assert await changed(Cell.from_id(ideas).detach()) == {ideas}
    assert await changed(Cell.from_id(ideas).detach()) == set()
    assert await changed(Cell.from_id(team).replace_with(ideas)) == {team, ideas}
    clash = kv.atomic(Cell.from_id(ideas).set_name("team") >> root.append(team))
    assert await changed(clash, Exists) == set()


@pytest.mark.parametrize("what", LISTED)
async def test_a_watch_of_no_word_is_missing(cells, what):
    with pytest.raises(Missing, match=f"no {what.removeprefix('by_')} "):
        await cells.run(on(what, Cell.from_path("/nope").name))


@BOTH
async def test_reconcile_on_a_lookup_ends_on_the_state_as_it_is(cells):
    found = Cells.by_class("web")
    program = nu.Reconcile(Cells.on_by_class_change("web"), Held.log.set(found.to_list()))
    task = asyncio.create_task(cells.run(program))

    async def until_seen():
        while set(cells.held.get("log", [])) != set(await cells.run(found.to_list())):
            await asyncio.sleep(0.005)

    try:
        for name in "abcd":
            await cells.run(add(ROOT, name, cls=["web"]))
            await asyncio.sleep(0)
        await asyncio.wait_for(until_seen(), PATIENCE)
        await cells.run(Cell.from_path("/a").remove_class("web"))
        await asyncio.wait_for(until_seen(), PATIENCE)
        assert len(cells.held["log"]) == 3
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
