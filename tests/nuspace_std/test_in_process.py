"""``in_process``, ``in_pool`` and the presets: cells that run in other processes."""

from __future__ import annotations

import os

import pytest
from cell_model import Held
from run_specs import log

import nu
import nustd.kv as kv
from nuspace.cell import Cell, add, detach
from nuspace.run import Here, Run, rules, run
from nuspace.store import ROOT, Space
from nuspace_std.capture import Printed, printed
from nuspace_std.orchestration import run_all, supervise
from nuspace_std.pool import in_pool, in_process, pool
from nuspace_std.presets import presets
from nuspace_std.state import State, state


pytestmark = [
    pytest.mark.timeout(60),
    # In files, as other processes open them too.
    pytest.mark.parametrize("planes", ["sqlite"], indirect=True),
]


class Seen(nu.Shape):
    """What programs note in the State of the root."""

    rows = kv.ListRef.slot(list)


ROWS = state(Seen, ROOT).rows

Pid = nu.host(os.getpid, name="Pid")


def note(what="ran"):
    """Notes ``what``, in which process, and what it was told of its run."""
    row = nu.List.of(what, Pid(), Here.run, Here.cell, Here.path)
    return kv.atomic(ROWS.append(row))


def noted(program):
    return nu.TryCatch(program, finally_=note("a rule"))


@pytest.fixture
def shared(tmp_path):
    """What a worker holds: the stores of ``planes``, and one of its own kind for output."""
    files = {"space": Space, "state": State, "printed": Printed}
    return nu.With(
        *(kv.sqlite_navigator(str(tmp_path / f"{at}.db"), tags=(tag,)) for at, tag in files.items())
    )


@pytest.fixture
def seen(planes):
    """Reads what was noted so far."""
    planes.cells.run_sync(kv.atomic(ROWS.set([])))
    return lambda: planes.cells.run_sync(kv.atomic(nu.list(ROWS)))


def echo(planes, name, parent, *cls):
    """A new cell whose program does nothing, of a package that a worker finds too."""
    given = {"spec": "testing.echo", "version": "1.2.0", "cls": list(cls)}
    return planes.cells.made(add, parent, name, **given)


async def test_a_program_runs_there_as_it_would_here(planes, shared, seen):
    inner = Cell.from_id(Here.cell).at("inner")
    a = planes.does("a", note() >> run(inner), cls=["far"])
    b = echo(planes, "inner", a, "noted")
    c = planes.does("c", nu.Int(7), cls=["far"])
    given = {".far": in_process, ".noted": noted}
    program = rules(given, body=run(a) >> log(run(c)))
    await planes.cells.run(pool(shared, spares=1, body=program))
    (what, pid, *here), (rule, inner_pid, *inner_here) = seen()
    assert (what, here) == ("ran", [*planes.ids(a), a, "/a"])
    # The cell it runs is in the same process, with the right parent and the same rules.
    assert (rule, inner_here) == ("a rule", [*planes.ids(b), b, "/a/inner"])
    assert pid == inner_pid != os.getpid()
    assert planes.cells.run_sync(Run.from_id(planes.ids(b)[0]).parent()) == planes.ids(a)[0]
    assert planes.exits(a) == planes.exits(b) == ["ok"]
    assert planes.said == [7]


async def test_from_there_a_cell_goes_on_to_another_process(planes, shared, seen):
    inner = Cell.from_id(Here.cell).at("inner")
    a = planes.does("a", note() >> run(inner), cls=["far"])
    b = echo(planes, "inner", a, "far", "noted")
    program = rules({".far": in_process, ".noted": noted}, body=run(a))
    await planes.cells.run(pool(shared, body=program))
    assert len({os.getpid(), *(pid for _, pid, *_ in seen())}) == 3
    assert planes.cells.run_sync(Run.from_id(planes.ids(b)[0]).parent()) == planes.ids(a)[0]


async def test_with_no_rules_in_force_it_can_be_used_by_hand(planes, shared, seen):
    a = planes.does("a", in_process(note()))
    await planes.cells.run(pool(shared, body=run(a)))
    ((_, pid, *here),) = seen()
    assert pid != os.getpid()
    assert here == [*planes.ids(a), a, "/a"]


Dies = nu.host(lambda: os._exit(3), name="Dies")


@pytest.mark.parametrize(
    ("program", "error", "said"),
    [
        (nu.raise_(KeyError, "there"), KeyError, "KeyError"),
        (log(Dies()), RuntimeError, "CarrierGone"),
    ],
    ids=["raises", "dies"],
)
async def test_an_error_there_and_a_worker_that_dies_are_a_failed_run(
    planes, shared, program, error, said
):
    a = planes.does("a", in_process(program))
    with pytest.raises(error):
        await planes.cells.run(pool(shared, body=run(a)))
    assert planes.exits(a) == ["failed"]
    assert said in planes.cells.run_sync(Run.from_id(planes.ids(a)[0]).error)


async def test_a_cancel_reaches_the_program_there(planes, shared, seen):
    program = nu.TryCatch(note("began") >> nu.Park(), finally_=note("ended"))
    plane = planes.does("plane", supervise())
    a = planes.does("a", in_process(program), plane)
    with planes.meanwhile(pool(shared, body=run(plane))):
        await planes.until(lambda: len(seen()) == 1)
        await planes.cells.run(detach(a))
        await planes.went(a, "cancelled")
        await planes.until(lambda: [row[0] for row in seen()] == ["began", "ended"])


class Tag(nu.Fabric):
    def __init__(self, text):
        self.text = text


class TagRef(nu.FabricRef):
    fabric = Tag


async def test_in_pool_uses_the_one_with_the_tag(planes):
    def tagged(tag):
        return pool(nu.With(nu.Bind(Tag, kwargs={"text": tag})), tags=(tag,))

    text = nu.GetAttr(TagRef(), "text")
    both = [planes.does(tag, text, cls=[tag]) for tag in ("one", "two")]
    given = {".one": in_pool("one"), ".two": in_pool(nu.Str("t") + "wo")}
    program = rules(given, body=nu.Sequential(*(log(run(cell)) for cell in both)))
    await planes.cells.run(nu.With(tagged("one"), tagged("two"), body=program))
    assert planes.said == ["one", "two"]


async def test_the_presets_give_a_process_each_and_keep_the_output(planes, shared, seen):
    job = planes.does("job", note() >> run_all(), cls=["mp-children"])
    for name in "ab":
        planes.does(name, note(), job)
    alone = planes.does("alone", nu.print("kept") >> note(), cls=["mp-proc", "capture"])
    lines = kv.atomic(nu.list(printed(Held.id)))
    program = run(job) >> run(alone, into=Held.id) >> log(lines)
    stores = nu.With(shared, pool(shared), rules(presets), body=program)
    await planes.cells.run(stores)
    pids = {here: pid for _, pid, _, _, here in seen()}
    assert pids["/job"] == os.getpid()
    assert len(set(pids.values())) == 4
    assert [[line[2] for line in kept] for kept in planes.said] == [["kept"]]


async def test_a_pool_of_your_own_goes_before_the_presets_so_output_is_kept(planes, shared):
    a = planes.does("a", nu.print("kept"), cls=["far", "capture"])
    lines = kv.atomic(nu.list(printed(Held.id)))
    program = run(a, into=Held.id) >> log(lines)
    given = {".far": in_pool("far"), **presets}
    far = pool(shared, tags=("far",))
    await planes.cells.run(nu.With(shared, far, rules(given), body=program))
    assert [line[2] for line in planes.said[0]] == ["kept"]
