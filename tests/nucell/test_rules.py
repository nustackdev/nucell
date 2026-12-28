"""``rules``: which programs get transformed, in what order, and what happens when that goes wrong."""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest
import run_specs
from cell_model import Held
from run_model import content
from run_specs import ME, log

import nu
from nu.engine.validation import ValidationError
from nu.meta import PyBrace
from nucell.cell import Cell, add
from nucell.errors import Unbuildable
from nucell.run import Here, Rules, RulesRef, Run, Runs, rules, run
from nucell.store import ROOT


pytestmark = pytest.mark.timeout(30)

BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)


def says(name):
    """A transform that says ``name`` before the program and ``/name`` after it."""
    return lambda program: log(name) >> program >> log(f"/{name}")


def same(program):
    return program


@pytest.fixture
def card(runs):
    """``/board/card``, which says ``hi`` and is a ``.web.wide`` with the attribute ``lang=en``."""
    made = runs.cells.made
    board = made(add, ROOT, "board", cls=["web"])
    has = {"cls": ["web", "wide"], "attributes": {"lang": "en"}}
    return made(add, board, "card", **has, **content("say"))


# --- which cells ---


def computed(selector, transform):
    """The rules of one selector that is a term."""
    return nu.dict(nu.List.of(nu.Tuple.of(selector, transform)))


@BOTH
@pytest.mark.parametrize(
    ("selector", "matches"),
    [
        (".wide", True),
        (".nope", False),
        ("card", True),
        ("board", False),
        ("[lang=en]", True),
        ("[lang=de]", False),
        ("*", True),
        (".web .wide", True),
        (".web > .web[lang=en]", True),
        ("card .web", False),
        ("board, .wide", True),
        (".wide:not(.web)", False),
        (":scope > *", False),
        ("board:has(> .wide) > :scope:last-child", True),
    ],
)
async def test_a_rule_is_for_the_cells_its_selector_matches(runs, card, selector, matches):
    await runs.cells.run(rules({selector: says("a")}, body=run(card)))
    assert runs.said == (["a", "hi", "/a"] if matches else ["hi"])
    assert await runs.cells.run(Cell.from_id(card).matches(selector)) == matches


class _Held(nu.Shape):
    given = nu.DictRef.slot(object)


@BOTH
@pytest.mark.parametrize(
    "given",
    [
        {".wide": says("a")},
        nu.Dict({".wide": says("a")}),
        computed(nu.Str(".") + "wide", says("a")),
        nu.If(True, {".wide": says("a")}, {}),
        _Held.given,
    ],
    ids=["dict", "form", "computed", "chosen", "mem"],
)
async def test_the_rules_can_be_any_term_that_yields_them(runs, card, given):
    bound = rules(given, body=run(card))
    await runs.cells.run(nu.let(_Held, bound, given={".wide": says("a")}))
    assert runs.said == ["a", "hi", "/a"]


async def test_a_cell_that_is_not_under_root_is_matched_by_what_it_has(runs, card):
    await runs.cells.run(Cell.from_id(card).detach())
    both = {".wide": says("a"), "board .wide": says("b")}
    await runs.cells.run(rules(both, body=run(card)))
    assert runs.said == ["a", "hi", "/a"]


def test_many_rules_read_no_more_than_one(runs, card):
    def reads(count):
        runs.cells.keys.clear()
        given = {f".nope{n} .wide[lang=en]": same for n in range(count)}
        runs.cells.run_sync(rules(given, body=run(card)))
        return len(runs.cells.keys)

    reads(1)  # The first run of a cell reads a little more than the next ones.
    assert reads(20) == reads(1)


@BOTH
async def test_the_rules_are_matched_in_the_commit_that_begins_the_run(runs, card):
    """So by the same state of the system as its content: nobody else can see the run yet."""
    seen = []

    class Looks:
        @property
        def pairs(self):
            seen.append(runs.cells.run_sync(Runs.by_cell(card).to_list()))
            return ()

    await nu.arun(run(card), runs.cells.ctx.bind(Rules, Looks()))
    assert seen == [[]]
    assert runs.said == ["hi"]


async def test_a_cell_is_matched_as_it_is_when_its_run_begins(runs):
    cell = runs.does("a", ME.set_class(["late"]) >> log("ran"))
    await runs.cells.run(rules({".late": says("a")}, body=run(cell) >> run(cell)))
    assert runs.said == ["ran", "a", "ran", "/a"]


# --- order, and what adds up ---


async def test_the_first_is_the_outermost_and_an_outer_rules_is_outside(runs, card):
    outer = rules({"*": says("a"), ".wide": says("b")})
    inner = rules({"card": says("c"), ".nope": says("no"), "*": says("d")})
    await runs.cells.run(nu.With(outer, inner, body=run(card)))
    assert runs.said == ["a", "b", "c", "d", "hi", "/d", "/c", "/b", "/a"]


async def test_inner_rules_reach_nothing_outside_their_body(runs, card):
    inner = rules({"*": says("b")}, body=run(card))
    beside = nu.TryCatch(rules({"*": says("c")}, body=nu.Raise("x")), catch=nu.Noop())
    await runs.cells.run(rules({"*": says("a")}, body=inner >> beside >> run(card)) >> run(card))
    assert runs.said == ["a", "b", "hi", "/b", "/a", "a", "hi", "/a", "hi"]


async def test_unbind_starts_clean(runs, card):
    clean = nu.Unbind(Rules, run(card) >> rules({"*": says("b")}, body=run(card)))
    await runs.cells.run(rules({"*": says("a")}, body=clean))
    assert runs.said == ["hi", "b", "hi", "/b"]


async def test_no_rules_change_nothing(runs, card):
    bound = RulesRef().exists()
    assert await runs.cells.run(nu.Tuple.of(bound, rules({}, body=bound))) == (False, True)
    await runs.cells.run(rules({}, body=run(card)))
    assert runs.said == ["hi"]


async def test_a_dict_that_changes_while_they_are_bound_changes_no_rule(runs, card):
    bound = rules(_Held.given, body=_Held.given.clear() >> run(card))
    await runs.cells.run(nu.let(_Held, bound, given={"*": says("a")}))
    assert runs.said == ["a", "hi", "/a"]


# --- runs inside runs ---


async def test_rules_reach_runs_at_any_depth(runs):
    a = runs.does("a", log("in a") >> run(ME / "b"))
    b = runs.does("b", run(ME / "c"), parent=a)
    runs.cell("c", "say", parent=b)
    await runs.cells.run(rules({"a": says("1"), "a c": says("2")}, body=run(a)))
    assert runs.said == ["1", "in a", "2", "hi", "/2", "/1"]


async def test_a_program_binds_rules_for_the_cells_it_runs_and_not_for_itself(runs):
    child = run(ME / "child")
    parent = runs.does("parent", rules({"*": says("own")}, body=log("parent") >> child) >> child)
    runs.cell("child", "say", parent=parent)
    await runs.cells.run(rules({"child": says("outer")}, body=run(parent)))
    own = ["outer", "own", "hi", "/own", "/outer"]
    assert runs.said == ["parent", *own, "outer", "hi", "/outer"]


# --- what a transform can do ---


async def test_a_transform_has_the_here_of_the_cell_it_is_around(runs):
    def tells(program):
        return log(Here.cell, Here.path, Here.run) >> program

    child = runs.cell("child", "say")
    outer = runs.does("outer", run(child))
    await runs.cells.run(rules({"*": tells}, body=run(outer)))
    ids = [(await runs.cells.run(Runs.by_cell(cell).to_list()))[0] for cell in (outer, child)]
    assert runs.said == [outer, "/outer", ids[0], child, "/child", ids[1], "hi"]


class Given(nu.Shape):
    """What a transform binds."""

    n = nu.IntRef.slot()


@pytest.mark.parametrize(
    ("transform", "yields"),
    [
        (same, 1),
        (lambda program: nu.let(Given, program, n=5), 5),
        (lambda _: nu.Int(7), 7),
        (lambda program: nu.Int(program) + 1, 2),
    ],
    ids=["nothing", "binds", "replaces", "changes the value"],
)
async def test_the_run_yields_what_the_transformed_program_does(runs, transform, yields):
    cell = runs.does("a", nu.TryCatch(Given.n, errors=LookupError, catch=nu.Int(1)))
    assert await runs.cells.run(rules({"*": transform}, body=run(cell))) == yields


async def test_a_transform_can_catch_the_error_of_the_program(runs):
    cell = runs.does("a", nu.Raise("x"))
    caught = rules({"*": lambda program: nu.TryCatch(program, catch=log("caught"))}, body=run(cell))
    await runs.cells.run(caught)
    assert runs.said == ["caught"]
    (id,) = await runs.cells.run(Runs.by_cell(cell).to_list())
    assert await runs.cells.run(Run.from_id(id).exit) == "ok"


async def test_a_transform_runs_a_cell_without_the_rules(runs, card):
    logger = runs.cell("logger", "say", "args = {'text': 'logged'}")

    def logs(program):
        return nu.Unbind(Rules, run(logger)) >> program

    await runs.cells.run(rules({"*": logs}, body=run(card)))
    assert runs.said == ["logged", "hi"]


# --- refused when they are bound, before the body ---


@pytest.mark.parametrize(
    ("given", "error", "reason"),
    [
        ({".": same}, ValueError, "position 1: expected a class"),
        ({".web": same, "": same}, ValueError, "position 0: expected a name"),
        ({"> .web": same}, ValueError, "position 0: nothing stands before '>'"),
        (computed(nu.Str("> ") + ".web", same), ValueError, "nothing stands before '>'"),
        ({".web": None}, TypeError, "the rule '.web' is of type NoneType, not a function"),
        ({".web": (same,)}, TypeError, "is of type tuple, not a function"),
        ([".web", same], TypeError, "the rules are of type list, not a dict"),
        (nu.Dict.of(a=1).get_item("b", None), TypeError, "the rules are of type NoneType"),
    ],
)
async def test_a_bad_rule_is_refused_before_the_body(runs, given, error, reason):
    with pytest.raises(error, match=reason):
        await runs.cells.run(rules(given, body=log("ran")))
    assert runs.said == []


# --- failures of a run ---


def broken(program):
    raise KeyError("in the transform")


@pytest.mark.parametrize(
    ("transform", "reason", "cause"),
    [
        (broken, "KeyError: 'in the transform'", KeyError),
        (lambda _: 5, "returned int, not a Nu term", TypeError),
        (lambda _: nu.Race(nu.Int(1), nu.Int(2)), "ValidationError: ", ValidationError),
        (lambda _: nu.Iter([1]), "the program is a stream", ValidationError),
    ],
)
async def test_a_transform_that_gives_no_program_is_unbuildable(
    runs, card, transform, reason, cause
):
    with pytest.raises(Unbuildable) as raised:
        await runs.cells.run(rules({"card": same, ".wide": transform}, body=run(card)))
    message = str(raised.value)
    assert message.startswith(f"cell /board/card ({card}) does not build from running.say: ")
    assert reason in message
    assert isinstance(raised.value.__cause__, cause)
    (id,) = await runs.cells.run(Runs.by_cell(card).to_list())
    exit, error = await runs.cells.run(nu.Tuple.of(Run.from_id(id).exit, Run.from_id(id).error))
    assert exit == "failed"
    assert reason in error
    assert runs.said == []


@pytest.mark.parametrize(
    ("spec", "args"),
    [("say", "args = {'text': x}"), ("nope", ""), ("raises", ""), ("returns", "")],
)
async def test_a_spec_that_gives_no_term_reads_as_without_rules(runs, spec, args):
    cell = runs.cell("a", spec, args)
    said = []
    for term in (run(cell), rules({"*": same}, body=run(cell))):
        with pytest.raises(Unbuildable) as raised:
            await runs.cells.run(term)
        said.append(str(raised.value))
    assert said[0] == said[1]


async def test_a_transform_that_fails_while_it_runs_fails_the_run(runs, card):
    def fails(program):
        return program >> log(nu.Div(1, 0))

    with pytest.raises(ZeroDivisionError):
        await runs.cells.run(rules({"*": fails}, body=run(card)))
    (id,) = await runs.cells.run(Runs.by_cell(card).to_list())
    exit, error = await runs.cells.run(nu.Tuple.of(Run.from_id(id).exit, Run.from_id(id).error))
    assert (exit, error) == ("failed", "ZeroDivisionError: division by zero")
    assert runs.said == ["hi"]


# --- where it runs ---


def test_in_a_sync_run(runs, card):
    runs.cells.run_sync(rules({"*": says("a")}, body=run(card)))
    assert runs.said == ["a", "hi", "/a"]


async def test_on_threads(runs, card):
    both = rules({"*": says("a")}, body=nu.ParallelThreaded(run(card), run(card)))
    await nu.arun(both, runs.cells.ctx, max_parallel=2)
    assert sorted(runs.said) == sorted(["a", "hi", "/a"] * 2)


async def test_side_by_side_each_branch_has_its_own(runs):
    cells = [runs.does(f"n{n}", nu.Delay(0) >> Held.log.append(ME.name)) for n in range(3)]
    branches = [
        rules({"*": lambda program, n=n: program >> log(f"{n}")}, body=run(cell))
        for n, cell in enumerate(cells)
    ]
    await runs.cells.run(nu.ParallelAsync(*branches))
    assert sorted(runs.said) == ["0", "1", "2", "n0", "n1", "n2"]


async def test_a_transform_that_waits_is_cancelled_with_the_run(runs, card):
    def parks(program):
        return nu.TryCatch(program >> nu.Park(), finally_=log("out"))

    with runs.meanwhile(rules({"*": parks}, body=run(card))) as task:
        await runs.until(lambda: runs.said == ["hi"])
        task.cancel()
        await asyncio.wait([task])
    assert runs.said == ["hi", "out"]
    (id,) = await runs.cells.run(Runs.by_cell(card).to_list())
    assert await runs.cells.run(Run.from_id(id).exit) == "cancelled"


async def test_a_program_built_in_a_brace_is_wrapped_here(runs):
    path = os.pathsep.join([str(Path(run_specs.__file__).parent), *filter(None, sys.path)])
    venv = {"python": sys.executable, "env": {**os.environ, "PYTHONPATH": path}}
    here = []

    def noted(program):
        here.append(os.getpid())
        return program

    cell = run(runs.cell("a", "built_in"))
    await runs.cells.run(nu.With(rules({"*": noted}), nu.Bind(PyBrace, kwargs=venv), body=cell))
    assert here == [os.getpid()]
    assert runs.said != here


async def test_rules_read_when_they_open_reach_the_next_run(runs, card):
    given = computed(nu.Str(Cell.from_id(ROOT).attributes["on"]), says("a"))
    looped = nu.ForEachDo(
        [".wide", ".nope"],
        lambda on: Cell.from_id(ROOT).set_attribute("on", on) >> rules(given, body=run(card)),
    )
    await runs.cells.run(looped)
    assert runs.said == ["a", "hi", "/a", "hi"]
