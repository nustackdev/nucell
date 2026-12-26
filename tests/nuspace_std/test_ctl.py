"""``/sys/ctl``: a ticket says what should run, and it does."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from run_specs import log
from sys_model import LONG, Sys, gated

import nu
import nustd.kv as kv
from nuspace.cell import Cell
from nuspace.errors import Missing, Refused
from nuspace.run import Here, Run, rules, run, runs_of
from nuspace.spec import find_spec
from nuspace.store import ROOT, Space
from nuspace_std.pool import in_process, pool
from nuspace_std.state import State
from nuspace_std.sys.ctl import (
    CTL,
    attempts,
    ctl,
    init_ctl,
    restart,
    start,
    stop,
    ticket,
    wake,
)


pytestmark = pytest.mark.timeout(60)

STAYS = nu.Park()
FAILS = nu.raise_(KeyError, "x")


def fails_first(times, then=STAYS):
    return nu.IfDo(runs_of(Here.cell).count() <= times, FAILS) >> then


def held(space, cell):
    """The ticket of ``cell``, without its attempts."""
    ticket_ = space.read(kv.atomic(ticket(cell).extract()))
    return {what: ticket_[what] for what in ("again", "asked", "restarted", "stopped", "by")}


@pytest.fixture
def space(planes):
    """Waits that take no time."""
    return Sys(planes, init_ctl())


@pytest.fixture
def slow(planes):
    """Waits that only an ask ends."""
    return Sys(planes, init_ctl(), LONG)


# --- the ticket ---


def test_the_cells_are_added_once_and_are_a_spec(planes):
    planes.cells.run_sync(init_ctl() >> init_ctl())
    first = planes.cells.run_sync(CTL)
    planes.cells.run_sync(init_ctl())
    assert planes.cells.run_sync(CTL) == first
    assert planes.cells.run_sync(Cell.from_id(ROOT).descendants().count()) == 2
    assert planes.cells.run_sync(kv.atomic(Space.content[first].spec)) == "nuspace_std.sys.ctl"
    assert find_spec("nuspace_std.sys.ctl").body is ctl


def test_a_cell_that_is_not_there_reads_as_one_nobody_asked_for(space):
    a = space.does("a", STAYS)
    for cell in (a, Cell.from_path("/nope")):
        assert (space.status(cell), space.tried(cell, "why"), space.asks(cell)) == (None, [], 0)


async def test_the_words_only_write_the_ticket_also_when_nothing_runs(space):
    a = space.does("a", STAYS)
    assert space.status(a) is None
    assert space.read(attempts(a)) == []
    space.read(start(a, again="always", by="gor"))
    assert held(space, a) == {
        "again": "always",
        "asked": 1,
        "restarted": 0,
        "stopped": False,
        "by": "gor",
    }
    space.read(wake(a, by="bob"))
    space.read(restart(a))
    assert held(space, a) == {
        "again": "always",
        "asked": 3,
        "restarted": 3,
        "stopped": False,
        "by": "",
    }
    assert (space.status(a), space.wanted()) == ("waiting", [a])
    space.read(stop(a, by="ann"))
    assert held(space, a)["by"] == "ann"
    assert space.status(a) == "stopped"
    assert not space.planes.ids(a)


@pytest.mark.parametrize("word", [start, wake, restart, stop])
def test_no_such_cell_and_no_ctl_are_refused(planes, word):
    a = planes.does("a", STAYS)
    with pytest.raises(Missing, match="sys"):
        planes.cells.run_sync(word(a))
    space = Sys(planes, init_ctl())
    for cell in ("nope", Cell.from_path("/nope")):
        with pytest.raises(Missing, match="nope"):
            space.read(word(cell))
    assert space.wanted() == []


@pytest.mark.parametrize("word", [start, wake, restart, stop])
def test_ctl_does_not_run_itself(space, word):
    with pytest.raises(Refused, match="itself"):
        space.read(word(CTL))
    assert space.status(CTL) is None


def test_another_again_is_refused_and_nothing_is_written(space):
    a = space.does("a", STAYS)
    with pytest.raises(ValueError, match="not sometimes"):
        space.read(start(a, again="sometimes"))
    assert space.status(a) is None


async def test_by_is_the_cell_that_asks_if_it_is_not_said(space):
    a = space.does("a", nu.Noop())
    asker = space.does("asker", wake(a))
    with space.opens():
        await space.do(run(asker))
        await space.is_(a, "done")
        assert space.tried(a, "why", "by") == [("asked", asker)]


async def test_by_names_who_asked_and_not_who_changed_again_since(space):
    a = space.does("a", gated())
    with space.opens():
        await space.do(start(a, by="ann"))
        await space.went(a, None)
        await space.do(wake(a, by="cron") >> start(a, again="always", by="gor"))
        await space.open(a)
        await space.went(a, "ok", None)
        assert space.tried(a, "why", "by") == [("asked", "ann"), ("asked", "cron")]


async def test_a_word_is_part_of_a_bigger_commit(space):
    a, b = space.does("a", STAYS), space.does("b", STAYS)
    with pytest.raises(KeyError):
        space.read(kv.atomic(start(a) >> start(b) >> FAILS))
    assert space.wanted() == []
    space.read(kv.atomic(start(a) >> start(b)))
    assert sorted(space.wanted()) == sorted([a, b])


# --- the four words, by what the cell is doing ---


@pytest.mark.parametrize("word", [start, wake, restart])
async def test_one_that_is_idle_runs(space, word):
    a = space.does("a", nu.Noop())
    with space.opens():
        for times in (1, 2, 3):
            await space.do(word(a))
            await space.went(a, *["ok"] * times)
            await space.is_(a, "done")
    assert space.tried(a, "ask") == [1, 2, 3]
    assert set(space.tried(a, "why")) == {"restarted" if word is restart else "asked"}


async def test_one_that_is_idle_and_stopped_stays_down(space):
    a = space.does("a", nu.Noop())
    with space.opens():
        await space.do(stop(a))
        await space.caught_up()
        assert (space.status(a), space.planes.ids(a)) == ("stopped", [])
        assert space.wanted() == []


async def test_start_leaves_one_that_runs_alone_and_only_changes_again(space):
    a = space.does("a", gated())
    with space.opens():
        await space.do(start(a, again="always"))
        await space.went(a, None)
        await space.do(start(a, again="never"))
        await space.caught_up()
        assert space.planes.exits(a) == [None]
        await space.open(a)
        await space.is_(a, "done")
        assert space.planes.exits(a) == ["ok"]
        # And the other way, from a job to a service.
        await space.do(start(a))
        await space.went(a, "ok", None)
        await space.do(start(a, again="always"))
        await space.open(a)
        await space.went(a, "ok", "ok", None)
        assert space.tried(a, "why") == ["asked", "asked", "ended before"]


async def test_one_that_is_woken_while_it_runs_runs_once_more_however_often(space):
    a = space.does("a", gated())
    with space.opens():
        await space.do(start(a))
        await space.went(a, None)
        for _ in range(5):
            await space.do(wake(a))
        await space.open(a)
        await space.went(a, "ok", None)
        await space.open(a)
        await space.is_(a, "done")
        assert space.planes.exits(a) == ["ok", "ok"]
        assert space.tried(a, "ask") == [1, 6]


async def test_restart_ends_one_that_runs_and_begins_it_again(space):
    a = space.does("a", STAYS)
    with space.opens():
        await space.do(start(a, again="never"))
        for times in range(4):
            await space.went(a, *["cancelled"] * times, None)
            await space.do(restart(a))
        await space.went(a, *["cancelled"] * 4, None)
        assert space.tried(a, "why") == ["asked", *["restarted"] * 4]


@pytest.mark.parametrize("word", [start, restart])
async def test_stop_wins_over_wake_and_start_or_restart_bring_it_back(space, word):
    a = space.does("a", STAYS)
    with space.opens():
        await space.do(start(a))
        await space.went(a, None)
        await space.do(stop(a))
        await space.went(a, "cancelled")
        assert space.status(a) == "stopped"
        await space.do(wake(a))
        await space.caught_up()
        assert space.planes.exits(a) == ["cancelled"]
        assert space.wanted() == []
        await space.do(word(a))
        await space.went(a, "cancelled", None)
        assert space.status(a) == "running"


@pytest.mark.parametrize("word", [wake, restart])
async def test_a_stop_takes_back_what_was_asked_before_it(space, word):
    a, b = space.does("a", STAYS), space.does("b", STAYS)
    space.read(word(b) >> stop(b))
    with space.opens():
        await space.do(start(a))
        await space.went(a, None)
        await space.do(kv.atomic(word(a) >> stop(a)))
        await space.until(lambda: not space.wanted())
        assert (space.planes.exits(a), space.planes.exits(b)) == (["cancelled"], [])
        assert (space.status(a), space.status(b)) == ("stopped", "stopped")


async def test_wake_never_changes_again(space):
    a, b = space.does("a", STAYS), space.does("b", STAYS)
    with space.opens():
        await space.do(start(a, again="always"))
        await space.do(wake(a) >> wake(b))
    assert held(space, a)["again"] == "always"
    assert held(space, b)["again"] == "on-failure"


# --- during the wait ---


async def failed_once(slow):
    a = slow.does("a", fails_first(1))
    await slow.do(start(a))
    await slow.went(a, "failed")
    await slow.is_(a, "waiting")
    return a


@pytest.mark.parametrize("word", [start, wake, restart])
async def test_an_ask_cuts_the_wait_short(slow, word):
    with slow.opens():
        a = await failed_once(slow)
        await slow.do(word(a))
        await slow.went(a, "failed", None)
        await slow.caught_up()
        assert slow.planes.exits(a) == ["failed", None]
        assert slow.tried(a, "why")[1] == ("restarted" if word is restart else "asked")


async def test_a_stop_ends_the_wait_for_good(slow):
    with slow.opens():
        a = await failed_once(slow)
        await slow.do(stop(a))
        await slow.until(lambda: not slow.wanted())
        await slow.do(wake(a))
        await slow.caught_up()
        assert slow.planes.exits(a) == ["failed"]


async def test_an_ask_that_came_while_it_ran_leaves_no_wait_when_it_fails(slow):
    a = slow.does("a", gated(FAILS))
    with slow.opens():
        await slow.do(start(a))
        await slow.went(a, None)
        await slow.do(wake(a))
        await slow.open(a)
        await slow.went(a, "failed", None)


# --- when it runs again ---


async def test_again_says_what_happens_when_it_ends(space):
    a = space.does("a", fails_first(3))
    b, c = space.does("b", nu.Noop()), space.does("c", FAILS)
    with space.opens():
        await space.do(start(a) >> start(b, again="always") >> start(c, again="never"))
        await space.went(a, "failed", "failed", "failed", None)
        await space.until(lambda: len(space.planes.ids(b)) > 3)
        await space.is_(c, "done")
        assert space.planes.exits(c) == ["failed"]
        why = ["asked", *["failed before"] * 3]
        assert space.tried(a, "ask", "why", "by", "tries") == [
            (1, reason, "", n + 1) for n, reason in enumerate(why)
        ]
        assert set(space.tried(b, "tries")) == {1}


async def test_tries_start_again_after_a_good_end(space):
    a = space.does("a", fails_first(2, nu.Noop()))
    with space.opens():
        await space.do(start(a))
        await space.is_(a, "done")
        await space.do(start(a))
        await space.is_(a, "done")
        assert space.tried(a, "tries") == [1, 2, 3, 1]


# --- attempts ---


async def test_an_attempt_points_to_its_run_while_that_goes(space):
    a = space.does("a", STAYS)
    with space.opens():
        await space.do(start(a, by="gor"))
        await space.until(lambda: space.tried(a, "run") not in ([], [None]))
        (id,) = space.planes.ids(a)
        assert space.read(attempts(a)) == [
            {"run": id, "ask": 1, "why": "asked", "by": "gor", "tries": 1}
        ]
        assert space.read(Run.from_id(id).parent()) == space.planes.ids(space.read(CTL))[0]
        assert space.status(a) == "running"


async def test_a_ticket_holds_the_last_20_attempts(space):
    a = space.does("a", fails_first(24))
    with space.opens():
        await space.do(start(a))
        await space.went(a, *["failed"] * 24, None)
        await space.until(lambda: space.tried(a, "run")[-1])
        assert space.tried(a, "run") == space.planes.ids(a)[-20:]
        assert space.tried(a, "tries") == list(range(6, 26))


async def test_one_that_does_not_build_is_a_failed_run_and_no_error(space):
    a = space.planes.cell("a", "raises")
    with space.opens():
        await space.do(start(a, again="never"))
        await space.is_(a, "done")
        assert space.tried(a, "run", "error") == [(space.planes.ids(a)[0], None)]


async def test_one_that_is_gone_says_so_and_is_not_tried_until_asked(space):
    a = space.does("a", STAYS)
    node = space.read(kv.atomic(Space.nodes[a].extract()))
    space.read(start(a, again="always"))
    space.read(kv.atomic(Space.nodes[a].erase()))
    with space.opens():
        await space.is_(a, "done")
        assert space.tried(a, "run", "error") == [(None, f"no cell {a}")]
        await space.caught_up()
        await space.do(kv.atomic(Space.nodes[a].set(node)))
        await space.caught_up()
        assert len(space.tried(a, "ask")) == 1
        await space.do(wake(a))
        await space.went(a, None)


async def test_a_run_of_somebody_else_has_no_ticket(space):
    a = space.does("a", STAYS)
    with space.opens():
        await space.do(start(a))
        await space.went(a, None)
        other = asyncio.create_task(space.planes.cells.run(run(a)))
        await space.went(a, None, None)
        await space.do(stop(a))
        await space.went(a, "cancelled", None)
        assert len(space.tried(a, "run")) == 1
        other.cancel()
        await asyncio.wait([other])


# --- what it follows ---


async def test_wanted_has_only_what_is_left_to_do_and_tickets_stay(space):
    names = {"stays": STAYS, "ends": nu.Noop(), "fails": FAILS, "stopped": STAYS}
    cells = {name: space.does(name, term) for name, term in names.items()}
    with space.opens():
        for name, cell in cells.items():
            await space.do(start(cell, again="never" if name == "fails" else "on-failure"))
        await space.went(cells["stopped"], None)
        await space.do(stop(cells["stopped"]))
        await space.until(lambda: space.wanted() == [cells["stays"]])
        found = {name: space.status(cell) for name, cell in cells.items()}
    assert found == {"stays": "running", "ends": "done", "fails": "done", "stopped": "stopped"}


@pytest.mark.parametrize("planes", ["sqlite"], indirect=True)
async def test_an_ask_reads_nothing_of_the_tickets_that_are_done(space):
    old = [space.does(f"old{n}", nu.Noop()) for n in range(5)]
    a = space.does("a", nu.Noop())
    cells, codec = space.planes.cells, space.planes.codec
    keys, encode, decode = [], codec.encode_key, codec.decode_key

    def noted(key):
        keys.append(key)
        return key

    codec.encode_key = lambda key: encode(noted(key))
    codec.decode_key = lambda row: noted(decode(row))
    with space.opens():
        for cell in (*old, a, a, a):
            await space.do(start(cell))
            await space.is_(cell, "done")
        await space.caught_up()
        ran = space.planes.ids(a)
        for read in (keys, cells.keys, cells.scanned):
            read.clear()
        await space.do(start(a))
        await space.caught_up()
        read = {part for key in (*keys, *cells.keys, *cells.scanned) for part in key}
    assert a in read
    assert not read & {*old, *ran[:-1]}


async def test_one_that_fails_waits_or_is_slow_to_end_holds_up_no_other(slow):
    leaving = nu.TryCatch(log("stays") >> STAYS, finally_=log("leaving") >> gated())
    a, b = slow.does("a", FAILS), slow.does("b", leaving)
    with slow.opens():
        await slow.do(start(a) >> start(b))
        # Its Run begins a moment before its program does.
        await slow.until(lambda: "stays" in slow.planes.said)
        await slow.do(stop(b))
        await slow.until(lambda: "leaving" in slow.planes.said)
        await slow.caught_up()
        assert slow.planes.exits(b) == [None]
        # Asked for while it is still ending, it runs once it has.
        await slow.do(start(b))
        await slow.caught_up()
        assert slow.planes.exits(b) == [None]
        await slow.open(b)
        await slow.went(b, "cancelled", None)
        assert slow.tried(b, "why") == ["asked", "asked"]
        await slow.open(b)


async def test_a_rule_around_ctl_says_how_a_cell_runs(space):
    a = space.planes.does("a", log("a"), cls=["noted"])
    around = {".noted": lambda program: log("before") >> program}
    with space.planes.meanwhile(rules(around, body=run(CTL))):
        await space.do(start(a))
        await space.is_(a, "done")
    assert space.planes.said == ["before", "a"]


Dies = nu.host(lambda: __import__("os")._exit(3), name="Dies")


@pytest.mark.parametrize("planes", ["sqlite"], indirect=True)
async def test_a_worker_that_dies_is_a_failure_like_any_other(space, tmp_path):
    files = {"space": Space, "state": State}
    shared = nu.With(
        *(kv.sqlite_navigator(str(tmp_path / f"{at}.db"), tags=(tag,)) for at, tag in files.items())
    )
    a = space.planes.does("a", fails_first(0), cls=["far"])
    b = space.does("b", in_process(log(Dies())))
    around = {".far": in_process}
    with space.planes.meanwhile(nu.With(shared, pool(shared), rules(around), body=run(CTL))):
        await space.do(start(a) >> start(b, again="never"))
        await space.is_(b, "done")
        assert space.planes.exits(b) == ["failed"]
        await space.went(a, None)


async def test_many_run_at_once_whatever_the_budget_of_threads(space):
    cells = [space.does(f"c{n}", STAYS) for n in range(6)]
    for cell in cells:
        space.read(start(cell))
    task = asyncio.create_task(nu.arun(run(CTL), space.planes.cells.ctx, max_parallel=2))
    for cell in cells:
        await space.went(cell, None)
    task.cancel()
    await asyncio.wait([task])


# --- asks at any moment ---


async def test_no_ask_is_lost_at_the_moment_a_run_ends(slow):
    a = slow.does("a", nu.Noop())
    with slow.opens():
        for n in range(150):
            await slow.do(wake(a))
            for _ in range(n % 25):
                await asyncio.sleep(0)
        await slow.is_(a, "done")
        assert slow.tried(a, "ask")[-1] == 150


async def test_nor_at_the_moment_one_fails(slow):
    a = slow.does("a", FAILS)
    with slow.opens():
        for n in range(150):
            await slow.do(wake(a))
            for _ in range(n % 25):
                await asyncio.sleep(0)
        # The wait is a minute, so nothing but the ask itself brings it on.
        await slow.until(lambda: slow.tried(a, "ask")[-1] == 150)


async def test_a_restart_at_any_moment_is_one_attempt_of_its_own(slow):
    a = slow.does("a", FAILS)
    with slow.opens():
        for n in range(150):
            await slow.do(restart(a))
            for _ in range(n % 25):
                await asyncio.sleep(0)
            if not n % 5:
                await slow.is_(a, "waiting")
        await slow.until(lambda: slow.tried(a, "ask")[-1] == 150)
        # The turn before never begins on behalf of the next.
        assert set(slow.tried(a, "why")) == {"restarted"}


async def test_nor_when_it_is_stopped_and_started_again_and_again(slow):
    a = slow.does("a", STAYS)
    with slow.opens():
        for n in range(60):
            await slow.do(stop(a) >> [start, restart][n % 2](a, by=nu.str(n)))
            for _ in range(n % 25):
                await asyncio.sleep(0)
        await slow.until(lambda: slow.tried(a, "by")[-1:] == ["59"])
        # Its attempt is written down a moment before its Run begins.
        await slow.until(lambda: slow.planes.exits(a)[-1:] == [None])
        assert slow.planes.exits(a).count(None) == 1
        assert slow.status(a) == "running"


@pytest.mark.parametrize("planes", ["memory", "sqlite"], indirect=True)
async def test_several_programs_ask_at_once_and_each_ask_counts(space):
    a = space.does("a", nu.Noop())
    with space.opens():
        loop = asyncio.get_running_loop()
        with ThreadPoolExecutor(4) as threads:
            asks = [loop.run_in_executor(threads, space.read, wake(a)) for _ in range(40)]
            await asyncio.gather(*asks)
        await space.is_(a, "done")
        assert space.asks(a) == space.tried(a, "ask")[-1] == 40
        assert set(space.planes.exits(a)) == {"ok"}


# --- closing and opening again ---


async def closing(space, *starts, until):
    """Run ``ctl`` until something holds, then end it."""
    with space.opens() as task:
        for ask in starts:
            await space.do(ask)
        await space.until(until)
        await space.closes(task)


async def test_what_was_cut_off_runs_again_when_the_space_opens(opened):
    with opened() as planes:
        space = Sys(planes, init_ctl(), LONG)
        does = {"job": STAYS, "service": STAYS, "once": STAYS, "waits": FAILS, "ended": nu.Noop()}
        cells = {name: space.does(name, term) for name, term in does.items()}
        cells |= {name: space.does(name, STAYS) for name in ("stopped", "asked")}
        again = {"service": "always", "once": "never", "asked": "never"}
        starts = [start(cell, again=again.get(name, "on-failure")) for name, cell in cells.items()]
        exits = {"job": None, "service": None, "once": None, "stopped": None, "asked": None}
        exits |= {"waits": "failed", "ended": "ok"}
        done = lambda: all(planes.exits(cells[name]) == [how] for name, how in exits.items())  # noqa: E731
        await closing(space, *starts, until=done)
        # All that ran ended with it.
        ended = {name: planes.exits(cells[name]) for name in exits}
        assert ended == {name: [how or "cancelled"] for name, how in exits.items()}
        assert space.status(cells["job"]) == "waiting"

    with opened() as planes:
        space = Sys(planes, init_ctl(), LONG)
        # Asked for in between, while nothing runs.
        space.read(stop(cells["stopped"]) >> start(cells["asked"], again="never"))
        with space.opens():
            for name in ("job", "service", "asked"):
                await space.went(cells[name], "cancelled", None)
            await space.went(cells["waits"], "failed", "failed")
            await space.caught_up()
            going = {cells[name] for name in ("job", "service", "asked", "waits")}
            assert set(space.wanted()) == going
            for name in ("once", "ended", "stopped"):
                assert planes.exits(cells[name]) == ended[name]
            why = {name: space.tried(cell, "why")[1:] for name, cell in cells.items()}
    assert why == {
        "job": ["cut off"],
        "service": ["cut off"],
        "once": [],
        "waits": ["failed before"],
        "ended": [],
        "stopped": [],
        "asked": ["asked"],
    }
