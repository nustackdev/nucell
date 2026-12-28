"""The four watches: what wakes each one, and what does not.

Most tests open the subscription itself and wait until every notice of a commit
is delivered, so "nothing came" needs no sleep.
"""

from __future__ import annotations

import asyncio

import pytest
from cell_model import PATIENCE, Held

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, make
from nucell.errors import Exists, Missing, Refused
from nucell.store import ROOT


pytestmark = pytest.mark.timeout(60)

BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)

WATCHES = {
    "itself": Cell.on_change,
    "content": Cell.on_content_change,
    "entry": Cell.on_entry_change,
    "children": Cell.on_children_change,
}


@pytest.fixture
def ids(cells):
    """``/team`` with ``ideas``, ``helper`` and ``last``, ``/other``, and ``loose``, detached."""
    team = cells.made(add, ROOT, "team")
    ids = {
        "root": ROOT,
        "team": team,
        "ideas": cells.made(add, team, "ideas", cls=["web"], attributes={"n": 1}),
        "helper": cells.made(add, team, "helper"),
        "last": cells.made(add, team, "last"),
        "other": cells.made(add, ROOT, "other"),
        "loose": cells.made(make),
    }
    cells.run_sync(Cell.from_id(ids["loose"]).set_name("loose"))
    return ids


@pytest.fixture
def told(cells, ids):
    """Run a change. Yields what every watch on every cell was told of it, as ``watch cell > cell``."""
    names, heard = {id: name for name, id in ids.items()}, []

    async def told(change, refused=None):
        if not heard:
            heard.append("open")
            for what, watch in WATCHES.items():
                for name, id in ids.items():
                    await cells.listen(
                        watch(Cell.from_id(id)),
                        lambda got, at=f"{what} {name}": heard.append(f"{at} > {names.get(got)}"),
                    )
        heard[1:] = []
        term = change({name: Cell.from_id(id) for name, id in ids.items()})
        if refused:
            with pytest.raises(refused):
                await cells.run(term)
        else:
            await cells.run(term)
        cells.settle()
        return set(heard[1:])

    return told


def entry(cell, *parents):
    """What is told when ``cell`` changes its place under or between ``parents``."""
    return {f"entry {cell} > {cell}", *(f"children {parent} > {cell}" for parent in parents)}


WAKES = {
    # a cell itself
    "name": (lambda c: c["ideas"].set_name("plans"), {"itself ideas > ideas"}),
    "class": (lambda c: c["ideas"].set_class(["x"]), {"itself ideas > ideas"}),
    "no class": (lambda c: c["ideas"].set_class([]), {"itself ideas > ideas"}),
    "attributes": (lambda c: c["ideas"].set_attributes({"m": 2}), {"itself ideas > ideas"}),
    "no attributes": (lambda c: c["ideas"].set_attributes({}), {"itself ideas > ideas"}),
    "set attribute": (lambda c: c["ideas"].set_attribute("n", 2), {"itself ideas > ideas"}),
    "new attribute": (lambda c: c["ideas"].set_attribute("m", 2), {"itself ideas > ideas"}),
    "remove attribute": (lambda c: c["ideas"].remove_attribute("n"), {"itself ideas > ideas"}),
    "a parent's name": (lambda c: c["team"].set_name("crew"), {"itself team > team"}),
    "root's name": (lambda c: c["root"].set_name("home"), {"itself root > root"}),
    "a detached cell": (lambda c: c["loose"].set_name(None), {"itself loose > loose"}),
    # what it holds
    "first content": (lambda c: c["ideas"].set_content("a.b", "1"), {"content ideas > ideas"}),
    "content of a detached cell": (
        lambda c: c["loose"].set_content("a.b", "1", "args = {}"),
        {"content loose > loose"},
    ),
    # where it is
    "move": (lambda c: c["other"].append(c["ideas"]), entry("ideas", "team", "other")),
    "move below itself": (lambda c: c["ideas"].append(c["last"]), entry("last", "team", "ideas")),
    "move a subtree": (lambda c: c["other"].append(c["team"]), entry("team", "root", "other")),
    "to the end": (lambda c: c["team"].append(c["ideas"]), entry("ideas", "team")),
    "to the start": (lambda c: c["team"].prepend(c["last"]), entry("last", "team")),
    "before": (lambda c: c["helper"].before(c["last"]), entry("last", "team")),
    "after": (lambda c: c["helper"].after(c["ideas"]), entry("ideas", "team")),
    "detach": (lambda c: c["ideas"].detach(), entry("ideas", "team")),
    "detach a subtree": (lambda c: c["team"].detach(), entry("team", "root")),
    "place a detached one": (lambda c: c["team"].append(c["loose"]), entry("loose", "team")),
    "into a detached cell": (
        lambda c: c["loose"].append(c["ideas"]),
        entry("ideas", "team", "loose"),
    ),
    "new cell": (lambda c: add(c["team"], "x", cls=["a"], first=True), {"children team > None"}),
    # both
    "together": (
        lambda c: kv.atomic(c["other"].append(c["ideas"]) >> c["ideas"].set_name("x")),
        {"itself ideas > ideas"} | entry("ideas", "team", "other"),
    ),
    # nothing
    "make": (lambda c: make(), set()),
    "the name it has": (lambda c: c["ideas"].set_name("ideas"), set()),
    "the place it has": (lambda c: c["team"].append(c["last"]), set()),
    "no class to add": (lambda c: c["ideas"].add_class("web"), set()),
    "remove no attribute": (lambda c: c["ideas"].remove_attribute("zip"), set()),
    "detach a detached one": (lambda c: c["loose"].detach(), set()),
}


@pytest.mark.parametrize("change", WAKES)
async def test_a_change_wakes_exactly_those_it_is_about(told, change):
    change, wakes = WAKES[change]
    assert await told(change) == wakes


@BOTH
@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda c: c["ideas"].append(c["team"]), Refused),
        (lambda c: c["root"].detach(), Refused),
        (lambda c: Cell.from_id("nope").detach(), Missing),
        (lambda c: kv.atomic(c["ideas"].set_class(["x"]) >> c["ideas"].set_name("helper")), Exists),
        (lambda c: add(c["team"], "ideas"), Exists),
        (lambda c: c["ideas"].set_attribute("class", 1), Refused),
        (
            lambda c: kv.atomic(
                c["ideas"].set_class([]) >> c["helper"].detach() >> c["root"].detach()
            ),
            Refused,
        ),
    ],
)
async def test_a_refused_change_wakes_nobody(told, change, why):
    assert await told(change, refused=why) == set()
    assert await told(lambda c: c["ideas"].detach()) == entry("ideas", "team")


@BOTH
async def test_a_watch_goes_along_with_its_cell(told):
    """Moved, renamed, detached, changed while detached, and back: each is told."""
    ideas = {"itself ideas > ideas"}
    for change, wakes in (
        (lambda c: c["other"].append(c["ideas"]), entry("ideas", "team", "other")),
        (lambda c: c["ideas"].set_name("plans"), ideas),
        (lambda c: c["ideas"].detach(), entry("ideas", "other")),
        (lambda c: c["ideas"].set_class(["x"]), ideas),
        (lambda c: c["ideas"].append(c["helper"]), entry("helper", "team", "ideas")),
        (lambda c: c["team"].append(c["ideas"]), entry("ideas", "team")),
        (lambda c: c["team"].detach(), entry("team", "root")),
        (lambda c: c["ideas"].append(c["last"]), entry("last", "team", "ideas")),
        (lambda c: c["helper"].detach(), entry("helper", "ideas")),
    ):
        assert await told(change) == wakes


@BOTH
async def test_a_watch_by_path_stays_with_the_cell_it_led_to(cells, ids):
    path, heard = Cell.from_path("/team/ideas"), []
    ideas, helper = Cell.from_id(ids["ideas"]), Cell.from_id(ids["helper"])
    await cells.listen(path.on_change(), heard.append)
    await cells.run(ideas.set_name("plans") >> helper.set_name("ideas"))
    cells.settle()
    heard.clear()
    await cells.run(path.set_class(["x"]))
    cells.settle()
    assert heard == []
    await cells.run(ideas.set_class(["x"]))
    cells.settle()
    assert set(heard) == {ids["ideas"]}


async def test_a_watch_opened_again_follows_the_path(cells, ids):
    path = Cell.from_path("/team/ideas")
    ideas, helper = Cell.from_id(ids["ideas"]), Cell.from_id(ids["helper"])
    await cells.run(ideas.set_name("plans") >> helper.set_name("ideas"))
    heard = []
    await cells.listen(path.on_change(), heard.append)
    await cells.run(ideas.set_class(["x"]) >> helper.set_class(["x"]))
    cells.settle()
    assert set(heard) == {ids["helper"]}


@BOTH
async def test_every_child_that_came_in_one_commit_is_told(cells, ids):
    heard = []
    await cells.listen(Cell.from_id(ids["other"]).on_children_change(), heard.append)
    many = nu.ForRangeDo(0, 200, lambda n: add(ids["other"], nu.Str("n") + nu.str(n)))
    await cells.run(kv.atomic(many))
    cells.settle()
    assert set(heard) == set(await cells.run(Cell.from_id(ids["other"]).children().to_list()))
    assert len(set(heard)) == 200


@BOTH
async def test_a_notice_comes_after_its_change_is_done(cells, ids):
    ideas, seen = Cell.from_id(ids["ideas"]), []
    await cells.listen(
        ideas.on_change(), lambda id: seen.append(cells.run_sync(Cell.from_id(id).attributes))
    )
    for n in range(10):
        await cells.run(ideas.set_attribute("n", n))
        cells.settle()
        assert seen[-1] == {"n": n}


@pytest.mark.parametrize("watch", WATCHES)
@pytest.mark.parametrize(
    ("cell", "where"),
    [
        (Cell.from_path("/nope"), "at /nope: no nope in root"),
        (Cell.from_path("/team") / "a/b", "at a/b: no a in "),
        (Cell.from_id(ROOT).parent(), "at ..: no .. in root"),
        (Cell.from_id("nope"), "nope"),
        (Cell.from_id("nope"), "nope"),
        (Cell.from_path(Cell.from_path("/nope").name), "at the path <NULL "),
    ],
)
async def test_a_watch_on_no_cell_is_missing(cells, ids, watch, cell, where):
    with pytest.raises(Missing) as missing:
        await cells.run(WATCHES[watch](cell))
    assert str(missing.value).startswith(f"no cell {where}")


# --- in a program ---


async def until(cells, condition, meanwhile=None):
    """Return once ``condition`` holds, a term asked again and again, with ``meanwhile`` run between."""

    async def ask():
        while not await cells.run(condition):
            if meanwhile is not None:
                await cells.run(meanwhile)
            await asyncio.sleep(0.005)

    await asyncio.wait_for(ask(), PATIENCE)


@pytest.fixture
async def runs(cells):
    """Start a program beside the test. It is cancelled at the end, and may not have failed."""
    tasks = []
    yield lambda program: tasks.append(asyncio.create_task(cells.run(program)))
    failed = [task.exception() for task in tasks if task.done()]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    assert not failed


@BOTH
async def test_react_every_hands_on_the_id_of_what_changed(cells, ids, runs):
    log = Held.log
    await cells.run(log.set([]))
    heard = lambda id: nu.IfDo(log.contains(id).not_(), log.append(id))  # noqa: E731
    runs(nu.ReactEvery(Cell.from_path("/team").on_children_change(), heard))
    # Nothing tells when the subscription is open, so change until it is heard.
    team = Cell.from_id(ids["team"])
    there_and_back = team.append(ids["ideas"]) >> team.prepend(ids["ideas"])
    await until(cells, log.contains(ids["ideas"]), meanwhile=there_and_back)
    await cells.run(
        Cell.from_id(ids["helper"]).set_class(["x"]) >> Cell.from_id(ids["last"]).detach()
    )
    await until(cells, log.contains(ids["last"]))
    assert await cells.run(log) == [ids["ideas"], ids["last"]]


@BOTH
async def test_reconcile_ends_on_the_state_as_it_is(cells, ids, runs):
    """It subscribes, then looks. So no change falls in between, whenever it is made."""
    other = Cell.from_path("/other")
    runs(nu.Reconcile(other.on_children_change(), Held.log.set(other.children().to_list())))
    for name in "abcdef":
        await cells.run(add(ids["other"], name))
        await asyncio.sleep(0)
    children = await cells.run(other.children().to_list())
    assert len(children) == 6
    await until(cells, Held.log.fallback([]) == children)


@BOTH
async def test_wait_until_wakes_when_the_cell_matches(cells, ids):
    ideas = Cell.from_path("/team/ideas")
    waiting = asyncio.create_task(cells.run(nu.WaitUntil(ideas.on_change(), ideas.matches(".go"))))
    await cells.run(ideas.set_attribute("n", 2))
    await asyncio.sleep(0.02)
    assert not waiting.done()
    await cells.run(ideas.set_class(["go"]))
    await asyncio.wait_for(waiting, PATIENCE)


async def test_each_part_of_the_content_is_told(told):
    first = {"spec": "a.b", "version": "1", "args": "args = {}"}
    heard = {"content ideas > ideas"}
    assert await told(lambda c: c["ideas"].set_content(**first)) == heard
    for part, value in {"spec": "a.c", "version": "2", "args": ""}.items():
        first[part] = value
        assert await told(lambda c: c["ideas"].set_content(**first)) == heard
