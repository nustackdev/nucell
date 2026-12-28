"""``keep``: when a term is run again, and how long that waits."""

from __future__ import annotations

import asyncio
import itertools
import time

import pytest
from cell_model import Held
from run_specs import log

import nu
from nucell.cell import Cell, add
from nucell.store import ROOT
from nucell_std.orchestration import keep


pytestmark = pytest.mark.timeout(30)

#: Waits that take no time.
AT_ONCE = {"shortest": 0, "longest": 0}


def fails_on(*turns):
    """Notes which turn it is, counted from one, and fails with that number on some."""
    turn = Held.log.len()
    fails = nu.IfDo(nu.List(turns).contains(turn), nu.raise_(KeyError, turn))
    return log(turn + 1) >> fails


@pytest.mark.parametrize(
    ("again", "fails", "goes_on"),
    [
        ("never", False, False),
        ("never", True, False),
        ("on-failure", False, False),
        ("on-failure", True, True),
        ("always", False, True),
        ("always", True, True),
    ],
)
async def test_again_says_after_which_end_it_runs_again(runs, again, fails, goes_on):
    body = fails_on(*range(100)) if fails else fails_on()
    with runs.meanwhile(keep(body, again=again, **AT_ONCE)) as task:
        if goes_on:
            await runs.until(lambda: len(runs.said) > 5)
            assert not task.done()
            return
        await asyncio.wait([task])
        assert runs.said == [1]
        assert isinstance(task.exception(), KeyError) == fails


async def test_on_failure_is_what_it_does_if_not_said(runs):
    await runs.cells.run(keep(fails_on(1, 2), **AT_ONCE))
    assert runs.said == [1, 2, 3]


async def test_a_cancel_ends_it_too(runs):
    with runs.meanwhile(keep(log("runs") >> nu.Park(), again="always", **AT_ONCE)) as task:
        await runs.until(lambda: runs.said)
        task.cancel()
        await asyncio.wait([task])
    assert task.cancelled()
    assert runs.said == ["runs"]


async def test_after_tries_failures_in_a_row_the_last_error_goes_on(runs):
    body = fails_on(1, 2, 4, 5, 6)
    with pytest.raises(KeyError, match="6"):
        await runs.cells.run(keep(body, again="always", tries=3, **AT_ONCE))
    assert runs.said == [1, 2, 3, 4, 5, 6]


async def test_without_tries_it_never_gives_up(runs):
    await runs.cells.run(keep(fails_on(*range(51)), **AT_ONCE))
    assert len(runs.said) == 51


Now = nu.host(time.monotonic, name="Now")


async def test_the_wait_doubles_and_starts_small_again(runs):
    shortest, longest = 0.01, 0.2
    # Notes when each turn begins and ends. The seventh takes longer than the longest
    # wait, and the ninth ends well.
    noted = Held.log.len()
    long = nu.IfDo(noted == 13, nu.Delay(longest * 1.5))
    fails = nu.IfDo(noted != 18, nu.raise_(KeyError, "x"))
    body = log(Now()) >> long >> log(Now()) >> fails
    with runs.meanwhile(keep(body, again="always", shortest=shortest, longest=longest)):
        await runs.until(lambda: len(runs.said) > 20)
    waits = [
        began - ended for ended, began in zip(runs.said[1:21:2], runs.said[2:21:2], strict=True)
    ]
    least = [0.01, 0.02, 0.04, 0.08, 0.16, 0.2, 0.01, 0.02, 0.01, 0.01]
    assert all(wait >= few * 0.95 for wait, few in zip(waits, least, strict=True)), waits
    assert max(waits[6:]) < longest, waits


async def test_a_wake_cuts_the_wait_short(runs):
    cell = runs.cells.made(add, ROOT, "a")
    change = nu.ReactOnce(Cell.from_id(cell).on_change())

    # Another value each time, as the same one again is no change.
    values = itertools.count()

    def woken():
        runs.cells.run_sync(Cell.from_id(cell).set_attribute("n", next(values)))
        return len(runs.said) == 3

    with runs.meanwhile(keep(fails_on(1, 2), wake=change, shortest=60, longest=60)) as task:
        await runs.until(woken)
        await task


async def test_the_wait_ends_by_itself_when_nothing_wakes_it(runs):
    change = nu.ReactOnce(Cell.from_id(ROOT).on_change())
    await runs.cells.run(keep(fails_on(1), wake=change, shortest=0.01))
    assert runs.said == [1, 2]


async def test_a_wake_that_holds_already_leaves_no_wait(runs):
    came = nu.WaitUntil(Cell.from_id(ROOT).on_change(), Held.log.len() == 1)
    with runs.meanwhile(keep(fails_on(1, 2), wake=came, shortest=60)) as task:
        await runs.until(lambda: len(runs.said) == 2)
        assert not task.done()


async def test_again_is_read_when_the_body_ends(runs):
    body = fails_on(1, 2) >> Held.text.set("never")
    await runs.cells.run(Held.text.set("always") >> keep(body, again=Held.text, **AT_ONCE))
    assert runs.said == [1, 2, 3]


class _Given(nu.Shape):
    again = nu.StrRef.slot()
    tries = nu.IntRef.slot()
    wait = nu.FloatRef.slot()


async def test_every_argument_can_be_a_term(runs):
    wait = {"shortest": _Given.wait, "longest": _Given.wait * 2}
    kept = keep(fails_on(1, 3, 4), again=_Given.again, tries=_Given.tries, **wait)
    with pytest.raises(KeyError, match="4"):
        await runs.cells.run(nu.let(_Given, kept, again="always", tries=2, wait=0.0))


async def test_another_again_is_refused_before_anything_runs(runs):
    with pytest.raises(ValueError, match="never, on-failure, always, not sometimes"):
        await runs.cells.run(keep(log("runs"), again="sometimes"))
    assert not runs.said
