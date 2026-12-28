"""``/sys/ctl``: a ticket says what should run, and it does."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from run_specs import log
from sys_model import LONG, Sys, gated

import nu
import nustd.kv as kv
from nucell.cell import Cell
from nucell.errors import Missing, Refused
from nucell.run import Here, Run, Runs, rules, run
from nucell.spec import find_spec
from nucell.store import ROOT, Store
from nucell_std.pool import in_process, pool
from nucell_std.state import State
from nucell_std.sys.ctl import (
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
    return nu.IfDo(Runs.by_cell(Here.cell).count() <= times, FAILS) >> then


def held(system, cell):
    """The ticket of ``cell``, without its attempts."""
    ticket_ = system.read(kv.atomic(ticket(cell).extract()))
    return {what: ticket_[what] for what in ("again", "asked", "restarted", "stopped", "by")}


@pytest.fixture
def system(parents):
    """Waits that take no time."""
    return Sys(parents, init_ctl())


@pytest.fixture
def slow(parents):
    """Waits that only an ask ends."""
    return Sys(parents, init_ctl(), LONG)


# --- the ticket ---


def test_the_cells_are_added_once_and_are_a_spec(parents):
    parents.cells.run_sync(init_ctl() >> init_ctl())
    first = parents.cells.run_sync(CTL)
    parents.cells.run_sync(init_ctl())
    assert parents.cells.run_sync(CTL) == first
    assert parents.cells.run_sync(Cell.from_id(ROOT).descendants().count()) == 2
    assert parents.cells.run_sync(kv.atomic(Store.cell_content[first].spec)) == "nucell_std.sys.ctl"
    assert find_spec("nucell_std.sys.ctl").body is ctl


def test_a_cell_that_is_not_there_reads_as_one_nobody_asked_for(system):
    a = system.does("a", STAYS)
    for cell in (a, Cell.from_path("/nope")):
        assert (system.status(cell), system.tried(cell, "why"), system.asks(cell)) == (None, [], 0)


async def test_the_words_only_write_the_ticket_also_when_nothing_runs(system):
    a = system.does("a", STAYS)
    assert system.status(a) is None
    assert system.read(attempts(a)) == []
    system.read(start(a, again="always", by="gor"))
    assert held(system, a) == {
        "again": "always",
        "asked": 1,
        "restarted": 0,
        "stopped": False,
        "by": "gor",
    }
    system.read(wake(a, by="bob"))
    system.read(restart(a))
    assert held(system, a) == {
        "again": "always",
        "asked": 3,
        "restarted": 3,
        "stopped": False,
        "by": "",
    }
    assert (system.status(a), system.wanted()) == ("waiting", [a])
    system.read(stop(a, by="ann"))
    assert held(system, a)["by"] == "ann"
    assert system.status(a) == "stopped"
    assert not system.parents.ids(a)


@pytest.mark.parametrize("word", [start, wake, restart, stop])
def test_no_such_cell_and_no_ctl_are_refused(parents, word):
    a = parents.does("a", STAYS)
    with pytest.raises(Missing, match="sys"):
        parents.cells.run_sync(word(a))
    system = Sys(parents, init_ctl())
    for cell in ("nope", Cell.from_path("/nope")):
        with pytest.raises(Missing, match="nope"):
            system.read(word(cell))
    assert system.wanted() == []


@pytest.mark.parametrize("word", [start, wake, restart, stop])
def test_ctl_does_not_run_itself(system, word):
    with pytest.raises(Refused, match="itself"):
        system.read(word(CTL))
    assert system.status(CTL) is None


def test_another_again_is_refused_and_nothing_is_written(system):
    a = system.does("a", STAYS)
    with pytest.raises(ValueError, match="not sometimes"):
        system.read(start(a, again="sometimes"))
    assert system.status(a) is None


async def test_by_is_the_cell_that_asks_if_it_is_not_said(system):
    a = system.does("a", nu.Noop())
    asker = system.does("asker", wake(a))
    with system.opens():
        await system.do(run(asker))
        await system.is_(a, "done")
        assert system.tried(a, "why", "by") == [("asked", asker)]


async def test_by_names_who_asked_and_not_who_changed_again_since(system):
    a = system.does("a", gated())
    with system.opens():
        await system.do(start(a, by="ann"))
        await system.went(a, None)
        await system.do(wake(a, by="cron") >> start(a, again="always", by="gor"))
        await system.open(a)
        await system.went(a, "ok", None)
        assert system.tried(a, "why", "by") == [("asked", "ann"), ("asked", "cron")]


async def test_a_word_is_part_of_a_bigger_commit(system):
    a, b = system.does("a", STAYS), system.does("b", STAYS)
    with pytest.raises(KeyError):
        system.read(kv.atomic(start(a) >> start(b) >> FAILS))
    assert system.wanted() == []
    system.read(kv.atomic(start(a) >> start(b)))
    assert sorted(system.wanted()) == sorted([a, b])


# --- the four words, by what the cell is doing ---


@pytest.mark.parametrize("word", [start, wake, restart])
async def test_one_that_is_idle_runs(system, word):
    a = system.does("a", nu.Noop())
    with system.opens():
        for times in (1, 2, 3):
            await system.do(word(a))
            await system.went(a, *["ok"] * times)
            await system.is_(a, "done")
    assert system.tried(a, "ask") == [1, 2, 3]
    assert set(system.tried(a, "why")) == {"restarted" if word is restart else "asked"}


async def test_one_that_is_idle_and_stopped_stays_down(system):
    a = system.does("a", nu.Noop())
    with system.opens():
        await system.do(stop(a))
        await system.caught_up()
        assert (system.status(a), system.parents.ids(a)) == ("stopped", [])
        assert system.wanted() == []


async def test_start_leaves_one_that_runs_alone_and_only_changes_again(system):
    a = system.does("a", gated())
    with system.opens():
        await system.do(start(a, again="always"))
        await system.went(a, None)
        await system.do(start(a, again="never"))
        await system.caught_up()
        assert system.parents.exits(a) == [None]
        await system.open(a)
        await system.is_(a, "done")
        assert system.parents.exits(a) == ["ok"]
        # And the other way, from a job to a service.
        await system.do(start(a))
        await system.went(a, "ok", None)
        await system.do(start(a, again="always"))
        await system.open(a)
        await system.went(a, "ok", "ok", None)
        assert system.tried(a, "why") == ["asked", "asked", "ended before"]


async def test_one_that_is_woken_while_it_runs_runs_once_more_however_often(system):
    a = system.does("a", gated())
    with system.opens():
        await system.do(start(a))
        await system.went(a, None)
        for _ in range(5):
            await system.do(wake(a))
        await system.open(a)
        await system.went(a, "ok", None)
        await system.open(a)
        await system.is_(a, "done")
        assert system.parents.exits(a) == ["ok", "ok"]
        assert system.tried(a, "ask") == [1, 6]


async def test_restart_ends_one_that_runs_and_begins_it_again(system):
    a = system.does("a", STAYS)
    with system.opens():
        await system.do(start(a, again="never"))
        for times in range(4):
            await system.went(a, *["cancelled"] * times, None)
            await system.do(restart(a))
        await system.went(a, *["cancelled"] * 4, None)
        assert system.tried(a, "why") == ["asked", *["restarted"] * 4]


@pytest.mark.parametrize("word", [start, restart])
async def test_stop_wins_over_wake_and_start_or_restart_bring_it_back(system, word):
    a = system.does("a", STAYS)
    with system.opens():
        await system.do(start(a))
        await system.went(a, None)
        await system.do(stop(a))
        await system.went(a, "cancelled")
        assert system.status(a) == "stopped"
        await system.do(wake(a))
        await system.caught_up()
        assert system.parents.exits(a) == ["cancelled"]
        assert system.wanted() == []
        await system.do(word(a))
        await system.went(a, "cancelled", None)
        assert system.status(a) == "running"


@pytest.mark.parametrize("word", [wake, restart])
async def test_a_stop_takes_back_what_was_asked_before_it(system, word):
    a, b = system.does("a", STAYS), system.does("b", STAYS)
    system.read(word(b) >> stop(b))
    with system.opens():
        await system.do(start(a))
        await system.went(a, None)
        await system.do(kv.atomic(word(a) >> stop(a)))
        await system.until(lambda: not system.wanted())
        assert (system.parents.exits(a), system.parents.exits(b)) == (["cancelled"], [])
        assert (system.status(a), system.status(b)) == ("stopped", "stopped")


async def test_wake_never_changes_again(system):
    a, b = system.does("a", STAYS), system.does("b", STAYS)
    with system.opens():
        await system.do(start(a, again="always"))
        await system.do(wake(a) >> wake(b))
    assert held(system, a)["again"] == "always"
    assert held(system, b)["again"] == "on-failure"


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
        assert slow.parents.exits(a) == ["failed", None]
        assert slow.tried(a, "why")[1] == ("restarted" if word is restart else "asked")


async def test_a_stop_ends_the_wait_for_good(slow):
    with slow.opens():
        a = await failed_once(slow)
        await slow.do(stop(a))
        await slow.until(lambda: not slow.wanted())
        await slow.do(wake(a))
        await slow.caught_up()
        assert slow.parents.exits(a) == ["failed"]


async def test_an_ask_that_came_while_it_ran_leaves_no_wait_when_it_fails(slow):
    a = slow.does("a", gated(FAILS))
    with slow.opens():
        await slow.do(start(a))
        await slow.went(a, None)
        await slow.do(wake(a))
        await slow.open(a)
        await slow.went(a, "failed", None)


# --- when it runs again ---


async def test_again_says_what_happens_when_it_ends(system):
    a = system.does("a", fails_first(3))
    b, c = system.does("b", nu.Noop()), system.does("c", FAILS)
    with system.opens():
        await system.do(start(a) >> start(b, again="always") >> start(c, again="never"))
        await system.went(a, "failed", "failed", "failed", None)
        await system.until(lambda: len(system.parents.ids(b)) > 3)
        await system.is_(c, "done")
        assert system.parents.exits(c) == ["failed"]
        why = ["asked", *["failed before"] * 3]
        assert system.tried(a, "ask", "why", "by", "tries") == [
            (1, reason, "", n + 1) for n, reason in enumerate(why)
        ]
        assert set(system.tried(b, "tries")) == {1}


async def test_tries_start_again_after_a_good_end(system):
    a = system.does("a", fails_first(2, nu.Noop()))
    with system.opens():
        await system.do(start(a))
        await system.is_(a, "done")
        await system.do(start(a))
        await system.is_(a, "done")
        assert system.tried(a, "tries") == [1, 2, 3, 1]


# --- attempts ---


async def test_an_attempt_points_to_its_run_while_that_goes(system):
    a = system.does("a", STAYS)
    with system.opens():
        await system.do(start(a, by="gor"))
        await system.until(lambda: system.tried(a, "run") not in ([], [None]))
        (id,) = system.parents.ids(a)
        assert system.read(attempts(a)) == [
            {"run": id, "ask": 1, "why": "asked", "by": "gor", "tries": 1}
        ]
        assert system.read(Run.from_id(id).parent()) == system.parents.ids(system.read(CTL))[0]
        assert system.status(a) == "running"


async def test_a_ticket_holds_the_last_20_attempts(system):
    a = system.does("a", fails_first(24))
    with system.opens():
        await system.do(start(a))
        await system.went(a, *["failed"] * 24, None)
        await system.until(lambda: system.tried(a, "run")[-1])
        assert system.tried(a, "run") == system.parents.ids(a)[-20:]
        assert system.tried(a, "tries") == list(range(6, 26))


async def test_one_that_does_not_build_is_a_failed_run_and_no_error(system):
    a = system.parents.cell("a", "raises")
    with system.opens():
        await system.do(start(a, again="never"))
        await system.is_(a, "done")
        assert system.tried(a, "run", "error") == [(system.parents.ids(a)[0], None)]


async def test_one_that_is_gone_says_so_and_is_not_tried_until_asked(system):
    a = system.does("a", STAYS)
    cell = system.read(kv.atomic(Store.cells[a].extract()))
    system.read(start(a, again="always"))
    system.read(kv.atomic(Store.cells[a].erase()))
    with system.opens():
        await system.is_(a, "done")
        assert system.tried(a, "run", "error") == [(None, f"no cell {a}")]
        await system.caught_up()
        await system.do(kv.atomic(Store.cells[a].set(cell)))
        await system.caught_up()
        assert len(system.tried(a, "ask")) == 1
        await system.do(wake(a))
        await system.went(a, None)


async def test_a_run_of_somebody_else_has_no_ticket(system):
    a = system.does("a", STAYS)
    with system.opens():
        await system.do(start(a))
        await system.went(a, None)
        other = asyncio.create_task(system.parents.cells.run(run(a)))
        await system.went(a, None, None)
        await system.do(stop(a))
        await system.went(a, "cancelled", None)
        assert len(system.tried(a, "run")) == 1
        other.cancel()
        await asyncio.wait([other])


# --- what it follows ---


async def test_wanted_has_only_what_is_left_to_do_and_tickets_stay(system):
    names = {"stays": STAYS, "ends": nu.Noop(), "fails": FAILS, "stopped": STAYS}
    cells = {name: system.does(name, term) for name, term in names.items()}
    with system.opens():
        for name, cell in cells.items():
            await system.do(start(cell, again="never" if name == "fails" else "on-failure"))
        await system.went(cells["stopped"], None)
        await system.do(stop(cells["stopped"]))
        await system.until(lambda: system.wanted() == [cells["stays"]])
        found = {name: system.status(cell) for name, cell in cells.items()}
    assert found == {"stays": "running", "ends": "done", "fails": "done", "stopped": "stopped"}


@pytest.mark.parametrize("parents", ["sqlite"], indirect=True)
async def test_an_ask_reads_nothing_of_the_tickets_that_are_done(system):
    old = [system.does(f"old{n}", nu.Noop()) for n in range(5)]
    a = system.does("a", nu.Noop())
    cells, codec = system.parents.cells, system.parents.codec
    keys, encode, decode = [], codec.encode_key, codec.decode_key

    def noted(key):
        keys.append(key)
        return key

    codec.encode_key = lambda key: encode(noted(key))
    codec.decode_key = lambda row: noted(decode(row))
    with system.opens():
        for cell in (*old, a, a, a):
            await system.do(start(cell))
            await system.is_(cell, "done")
        await system.caught_up()
        ran = system.parents.ids(a)
        for read in (keys, cells.keys, cells.scanned):
            read.clear()
        await system.do(start(a))
        await system.caught_up()
        read = {part for key in (*keys, *cells.keys, *cells.scanned) for part in key}
    assert a in read
    assert not read & {*old, *ran[:-1]}


async def test_one_that_fails_waits_or_is_slow_to_end_holds_up_no_other(slow):
    leaving = nu.TryCatch(log("stays") >> STAYS, finally_=log("leaving") >> gated())
    a, b = slow.does("a", FAILS), slow.does("b", leaving)
    with slow.opens():
        await slow.do(start(a) >> start(b))
        # Its Run begins a moment before its program does.
        await slow.until(lambda: "stays" in slow.parents.said)
        await slow.do(stop(b))
        await slow.until(lambda: "leaving" in slow.parents.said)
        await slow.caught_up()
        assert slow.parents.exits(b) == [None]
        # Asked for while it is still ending, it runs once it has.
        await slow.do(start(b))
        await slow.caught_up()
        assert slow.parents.exits(b) == [None]
        await slow.open(b)
        await slow.went(b, "cancelled", None)
        assert slow.tried(b, "why") == ["asked", "asked"]
        await slow.open(b)


async def test_a_rule_around_ctl_says_how_a_cell_runs(system):
    a = system.parents.does("a", log("a"), cls=["noted"])
    around = [(lambda cell: cell.cls.contains("noted"), lambda program: log("before") >> program)]
    with system.parents.meanwhile(rules(around, body=run(CTL))):
        await system.do(start(a))
        await system.is_(a, "done")
    assert system.parents.said == ["before", "a"]


Dies = nu.host(lambda: __import__("os")._exit(3), name="Dies")


@pytest.mark.parametrize("parents", ["sqlite"], indirect=True)
async def test_a_worker_that_dies_is_a_failure_like_any_other(system, tmp_path):
    files = {"store": Store, "state": State}
    shared = nu.With(
        *(kv.sqlite_navigator(str(tmp_path / f"{at}.db"), tags=(tag,)) for at, tag in files.items())
    )
    a = system.parents.does("a", fails_first(0), cls=["far"])
    b = system.does("b", in_process(log(Dies())))
    around = [(lambda cell: cell.cls.contains("far"), in_process)]
    with system.parents.meanwhile(nu.With(shared, pool(shared), rules(around), body=run(CTL))):
        await system.do(start(a) >> start(b, again="never"))
        await system.is_(b, "done")
        assert system.parents.exits(b) == ["failed"]
        await system.went(a, None)


async def test_many_run_at_once_whatever_the_budget_of_threads(system):
    cells = [system.does(f"c{n}", STAYS) for n in range(6)]
    for cell in cells:
        system.read(start(cell))
    task = asyncio.create_task(nu.arun(run(CTL), system.parents.cells.ctx, max_parallel=2))
    for cell in cells:
        await system.went(cell, None)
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
        await slow.until(lambda: slow.parents.exits(a)[-1:] == [None])
        assert slow.parents.exits(a).count(None) == 1
        assert slow.status(a) == "running"


@pytest.mark.parametrize("parents", ["memory", "sqlite"], indirect=True)
async def test_several_programs_ask_at_once_and_each_ask_counts(system):
    a = system.does("a", nu.Noop())
    with system.opens():
        loop = asyncio.get_running_loop()
        with ThreadPoolExecutor(4) as threads:
            asks = [loop.run_in_executor(threads, system.read, wake(a)) for _ in range(40)]
            await asyncio.gather(*asks)
        await system.is_(a, "done")
        assert system.asks(a) == system.tried(a, "ask")[-1] == 40
        assert set(system.parents.exits(a)) == {"ok"}


# --- closing and opening again ---


async def closing(system, *starts, until):
    """Run ``ctl`` until something holds, then end it."""
    with system.opens() as task:
        for ask in starts:
            await system.do(ask)
        await system.until(until)
        await system.closes(task)


async def test_what_was_cut_off_runs_again_when_the_system_opens(opened):
    with opened() as parents:
        system = Sys(parents, init_ctl(), LONG)
        does = {"job": STAYS, "service": STAYS, "once": STAYS, "waits": FAILS, "ended": nu.Noop()}
        cells = {name: system.does(name, term) for name, term in does.items()}
        cells |= {name: system.does(name, STAYS) for name in ("stopped", "asked")}
        again = {"service": "always", "once": "never", "asked": "never"}
        starts = [start(cell, again=again.get(name, "on-failure")) for name, cell in cells.items()]
        exits = {"job": None, "service": None, "once": None, "stopped": None, "asked": None}
        exits |= {"waits": "failed", "ended": "ok"}
        done = lambda: all(parents.exits(cells[name]) == [how] for name, how in exits.items())  # noqa: E731
        await closing(system, *starts, until=done)
        # All that ran ended with it.
        ended = {name: parents.exits(cells[name]) for name in exits}
        assert ended == {name: [how or "cancelled"] for name, how in exits.items()}
        assert system.status(cells["job"]) == "waiting"

    with opened() as parents:
        system = Sys(parents, init_ctl(), LONG)
        # Asked for in between, while nothing runs.
        system.read(stop(cells["stopped"]) >> start(cells["asked"], again="never"))
        with system.opens():
            for name in ("job", "service", "asked"):
                await system.went(cells[name], "cancelled", None)
            await system.went(cells["waits"], "failed", "failed")
            await system.caught_up()
            going = {cells[name] for name in ("job", "service", "asked", "waits")}
            assert set(system.wanted()) == going
            for name in ("once", "ended", "stopped"):
                assert parents.exits(cells[name]) == ended[name]
            why = {name: system.tried(cell, "why")[1:] for name, cell in cells.items()}
    assert why == {
        "job": ["cut off"],
        "service": ["cut off"],
        "once": [],
        "waits": ["failed before"],
        "ended": [],
        "stopped": [],
        "asked": ["asked"],
    }
