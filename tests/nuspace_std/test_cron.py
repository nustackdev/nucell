"""``/sys/cron``: a cell is woken when one of its times comes."""

from __future__ import annotations

import asyncio
from datetime import datetime

import pytest
from sys_model import Sys, gated

import nu
import nustd.kv as kv
import nustd.time
from nuspace.cell import Cell
from nuspace.errors import Missing, Refused
from nuspace.run import add as add_run
from nuspace.spec import find_spec
from nuspace_std.sys import init_sys
from nuspace_std.sys.cron import CRON, at, at_open, cron, every, next_time, program, remove, times
from nuspace_std.sys.cron.shapes import WEEKDAYS
from nuspace_std.sys.ctl import CTL, restart, start, stop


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
    """A space with cells that ``cron`` wakes, on a clock that only a test moves."""

    def __init__(self, planes, clock):
        super().__init__(planes, init_sys())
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
def space(planes, clock):
    return Cron(planes, clock)


# --- what is set ---


def test_the_words_only_write_also_when_nothing_runs(space, clock):
    a = space.does("a", STAYS)
    assert (space.times(a), space.next(a)) == (None, None)
    nope = Cell.from_path("/nope")
    assert (space.times(nope), space.next(nope)) == (None, None)
    space.read(every(a, HOUR) >> at(a, "03:00", ["mon", "fri"]) >> at_open(a))
    held = space.times(a)
    assert held["every"] == {"seconds": HOUR, "since": clock[0]}
    assert held["at"]["clock"].isoformat() == "03:00:00"
    assert held["at"]["weekdays"] == ["mon", "fri"]
    assert held["opened"] == ""
    assert space.next(a) == clock[0] + HOUR
    assert space.asks(a) == 0
    space.read(remove(a) >> remove(a))
    assert (space.times(a), space.next(a)) == (None, None)


def test_what_is_given_may_be_a_term(space):
    class Given(nu.Shape):
        cell = nu.StrRef.slot()
        seconds = nu.FloatRef.slot()
        clock = nu.StrRef.slot()
        weekdays = nu.ListRef.slot(str)

    a = space.does("a", STAYS)
    g = Given
    words = every(g.cell, g.seconds) >> at(g.cell, g.clock, g.weekdays) >> at_open(g.cell)
    given = {"cell": Cell.from_path("/a"), "seconds": 5, "clock": "03:00"}
    space.read(nu.let(g, words, weekdays=nu.list(("sun",)), **given))
    held = space.times(a)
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
def test_what_is_no_time_is_refused_and_nothing_is_written(space, word, why):
    a = space.does("a", STAYS)
    with pytest.raises(ValueError, match=why):
        space.read(word(a))
    assert space.times(a) is None


WORDS = {
    "every": lambda cell: every(cell, 5),
    "at": lambda cell: at(cell, "03:00"),
    "at_open": at_open,
    "remove": remove,
}


@pytest.mark.parametrize("word", WORDS.values(), ids=WORDS)
def test_no_such_cell_and_ctl_itself_are_refused(space, word):
    with pytest.raises(Missing, match="nope"):
        space.read(word(Cell.from_path("/nope")))
    with pytest.raises(Refused, match="itself"):
        space.read(word(CTL))


@pytest.mark.parametrize("word", WORDS.values(), ids=WORDS)
def test_without_the_cell_nothing_can_be_set(planes, word):
    a = planes.does("a", STAYS)
    with pytest.raises(Missing, match="sys"):
        planes.cells.run_sync(word(a))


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
def test_at_is_the_first_such_time_since(space, clock, since, clock_, weekdays, comes):
    a = space.does("a", STAYS)
    clock[0] = when(since)
    space.read(at(a, clock_, weekdays))
    assert space.next(a) == when(comes)


def test_the_first_of_all_times_is_next(space, clock):
    a = space.does("a", STAYS)
    clock[0] = when("2027-03-03 02:30")
    space.read(at(a, "03:00") >> every(a, HOUR))
    assert space.next(a) == when("2027-03-03 03:00")
    space.read(every(a, 60))
    assert space.next(a) == when("2027-03-03 02:31")


def test_the_same_again_changes_nothing_and_another_counts_from_now(space, clock):
    a = space.does("a", STAYS)
    space.read(every(a, HOUR) >> at(a, "03:00") >> at_open(a))
    before = space.times(a)
    clock[0] += 60
    space.read(every(a, HOUR) >> at(a, "03:00") >> at_open(a))
    assert space.times(a) == before
    space.read(every(a, HOUR / 2) >> at(a, "03:00", ["mon"]))
    assert space.times(a)["every"] == {"seconds": HOUR / 2, "since": clock[0]}
    assert space.times(a)["at"]["since"] == clock[0]


# --- it asks ---


async def test_every_asks_each_time_the_seconds_have_gone_by(space, clock):
    a = space.does("a", nu.Noop())
    with space.opens():
        await space.do(every(a, HOUR))
        await space.looked()
        assert space.asks(a) == 0
        for n in (1, 2, 3):
            clock[0] += HOUR
            await space.asked(a, n)
            await space.went(a, *["ok"] * n)
        await space.looked()
        assert space.asks(a) == 3
        assert space.tried(a, "by") == [space.read(CRON)] * 3


async def test_at_asks_once_a_day_and_only_on_its_days(space, clock):
    a, b = space.does("a", nu.Noop()), space.does("b", nu.Noop())
    clock[0] = when("2027-03-03 12:00")
    with space.opens():
        await space.do(at(a, "03:00") >> at(b, "03:00", ["fri"]))
        for day in range(1, 8):
            clock[0] = when("2027-03-03 02:00") + day * DAY
            await space.looked()
            assert space.asks(a) == day - 1
            clock[0] += HOUR
            await space.ran(a, day)
            # Friday is the second day after.
            await space.asked(b, 1 if day >= 2 else 0)


async def test_a_changed_time_holds_at_once(space, clock):
    a = space.does("a", nu.Noop())
    with space.opens():
        await space.do(every(a, HOUR))
        await space.looked()
        await space.do(every(a, 60))
        clock[0] += 61
        await space.asked(a, 1)
        await space.do(every(a, HOUR))
        clock[0] += 600
        await space.looked()
        assert space.asks(a) == 1
        await space.do(remove(a))
        clock[0] += DAY
        await space.looked()
        assert space.asks(a) == 1


async def test_what_was_missed_is_asked_for_once(space, clock):
    a = space.does("a", nu.Noop())
    space.read(every(a, HOUR) >> at(a, "03:00"))
    clock[0] += 5 * DAY + 60
    with space.opens():
        await space.asked(a, 1)
        await space.looked()
        assert space.asks(a) == 1
        assert space.next(a) > clock[0]


async def test_times_that_come_while_it_runs_make_it_run_once_more(space, clock):
    a = space.does("a", gated())
    with space.opens():
        await space.do(start(a) >> every(a, 60))
        # Its attempt points to its Run a moment after that began.
        await space.until(lambda: space.tried(a, "run") not in ([], [None]))
        for n in range(2, 6):
            clock[0] += 60
            await space.asked(a, n)
        await space.caught_up()
        assert space.planes.exits(a) == [None]
        await space.open(a, 2)
        await space.is_(a, "done")
        assert space.planes.exits(a) == ["ok", "ok"]


async def test_one_that_is_stopped_stays_so(space, clock):
    a = space.does("a", nu.Noop())
    space.read(stop(a) >> every(a, 60))
    with space.opens():
        for _ in range(3):
            clock[0] += 60
            await space.looked()
        await space.caught_up()
        assert space.planes.exits(a) == []
        # Its times went by all the same.
        assert space.next(a) > clock[0]


async def test_asking_and_noting_it_are_one_commit(space, clock, monkeypatch):
    a = space.does("a", nu.Noop())
    space.read(every(a, 60))
    before = space.times(a)
    clock[0] += 60
    ask = program.wake
    monkeypatch.setattr(
        program, "wake", lambda *given, **more: ask(*given, **more) >> nu.raise_(KeyError, "x")
    )
    with pytest.raises(KeyError):
        await space.do(cron())
    assert (space.asks(a), space.times(a)) == (0, before)


# --- opening ---


async def test_at_open_asks_once_each_time_the_space_opens(space):
    a = space.does("a", nu.Noop())
    space.read(at_open(a))
    for n in (1, 2, 3):
        with space.opens() as task:
            await space.asked(a, n)
            await space.is_(a, "done")
            # A script that says it on every start changes nothing.
            await space.do(at_open(a))
            # When only ``cron`` begins again, the space has not opened.
            await space.do(restart(CRON))
            await space.went(CRON, *["cancelled"] * (2 * n - 1), None)
            await space.looked()
            assert space.asks(a) == n
            await space.closes(task)


async def test_what_was_cut_off_and_goes_again_is_not_run_once_more_for_a_missed_time(space, clock):
    a = space.does("a", gated())
    space.read(at_open(a) >> every(a, HOUR))
    with space.opens() as task:
        await space.went(a, None)
        await space.closes(task)
    clock[0] += 2 * HOUR
    with space.opens():
        await space.went(a, "cancelled", None)
        await space.looked()
        await space.open(a, 2)
        await space.is_(a, "done")
        assert space.planes.exits(a) == ["cancelled", "ok"]
        # Its times go on.
        clock[0] += HOUR
        await space.went(a, "cancelled", "ok", None)


async def test_set_while_the_space_is_open_it_counts_from_the_next_time(space):
    a = space.does("a", nu.Noop())
    with space.opens() as task:
        await space.went(CRON, None)
        await space.do(at_open(a))
        await space.looked()
        assert space.asks(a) == 0
        await space.closes(task)
    with space.opens():
        await space.asked(a, 1)


async def test_all_that_is_due_when_it_opens_is_one_ask(space, clock):
    a = space.does("a", nu.Noop())
    space.read(every(a, HOUR) >> at(a, "03:00") >> at_open(a))
    clock[0] += 2 * DAY
    with space.opens():
        await space.asked(a, 1)
        await space.looked()
        assert space.asks(a) == 1


@pytest.mark.parametrize("planes", ["sqlite"], indirect=True)
def test_which_opening_it_is_costs_the_same_after_many(space):
    cells = space.planes.cells
    for _ in range(5):
        cells.run_sync(add_run(CTL))
    old = space.planes.ids(CTL)[:-1]
    a = space.does("a", nu.Noop())
    cells.keys.clear()
    cells.scanned.clear()
    space.read(at_open(a))
    assert space.next(a) is None
    read = {part for key in (*cells.keys, *cells.scanned) for part in key}
    assert not read & set(old)


# --- arms ---


@pytest.mark.parametrize("planes", ["memory", "sqlite"], indirect=True)
async def test_cells_come_and_go_and_the_others_do_not_notice(space, clock):
    a, b = space.does("a", nu.Noop()), space.does("b", nu.Noop())
    with space.opens():
        await space.do(every(a, 60))
        await space.looked()
        await space.do(every(b, 60))
        clock[0] += 60
        await space.ran(a, 1)
        await space.ran(b, 1)
        await space.do(remove(b))
        clock[0] += 60
        await space.ran(a, 2)
        await space.looked()
        await space.do(every(b, 60))
        await space.looked()
        assert space.asks(b) == 1
        clock[0] += 60
        await space.ran(b, 2)
        await space.ran(a, 3)


async def test_it_waits_for_as_long_as_there_is_and_no_longer(space, monkeypatch):
    """With the real wait, on a clock that goes on with it."""
    monkeypatch.undo()
    a = space.does("a", nu.Noop())
    with space.opens():
        await space.do(every(a, 0.05))
        await space.until(lambda: space.asks(a) >= 4)


def test_it_is_a_spec():
    assert find_spec("nuspace_std.sys.cron").body is cron
