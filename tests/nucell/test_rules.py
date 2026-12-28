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


def web(cell):
    return cell.cls.contains("web")


def wide(cell):
    return cell.cls.contains("wide")


def every(cell):
    return True


async def waits(cell):
    return False


def called(name):
    return lambda cell: cell.name == name


ASKED = {
    "a class": (wide, True),
    "a class it has not": (lambda cell: cell.cls.contains("nope"), False),
    "a name": (called("card"), True),
    "another name": (called("board"), False),
    "an attribute": (lambda cell: cell.attributes.contains("lang"), True),
    "a value": (lambda cell: cell.attributes.get_item("lang", None) == "de", False),
    "True": (every, True),
    "False": (lambda cell: False, False),
    "a term with no form": (lambda cell: nu.And(web(cell), wide(cell)), True),
    "a NULL": (lambda cell: cell.next().name, False),
    "above it": (lambda cell: web(cell.parent()), True),
    "above it, a walk": (lambda cell: cell.ancestors().filter(wide).exists(), False),
    "inside it": (lambda cell: cell.descendants().exists(), False),
    "beside it": (lambda cell: cell.next().exists().not_(), True),
    "in the store": (lambda cell: Cell.from_path("/board").contains(cell), True),
    "a function in a function": (
        lambda cell: cell.siblings().map(lambda other: other.name == cell.name).any(),
        False,
    ),
    "its runs, with the one that begins": (lambda cell: Runs.by_cell(cell).count() == 1, True),
}


@BOTH
@pytest.mark.parametrize(("function", "yes"), ASKED.values(), ids=ASKED.keys())
async def test_a_rule_is_for_the_cells_its_function_says_yes_to(runs, card, function, yes):
    await runs.cells.run(rules([(function, says("a"))], body=run(card)))
    assert runs.said == (["a", "hi", "/a"] if yes else ["hi"])


class _Held(nu.Shape):
    given = nu.ListRef.slot(object)


@BOTH
@pytest.mark.parametrize(
    "given",
    [
        [(wide, says("a"))],
        ((wide, says("a")),),
        nu.List([(wide, says("a"))]),
        nu.List.of(nu.Tuple.of(wide, says("a"))),
        nu.If(True, [(wide, says("a"))], []),
        _Held.given,
    ],
    ids=["list", "tuple", "form", "computed", "chosen", "mem"],
)
async def test_the_rules_can_be_any_term_that_yields_them(runs, card, given):
    bound = rules(given, body=run(card))
    await runs.cells.run(nu.let(_Held, bound, given=[(wide, says("a"))]))
    assert runs.said == ["a", "hi", "/a"]


async def test_a_cell_that_is_not_under_root_is_asked_for_too(runs, card):
    await runs.cells.run(Cell.from_id(card).detach())
    both = [(wide, says("a")), (lambda cell: cell.parent().exists(), says("b"))]
    await runs.cells.run(rules(both, body=run(card)))
    assert runs.said == ["a", "hi", "/a"]


async def test_a_function_that_raises_lets_no_run_begin(runs, card):
    def bad(cell):
        raise KeyError("in the function")

    for function, error in ((bad, KeyError), (lambda cell: nu.Div(1, 0), ZeroDivisionError)):
        with pytest.raises(error):
            await runs.cells.run(rules([(every, same), (function, same)], body=run(card)))
    assert runs.said == []
    assert await runs.cells.run(Runs.by_cell(card).exists()) is False


async def test_a_function_is_called_once_and_what_it_gives_is_asked_for_each_run(runs, card):
    calls = []

    def late(cell):
        calls.append(cell)
        return cell.cls.contains("late")

    twice = run(card) >> Cell.from_id(card).add_class("late") >> run(card)
    await runs.cells.run(rules([(late, says("a"))], body=twice))
    assert runs.said == ["hi", "a", "hi", "/a"]
    assert len(calls) == 1


@BOTH
async def test_the_rules_are_asked_in_the_commit_that_begins_the_run(runs, card):
    """So by the same state of the system as its content: nobody else can see the run yet."""
    seen = []

    def looks(cell):
        seen.append(runs.cells.run_sync(Runs.by_cell(card).to_list()))
        return Runs.by_cell(cell).exists()

    await runs.cells.run(rules([(looks, says("a"))], body=run(card)))
    assert seen == [[]]
    assert runs.said == ["a", "hi", "/a"]


async def test_a_cell_is_asked_for_as_it_is_when_its_run_begins(runs):
    def late(cell):
        return cell.cls.contains("late")

    cell = runs.does("a", ME.set_class(["late"]) >> log("ran"))
    await runs.cells.run(rules([(late, says("a"))], body=run(cell) >> run(cell)))
    assert runs.said == ["ran", "a", "ran", "/a"]


# --- order, and what adds up ---


async def test_the_first_is_the_outermost_and_an_outer_rules_is_outside(runs, card):
    outer = rules([(every, says("a")), (wide, says("b"))])
    inner = rules([(called("card"), says("c")), (called("no"), says("no")), (every, says("d"))])
    await runs.cells.run(nu.With(outer, inner, body=run(card)))
    assert runs.said == ["a", "b", "c", "d", "hi", "/d", "/c", "/b", "/a"]


async def test_inner_rules_reach_nothing_outside_their_body(runs, card):
    inner = rules([(every, says("b"))], body=run(card))
    beside = nu.TryCatch(rules([(every, says("c"))], body=nu.Raise("x")), catch=nu.Noop())
    await runs.cells.run(
        rules([(every, says("a"))], body=inner >> beside >> run(card)) >> run(card)
    )
    assert runs.said == ["a", "b", "hi", "/b", "/a", "a", "hi", "/a", "hi"]


async def test_unbind_starts_clean(runs, card):
    clean = nu.Unbind(Rules, run(card) >> rules([(every, says("b"))], body=run(card)))
    await runs.cells.run(rules([(every, says("a"))], body=clean))
    assert runs.said == ["hi", "b", "hi", "/b"]


async def test_no_rules_change_nothing(runs, card):
    bound = RulesRef().exists()
    assert await runs.cells.run(nu.Tuple.of(bound, rules([], body=bound))) == (False, True)
    await runs.cells.run(rules([], body=run(card)))
    assert runs.said == ["hi"]


async def test_a_list_that_changes_while_they_are_bound_changes_no_rule(runs, card):
    bound = rules(_Held.given, body=_Held.given.clear() >> run(card))
    await runs.cells.run(nu.let(_Held, bound, given=[(every, says("a"))]))
    assert runs.said == ["a", "hi", "/a"]


# --- runs inside runs ---


async def test_rules_reach_runs_at_any_depth(runs):
    def inside_a(cell):
        return called("c")(cell).and_(cell.ancestors().filter(called("a")).exists())

    a = runs.does("a", log("in a") >> run(ME / "b"))
    b = runs.does("b", run(ME / "c"), parent=a)
    runs.cell("c", "say", parent=b)
    await runs.cells.run(rules([(called("a"), says("1")), (inside_a, says("2"))], body=run(a)))
    assert runs.said == ["1", "in a", "2", "hi", "/2", "/1"]


async def test_a_program_binds_rules_for_the_cells_it_runs_and_not_for_itself(runs):
    child = run(ME / "child")
    parent = runs.does(
        "parent", rules([(every, says("own"))], body=log("parent") >> child) >> child
    )
    runs.cell("child", "say", parent=parent)
    await runs.cells.run(rules([(called("child"), says("outer"))], body=run(parent)))
    own = ["outer", "own", "hi", "/own", "/outer"]
    assert runs.said == ["parent", *own, "outer", "hi", "/outer"]


# --- what a transform can do ---


async def test_a_transform_has_the_here_of_the_cell_it_is_around(runs):
    def tells(program):
        return log(Here.cell, Here.path, Here.run) >> program

    child = runs.cell("child", "say")
    outer = runs.does("outer", run(child))
    await runs.cells.run(rules([(every, tells)], body=run(outer)))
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
    assert await runs.cells.run(rules([(every, transform)], body=run(cell))) == yields


async def test_a_transform_can_catch_the_error_of_the_program(runs):
    def catches(program):
        return nu.TryCatch(program, catch=log("caught"))

    cell = runs.does("a", nu.Raise("x"))
    caught = rules([(every, catches)], body=run(cell))
    await runs.cells.run(caught)
    assert runs.said == ["caught"]
    (id,) = await runs.cells.run(Runs.by_cell(cell).to_list())
    assert await runs.cells.run(Run.from_id(id).exit) == "ok"


async def test_a_transform_runs_a_cell_without_the_rules(runs, card):
    logger = runs.cell("logger", "say", "args = {'text': 'logged'}")

    def logs(program):
        return nu.Unbind(Rules, run(logger)) >> program

    await runs.cells.run(rules([(every, logs)], body=run(card)))
    assert runs.said == ["logged", "hi"]


# --- refused when they are bound, before the body ---


@pytest.mark.parametrize(
    ("given", "reason"),
    [
        ({".web": same}, "the rules are of type dict, not a list"),
        (web, "the rules are of type function, not a list"),
        (nu.Dict.of(a=1).get_item("b", None), "the rules are of type NoneType"),
        ([web, same], "a rule is a function and a transform, not <function web"),
        ([(web, same), (web,)], "a rule is a function and a transform, not \\(<function web"),
        ([(web, same, same)], "a rule is a function and a transform, not"),
        ([(".web", same)], "the function of a rule is of type str, it can't be called"),
        ([(True, same)], "the function of a rule is of type bool, it can't be called"),
        ([(waits, same)], "the function of a rule is async, and it can't wait"),
        ([(web, None)], "the transform of a rule is of type NoneType, it can't be called"),
        (nu.List.of(nu.Tuple.of(web, nu.Str("x"))), "the transform of a rule is of type str"),
    ],
)
async def test_a_bad_rule_is_refused_before_the_body(runs, given, reason):
    with pytest.raises(TypeError, match=reason):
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
        await runs.cells.run(rules([(called("card"), same), (wide, transform)], body=run(card)))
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
    for term in (run(cell), rules([(every, same)], body=run(cell))):
        with pytest.raises(Unbuildable) as raised:
            await runs.cells.run(term)
        said.append(str(raised.value))
    assert said[0] == said[1]


async def test_a_transform_that_fails_while_it_runs_fails_the_run(runs, card):
    def fails(program):
        return program >> log(nu.Div(1, 0))

    with pytest.raises(ZeroDivisionError):
        await runs.cells.run(rules([(every, fails)], body=run(card)))
    (id,) = await runs.cells.run(Runs.by_cell(card).to_list())
    exit, error = await runs.cells.run(nu.Tuple.of(Run.from_id(id).exit, Run.from_id(id).error))
    assert (exit, error) == ("failed", "ZeroDivisionError: division by zero")
    assert runs.said == ["hi"]


# --- where it runs ---


def test_in_a_sync_run(runs, card):
    runs.cells.run_sync(rules([(every, says("a"))], body=run(card)))
    assert runs.said == ["a", "hi", "/a"]


async def test_on_threads(runs, card):
    both = rules([(every, says("a"))], body=nu.ParallelThreaded(run(card), run(card)))
    await nu.arun(both, runs.cells.ctx, max_parallel=2)
    assert sorted(runs.said) == sorted(["a", "hi", "/a"] * 2)


async def test_side_by_side_each_branch_has_its_own(runs):
    cells = [runs.does(f"n{n}", nu.Delay(0) >> Held.log.append(ME.name)) for n in range(3)]
    branches = [
        rules([(every, lambda program, n=n: program >> log(f"{n}"))], body=run(cell))
        for n, cell in enumerate(cells)
    ]
    await runs.cells.run(nu.ParallelAsync(*branches))
    assert sorted(runs.said) == ["0", "1", "2", "n0", "n1", "n2"]


async def test_a_transform_that_waits_is_cancelled_with_the_run(runs, card):
    def parks(program):
        return nu.TryCatch(program >> nu.Park(), finally_=log("out"))

    with runs.meanwhile(rules([(every, parks)], body=run(card))) as task:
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
    await runs.cells.run(nu.With(rules([(every, noted)]), nu.Bind(PyBrace, kwargs=venv), body=cell))
    assert here == [os.getpid()]
    assert runs.said != here


async def test_a_function_that_reads_the_store_does_so_for_each_run(runs, card):
    def on(cell):
        return cell.cls.contains(Cell.from_id(ROOT).attributes["on"])

    looped = nu.ForEachDo(
        ["wide", "nope"], lambda word: Cell.from_id(ROOT).set_attribute("on", word) >> run(card)
    )
    await runs.cells.run(rules([(on, says("a"))], body=looped))
    assert runs.said == ["a", "hi", "/a", "hi"]
