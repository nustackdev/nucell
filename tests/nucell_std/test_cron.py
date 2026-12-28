"""``/sys/cron``: a cell is woken when one of its times comes."""

from __future__ import annotations

import asyncio
from datetime import datetime

import pytest
from sys_model import Sys, gated

import nu
import nustd.kv as kv
import nustd.time
from nucell.cell import Cell
from nucell.errors import Missing, Refused
from nucell.run import add as add_run
from nucell.spec import find_spec
from nucell_std.sys import init_sys
from nucell_std.sys.cron import CRON, at, at_open, cron, every, next_time, program, remove, times
from nucell_std.sys.cron.shapes import WEEKDAYS
from nucell_std.sys.ctl import CTL, restart, start, stop


pytestmark = pytest.mark.timeout(60)

HOUR, DAY = 3600, 24 * 3600

STAYS = nu.Park()


def when(text):
    """A time by the clock of the machine, in seconds since the epoch."""
    return datetime.fromisoformat(text).timestamp()


@pytest.fixture(autouse=True)
def looks_often(monkeypatch):
    """``cron`` looks at the clock all the time, so a test only has to move it."""
    monkeypatch.setattr(program, "_LOOKS", 0.002)


class Cron(Sys):
    """A system with cells that ``cron`` wakes, on a clock that only a test moves."""

    def __init__(self, parents, clock):
        super().__init__(parents, init_sys())
        self.clock = clock

    def times(self, cell):
        return self.read(nu.Fallback(kv.atomic(times(cell).extract()), None))

    def next(self, cell):
        return self.read(next_time(cell).fallback(None))

    async def ran(self, cell, times):
        """Wait until ``cell`` was asked for that often, and has run for it."""
        await self.asked(cell, times)
        await self.is_(cell, "done")

    async def looked(self):
        """Wait until ``cron`` has looked at the clock and the times as they are."""
        self.lasts += 1
        probe = self.does(f"probe{self.lasts}", nu.Noop())
        await self.do(every(probe, 1))
        # Its arm begins, so ``cron`` runs. Then one more time comes for it, after all others.
        self.clock[0] += 1
        await self.asked(probe, 1)
        await self.do(remove(probe))
        await asyncio.sleep(0.02)


@pytest.fixture
def clock(monkeypatch):
    """The clock of all terms built from here on, a list of one. It stands still."""
    now = [1_800_000_000.0]
    look = nu.host(lambda: now[0], name="Clock")
    monkeypatch.setattr(nustd.time, "time", lambda: nu.Float(look()))
    return now


@pytest.fixture
def system(parents, clock):
    return Cron(parents, clock)


# --- what is set ---


def test_the_words_only_write_also_when_nothing_runs(system, clock):
    a = system.does("a", STAYS)
    assert (system.times(a), system.next(a)) == (None, None)
    nope = Cell.from_path("/nope")
    assert (system.times(nope), system.next(nope)) == (None, None)
    system.read(every(a, HOUR) >> at(a, "03:00", ["mon", "fri"]) >> at_open(a))
    held = system.times(a)
    assert held["every"] == {"seconds": HOUR, "since": clock[0]}
    assert held["at"]["clock"].isoformat() == "03:00:00"
    assert held["at"]["weekdays"] == ["mon", "fri"]
    assert held["opened"] == ""
    assert system.next(a) == clock[0] + HOUR
    assert system.asks(a) == 0
    system.read(remove(a) >> remove(a))
    assert (system.times(a), system.next(a)) == (None, None)


def test_what_is_given_may_be_a_term(system):
    class Given(nu.Shape):
        cell = nu.StrRef.slot()
        seconds = nu.FloatRef.slot()
        clock = nu.StrRef.slot()
        weekdays = nu.ListRef.slot(str)

    a = system.does("a", STAYS)
    g = Given
    words = every(g.cell, g.seconds) >> at(g.cell, g.clock, g.weekdays) >> at_open(g.cell)
    given = {"cell": Cell.from_path("/a"), "seconds": 5, "clock": "03:00"}
    system.read(nu.let(g, words, weekdays=nu.list(("sun",)), **given))
    held = system.times(a)
    assert (held["every"]["seconds"], held["at"]["weekdays"]) == (5, ["sun"])


@pytest.mark.parametrize(
    ("word", "why"),
    [
        (lambda a: every(a, 0), "every 0"),
        (lambda a: every(a, -1), "every -1"),
        (lambda a: at(a, "3am"), "3am"),
        (lambda a: at(a, "25:00"), "hour"),
        (lambda a: at(a, "03:00", []), "weekdays are"),
        (lambda a: at(a, "03:00", ["mon", "noday"]), "noday"),
    ],
)
def test_what_is_no_time_is_refused_and_nothing_is_written(system, word, why):
    a = system.does("a", STAYS)
    with pytest.raises(ValueError, match=why):
        system.read(word(a))
    assert system.times(a) is None


WORDS = {
    "every": lambda cell: every(cell, 5),
    "at": lambda cell: at(cell, "03:00"),
    "at_open": at_open,
    "remove": remove,
}


@pytest.mark.parametrize("word", WORDS.values(), ids=WORDS)
def test_no_such_cell_and_ctl_itself_are_refused(system, word):
    with pytest.raises(Missing, match="nope"):
        system.read(word(Cell.from_path("/nope")))
    with pytest.raises(Refused, match="itself"):
        system.read(word(CTL))


@pytest.mark.parametrize("word", WORDS.values(), ids=WORDS)
def test_without_the_cell_nothing_can_be_set(parents, word):
    a = parents.does("a", STAYS)
    with pytest.raises(Missing, match="sys"):
        parents.cells.run_sync(word(a))


# --- the next time ---


@pytest.mark.parametrize(
    ("since", "clock_", "weekdays", "comes"),
    [
        # 2027-03-03 is a Wednesday.
        ("2027-03-03 02:59", "03:00", WEEKDAYS, "2027-03-03 03:00"),
        ("2027-03-03 03:00", "03:00", WEEKDAYS, "2027-03-04 03:00"),
        ("2027-03-03 12:00", "03:00:30", WEEKDAYS, "2027-03-04 03:00:30"),
        ("2027-03-03 02:00", "03:00", ("wed",), "2027-03-03 03:00"),
        ("2027-03-03 12:00", "03:00", ("wed",), "2027-03-10 03:00"),
        ("2027-03-03 12:00", "03:00", ("tue", "sat"), "2027-03-06 03:00"),
        ("2027-02-28 23:59", "00:00", WEEKDAYS, "2027-03-01 00:00"),
        ("2027-12-31 12:00", "09:30", ("fri",), "2028-01-07 09:30"),
    ],
)
def test_at_is_the_first_such_time_since(system, clock, since, clock_, weekdays, comes):
    a = system.does("a", STAYS)
    clock[0] = when(since)
    system.read(at(a, clock_, weekdays))
    assert system.next(a) == when(comes)


def test_the_first_of_all_times_is_next(system, clock):
    a = system.does("a", STAYS)
    clock[0] = when("2027-03-03 02:30")
    system.read(at(a, "03:00") >> every(a, HOUR))
    assert system.next(a) == when("2027-03-03 03:00")
    system.read(every(a, 60))
    assert system.next(a) == when("2027-03-03 02:31")


def test_the_same_again_changes_nothing_and_another_counts_from_now(system, clock):
    a = system.does("a", STAYS)
    system.read(every(a, HOUR) >> at(a, "03:00") >> at_open(a))
    before = system.times(a)
    clock[0] += 60
    system.read(every(a, HOUR) >> at(a, "03:00") >> at_open(a))
    assert system.times(a) == before
    system.read(every(a, HOUR / 2) >> at(a, "03:00", ["mon"]))
    assert system.times(a)["every"] == {"seconds": HOUR / 2, "since": clock[0]}
    assert system.times(a)["at"]["since"] == clock[0]


# --- it asks ---


async def test_every_asks_each_time_the_seconds_have_gone_by(system, clock):
    a = system.does("a", nu.Noop())
    with system.opens():
        await system.do(every(a, HOUR))
        await system.looked()
        assert system.asks(a) == 0
        for n in (1, 2, 3):
            clock[0] += HOUR
            await system.asked(a, n)
            await system.went(a, *["ok"] * n)
        await system.looked()
        assert system.asks(a) == 3
        assert system.tried(a, "by") == [system.read(CRON)] * 3


async def test_at_asks_once_a_day_and_only_on_its_days(system, clock):
    a, b = system.does("a", nu.Noop()), system.does("b", nu.Noop())
    clock[0] = when("2027-03-03 12:00")
    with system.opens():
        await system.do(at(a, "03:00") >> at(b, "03:00", ["fri"]))
        for day in range(1, 8):
            clock[0] = when("2027-03-03 02:00") + day * DAY
            await system.looked()
            assert system.asks(a) == day - 1
            clock[0] += HOUR
            await system.ran(a, day)
            # Friday is the second day after.
            await system.asked(b, 1 if day >= 2 else 0)


async def test_a_changed_time_holds_at_once(system, clock):
    a = system.does("a", nu.Noop())
    with system.opens():
        await system.do(every(a, HOUR))
        await system.looked()
        await system.do(every(a, 60))
        clock[0] += 61
        await system.asked(a, 1)
        await system.do(every(a, HOUR))
        clock[0] += 600
        await system.looked()
        assert system.asks(a) == 1
        await system.do(remove(a))
        clock[0] += DAY
        await system.looked()
        assert system.asks(a) == 1


async def test_what_was_missed_is_asked_for_once(system, clock):
    a = system.does("a", nu.Noop())
    system.read(every(a, HOUR) >> at(a, "03:00"))
    clock[0] += 5 * DAY + 60
    with system.opens():
        await system.asked(a, 1)
        await system.looked()
        assert system.asks(a) == 1
        assert system.next(a) > clock[0]


async def test_times_that_come_while_it_runs_make_it_run_once_more(system, clock):
    a = system.does("a", gated())
    with system.opens():
        await system.do(start(a) >> every(a, 60))
        # Its attempt points to its Run a moment after that began.
        await system.until(lambda: system.tried(a, "run") not in ([], [None]))
        for n in range(2, 6):
            clock[0] += 60
            await system.asked(a, n)
        await system.caught_up()
        assert system.parents.exits(a) == [None]
        await system.open(a, 2)
        await system.is_(a, "done")
        assert system.parents.exits(a) == ["ok", "ok"]


async def test_one_that_is_stopped_stays_so(system, clock):
    a = system.does("a", nu.Noop())
    system.read(stop(a) >> every(a, 60))
    with system.opens():
        for _ in range(3):
            clock[0] += 60
            await system.looked()
        await system.caught_up()
        assert system.parents.exits(a) == []
        # Its times went by all the same.
        assert system.next(a) > clock[0]


async def test_asking_and_noting_it_are_one_commit(system, clock, monkeypatch):
    a = system.does("a", nu.Noop())
    system.read(every(a, 60))
    before = system.times(a)
    clock[0] += 60
    ask = program.wake
    monkeypatch.setattr(
        program, "wake", lambda *given, **more: ask(*given, **more) >> nu.raise_(KeyError, "x")
    )
    with pytest.raises(KeyError):
        await system.do(cron())
    assert (system.asks(a), system.times(a)) == (0, before)


# --- opening ---


async def test_at_open_asks_once_each_time_the_system_opens(system):
    a = system.does("a", nu.Noop())
    system.read(at_open(a))
    for n in (1, 2, 3):
        with system.opens() as task:
            await system.asked(a, n)
            await system.is_(a, "done")
            # A script that says it on every start changes nothing.
            await system.do(at_open(a))
            # When only ``cron`` begins again, the system has not opened.
            await system.do(restart(CRON))
            await system.went(CRON, *["cancelled"] * (2 * n - 1), None)
            await system.looked()
            assert system.asks(a) == n
            await system.closes(task)


async def test_what_was_cut_off_and_goes_again_is_not_run_once_more_for_a_missed_time(
    system, clock
):
    a = system.does("a", gated())
    system.read(at_open(a) >> every(a, HOUR))
    with system.opens() as task:
        await system.went(a, None)
        await system.closes(task)
    clock[0] += 2 * HOUR
    with system.opens():
        await system.went(a, "cancelled", None)
        await system.looked()
        await system.open(a, 2)
        await system.is_(a, "done")
        assert system.parents.exits(a) == ["cancelled", "ok"]
        # Its times go on.
        clock[0] += HOUR
        await system.went(a, "cancelled", "ok", None)


async def test_set_while_the_system_is_open_it_counts_from_the_next_time(system):
    a = system.does("a", nu.Noop())
    with system.opens() as task:
        await system.went(CRON, None)
        await system.do(at_open(a))
        await system.looked()
        assert system.asks(a) == 0
        await system.closes(task)
    with system.opens():
        await system.asked(a, 1)


async def test_all_that_is_due_when_it_opens_is_one_ask(system, clock):
    a = system.does("a", nu.Noop())
    system.read(every(a, HOUR) >> at(a, "03:00") >> at_open(a))
    clock[0] += 2 * DAY
    with system.opens():
        await system.asked(a, 1)
        await system.looked()
        assert system.asks(a) == 1


@pytest.mark.parametrize("parents", ["sqlite"], indirect=True)
def test_which_opening_it_is_costs_the_same_after_many(system):
    cells = system.parents.cells
    a = system.does("a", nu.Noop())

    def scanned(count):
        """How many keys it comes by after ``count`` more runs of ``ctl``."""
        for _ in range(count):
            cells.run_sync(add_run(CTL))
        system.read(remove(a) >> at_open(a))
        cells.scanned.clear()
        assert system.next(a) is None
        return len(cells.scanned)

    assert scanned(2) == scanned(50)


# --- arms ---


@pytest.mark.parametrize("parents", ["memory", "sqlite"], indirect=True)
async def test_cells_come_and_go_and_the_others_do_not_notice(system, clock):
    a, b = system.does("a", nu.Noop()), system.does("b", nu.Noop())
    with system.opens():
        await system.do(every(a, 60))
        await system.looked()
        await system.do(every(b, 60))
        clock[0] += 60
        await system.ran(a, 1)
        await system.ran(b, 1)
        await system.do(remove(b))
        clock[0] += 60
        await system.ran(a, 2)
        await system.looked()
        await system.do(every(b, 60))
        await system.looked()
        assert system.asks(b) == 1
        clock[0] += 60
        await system.ran(b, 2)
        await system.ran(a, 3)


async def test_it_waits_for_as_long_as_there_is_and_no_longer(system, monkeypatch):
    """With the real wait, on a clock that goes on with it."""
    monkeypatch.undo()
    a = system.does("a", nu.Noop())
    with system.opens():
        await system.do(every(a, 0.05))
        await system.until(lambda: system.asks(a) >= 4)


def test_it_is_a_spec():
    assert find_spec("nucell_std.sys.cron").body is cron
