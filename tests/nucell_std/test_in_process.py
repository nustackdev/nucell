"""``in_process``, ``in_pool`` and the presets: cells that run in other processes."""

from __future__ import annotations

import os

import pytest
from cell_model import Held
from run_specs import log

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.run import Here, Run, rules, run
from nucell.store import ROOT, Store
from nucell_std.capture import Printed, printed
from nucell_std.orchestration import run_all, supervise
from nucell_std.pool import in_pool, in_process, pool
from nucell_std.presets import presets
from nucell_std.state import State, state


pytestmark = [
    pytest.mark.timeout(60),
    # In files, as other processes open them too.
    pytest.mark.parametrize("parents", ["sqlite"], indirect=True),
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
    """What a worker holds: the stores of ``parents``, and one of its own kind for output."""
    files = {"store": Store, "state": State, "printed": Printed}
    return nu.With(
        *(kv.sqlite_navigator(str(tmp_path / f"{at}.db"), tags=(tag,)) for at, tag in files.items())
    )


@pytest.fixture
def seen(parents):
    """Reads what was noted so far."""
    parents.cells.run_sync(kv.atomic(ROWS.set([])))
    return lambda: parents.cells.run_sync(kv.atomic(nu.list(ROWS)))


def having(word):
    """Whether a cell has ``word`` in its class, as the function of a rule."""
    return lambda cell: cell.cls.contains(word)


far = having("far")


def echo(parents, name, parent, *cls):
    """A new cell whose program does nothing, of a package that a worker finds too."""
    given = {"spec": "testing.echo", "version": "1.2.0", "cls": list(cls)}
    return parents.cells.made(add, parent, name, **given)


async def test_a_program_runs_there_as_it_would_here(parents, shared, seen):
    inner = Cell.from_id(Here.cell) / "inner"
    a = parents.does("a", note() >> run(inner), cls=["far"])
    b = echo(parents, "inner", a, "noted")
    c = parents.does("c", nu.Int(7), cls=["far"])
    given = [(far, in_process), (having("noted"), noted)]
    program = rules(given, body=run(a) >> log(run(c)))
    await parents.cells.run(pool(shared, spares=1, body=program))
    (what, pid, *here), (rule, inner_pid, *inner_here) = seen()
    assert (what, here) == ("ran", [*parents.ids(a), a, "/a"])
    # The cell it runs is in the same process, with the right parent and the same rules.
    assert (rule, inner_here) == ("a rule", [*parents.ids(b), b, "/a/inner"])
    assert pid == inner_pid != os.getpid()
    assert parents.cells.run_sync(Run.from_id(parents.ids(b)[0]).parent()) == parents.ids(a)[0]
    assert parents.exits(a) == parents.exits(b) == ["ok"]
    assert parents.said == [7]


async def test_from_there_a_cell_goes_on_to_another_process(parents, shared, seen):
    inner = Cell.from_id(Here.cell) / "inner"
    a = parents.does("a", note() >> run(inner), cls=["far"])
    b = echo(parents, "inner", a, "far", "noted")
    program = rules([(far, in_process), (having("noted"), noted)], body=run(a))
    await parents.cells.run(pool(shared, body=program))
    assert len({os.getpid(), *(pid for _, pid, *_ in seen())}) == 3
    assert parents.cells.run_sync(Run.from_id(parents.ids(b)[0]).parent()) == parents.ids(a)[0]


async def test_with_no_rules_in_force_it_can_be_used_by_hand(parents, shared, seen):
    a = parents.does("a", in_process(note()))
    await parents.cells.run(pool(shared, body=run(a)))
    ((_, pid, *here),) = seen()
    assert pid != os.getpid()
    assert here == [*parents.ids(a), a, "/a"]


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
    parents, shared, program, error, said
):
    a = parents.does("a", in_process(program))
    with pytest.raises(error):
        await parents.cells.run(pool(shared, body=run(a)))
    assert parents.exits(a) == ["failed"]
    assert said in parents.cells.run_sync(Run.from_id(parents.ids(a)[0]).error)


async def test_a_cancel_reaches_the_program_there(parents, shared, seen):
    program = nu.TryCatch(note("began") >> nu.Park(), finally_=note("ended"))
    parent = parents.does("parent", supervise())
    a = parents.does("a", in_process(program), parent)
    with parents.meanwhile(pool(shared, body=run(parent))):
        await parents.until(lambda: len(seen()) == 1)
        await parents.cells.run(Cell.from_id(a).detach())
        await parents.went(a, "cancelled")
        await parents.until(lambda: [row[0] for row in seen()] == ["began", "ended"])


class Tag(nu.Fabric):
    def __init__(self, text):
        self.text = text


class TagRef(nu.FabricRef):
    fabric = Tag


async def test_in_pool_uses_the_one_with_the_tag(parents):
    def tagged(tag):
        return pool(nu.With(nu.Bind(Tag, kwargs={"text": tag})), tags=(tag,))

    text = nu.GetAttr(TagRef(), "text")
    both = [parents.does(tag, text, cls=[tag]) for tag in ("one", "two")]
    given = [(having("one"), in_pool("one")), (having("two"), in_pool(nu.Str("t") + "wo"))]
    program = rules(given, body=nu.Sequential(*(log(run(cell)) for cell in both)))
    await parents.cells.run(nu.With(tagged("one"), tagged("two"), body=program))
    assert parents.said == ["one", "two"]


async def test_the_presets_give_a_process_each_and_keep_the_output(parents, shared, seen):
    job = parents.does("job", note() >> run_all(), cls=["mp-children"])
    for name in "ab":
        parents.does(name, note(), job)
    alone = parents.does("alone", nu.print("kept") >> note(), cls=["mp-proc", "capture"])
    lines = kv.atomic(nu.list(printed(Held.id)))
    program = run(job) >> run(alone, into=Held.id) >> log(lines)
    stores = nu.With(shared, pool(shared), rules(presets), body=program)
    await parents.cells.run(stores)
    pids = {here: pid for _, pid, _, _, here in seen()}
    assert pids["/job"] == os.getpid()
    assert len(set(pids.values())) == 4
    assert [[line[2] for line in kept] for kept in parents.said] == [["kept"]]


async def test_a_pool_of_your_own_goes_before_the_presets_so_output_is_kept(parents, shared):
    a = parents.does("a", nu.print("kept"), cls=["far", "capture"])
    lines = kv.atomic(nu.list(printed(Held.id)))
    program = run(a, into=Held.id) >> log(lines)
    given = [(far, in_pool("far")), *presets]
    its_pool = pool(shared, tags=("far",))
    await parents.cells.run(nu.With(shared, its_pool, rules(given), body=program))
    assert [line[2] for line in parents.said[0]] == ["kept"]


async def test_the_presets_leave_a_top_with_no_class_alone(parents, seen):
    """It has no parent whose class could be asked for."""
    a = parents.does("a", note())
    await parents.cells.run(Cell.from_id(a).detach())
    await parents.cells.run(rules(presets, body=run(a)))
    assert [pid for _, pid, *_ in seen()] == [os.getpid()]
