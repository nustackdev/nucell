"""``save`` and ``printed``: what a program prints, kept by run."""

from __future__ import annotations

import pytest
from cell_model import Held
from run_specs import log

import nu
import nustd.kv as kv
from nuspace.run import Here, Run, run
from nuspace_std.capture import CAP, Printed, capture, printed, save


pytestmark = pytest.mark.timeout(30)


def lines(run):
    held = printed(run)
    return log(kv.atomic(nu.If(held.exists(), nu.list(held), None)))


async def said(runs, program):
    await runs.cells.run(nu.With(kv.memory_navigator(tags=(Printed,)), body=program))
    return runs.said


async def test_it_is_kept_by_run_while_that_goes_and_when_it_fails(runs):
    def kept(program):
        return capture(CAP, body=nu.TryCatch(program, finally_=save(final=True)))

    inner = runs.does("inner", kept(nu.print("in") >> nu.print("no end", end="")))
    fails = nu.print("one") >> save() >> lines(Here.run) >> run(inner) >> nu.raise_(KeyError, "x")
    outer = runs.does("outer", kept(fails))
    quiet = runs.does("quiet", kept(nu.Noop()))
    caught = nu.TryCatch(run(outer, into=Held.id), errors=KeyError, catch=nu.Noop())
    program = (
        caught
        >> kv.atomic(printed(Held.id).append([0, "stdout", "more"]))
        >> lines(Held.id)
        >> lines(Run(Held.id).children().first())
        >> run(quiet, into=Held.id)
        >> lines(Held.id)
    )
    texts = [found and [line[2] for line in found] for found in await said(runs, program)]
    assert texts == [["one"], ["one", "more"], ["in", "no end"], None]


async def test_only_the_last_lines_are_kept(runs):
    many = nu.ForRangeDo(0, CAP + 5, lambda n: nu.print(n))
    a = runs.does("a", log(Here.run) >> capture(CAP, body=many >> save()) >> lines(Here.run))
    _, kept = await said(runs, run(a))
    assert [line[2] for line in kept] == [str(n) for n in range(5, CAP + 5)]


async def test_a_line_is_kept_when_the_cancel_comes_while_saving_waits_for_the_writer(
    runs, tmp_path
):
    busy = kv.atomic(printed("other").append([0, "stdout", "x"]) >> nu.Delay(0.3))
    saving = nu.Delay(0.05) >> capture(CAP, body=nu.print("kept") >> save("mine"))
    program = nu.ParallelAsync(busy, nu.Race(saving, nu.Delay(0.15))) >> lines("mine")
    store = kv.sqlite_navigator(str(tmp_path / "printed.db"), tags=(Printed,))
    await runs.cells.run(nu.With(store, body=program))
    assert [[line[2] for line in found] for found in runs.said] == [["kept"]]


async def test_with_no_store_the_error_says_so(runs):
    lost = capture(
        CAP, body=nu.TryCatch(nu.raise_(KeyError, "x"), finally_=nu.print("a") >> save())
    )
    with pytest.raises(LookupError, match="Printed"):
        await runs.run(runs.does("a", lost))
