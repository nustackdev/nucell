"""``save`` and ``printed``: what a program prints, kept by run."""

from __future__ import annotations

import pytest
from cell_model import Held
from run_specs import log

import nu
import nustd.kv as kv
from nucell.run import Here, Run, rules, run
from nucell_std.capture import CAP, Printed, capture, printed, save


pytestmark = pytest.mark.timeout(30)


def lines(run):
    held = printed(run)
    return log(kv.atomic(nu.If(held.exists(), nu.list(held), None)))


async def said(runs, program):
    await runs.cells.run(nu.With(kv.memory_navigator(tags=(Printed,)), body=program))
    return runs.said


async def test_it_is_kept_by_run_while_that_goes_and_when_it_fails(runs):
    inner = runs.does("inner", capture(nu.print("in") >> nu.print("no end", end="")))
    fails = nu.print("one") >> save() >> lines(Here.run) >> run(inner) >> nu.raise_(KeyError, "x")
    outer = runs.does("outer", capture(fails))
    quiet = runs.does("quiet", capture(nu.Noop()))
    caught = nu.TryCatch(run(outer, into=Held.id), errors=KeyError, catch=nu.Noop())
    program = (
        caught
        >> kv.atomic(printed(Held.id).append([0, "stdout", "more"]))
        >> lines(Held.id)
        >> lines(Run.from_id(Held.id).children().first())
        >> run(quiet, into=Held.id)
        >> lines(Held.id)
    )
    texts = [found and [line[2] for line in found] for found in await said(runs, program)]
    assert texts == [["one"], ["one", "more"], ["in", "no end"], None]


async def test_as_a_rule_it_keeps_what_matching_cells_print_and_yield(runs):
    a = runs.does("a", nu.let(lambda _: nu.Int(7), _=nu.print("hi")))
    program = rules([(lambda cell: True, capture)], body=log(run(a, into=Held.id))) >> lines(
        Held.id
    )
    seven, kept = await said(runs, program)
    assert (seven, [line[2] for line in kept]) == (7, ["hi"])


async def test_only_the_last_lines_are_kept(runs):
    many = nu.ForRangeDo(0, CAP + 5, lambda n: nu.print(n))
    a = runs.does("a", log(Here.run) >> capture(many) >> lines(Here.run))
    _, kept = await said(runs, run(a))
    assert [line[2] for line in kept] == [str(n) for n in range(5, CAP + 5)]


async def test_a_line_is_kept_when_the_cancel_comes_while_saving_waits_for_the_writer(
    runs, tmp_path
):
    busy = kv.atomic(printed("other").append([0, "stdout", "x"]) >> nu.Delay(0.3))
    saving = nu.Delay(0.05) >> capture(nu.print("kept"), "mine")
    program = nu.ParallelAsync(busy, nu.Race(saving, nu.Delay(0.15))) >> lines("mine")
    store = kv.sqlite_navigator(str(tmp_path / "printed.db"), tags=(Printed,))
    await runs.cells.run(nu.With(store, body=program))
    assert [[line[2] for line in found] for found in runs.said] == [["kept"]]


async def test_with_no_store_the_error_says_so(runs):
    lost = capture(nu.print("a") >> nu.raise_(KeyError, "x"))
    with pytest.raises(LookupError, match="Printed"):
        await runs.run(runs.does("a", lost))
