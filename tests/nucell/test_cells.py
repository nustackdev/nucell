"""``Cells``: making them, keeping some, one or a value from them, and going on from all of them."""

from __future__ import annotations

from functools import partial

import pytest
from cell_model import TO_MANY, TO_ONE, Held, Meaning, grow, none, random_selector, seeded, spell

import nu
import nustd.kv as kv
from nucell.cell import Cell, Cells, add, make
from nucell.errors import Missing, Refused
from nucell.run import Run, Runs
from nucell.store import ROOT, Store


BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)
WAYS = pytest.mark.parametrize("how", ["sync", "async"])

ROOT_CELL = Cell.from_id(ROOT)


def web(c):
    return c.cls.contains("web")


def called(name):
    return lambda c: c.name == name


@pytest.fixture
def ids(cells):
    """The cells by name::

    /
    ├── a       .web
    │   ├── a1  .web
    │   │   └── deep
    │   └── a2
    ├── b
    │   └── b1  .web
    └── c       .web

    loose       a top, with no name
    """
    ids = {"root": ROOT}
    for name, parent, cls in (
        ("a", "root", ["web"]),
        ("b", "root", []),
        ("c", "root", ["web"]),
        ("a1", "a", ["web"]),
        ("a2", "a", []),
        ("b1", "b", ["web"]),
        ("deep", "a1", []),
    ):
        ids[name] = cells.made(add, ids[parent], name, cls=cls)
    ids["loose"] = cells.made(make)
    return ids


@pytest.fixture
def named(cells, ids):
    """The names of what a stream of ids has."""
    names = {id: name for name, id in ids.items()}

    async def named(found):
        return " ".join([names[id] for id in await cells.run(found.to_list())])

    return named


# --- making them ---


async def test_any_number_of_cells_each_once_in_the_order_given(ids, named):
    a, b, c = (Cell.from_id(ids[name]) for name in "abc")
    for given, found in (
        ((), ""),
        ((b,), "b"),
        ((b, a, b), "b a"),
        ((ids["b"], nu.Str(ids["a"]) + ""), "b a"),
        (([ids["c"], ids["a"], ids["c"]], b), "c a b"),
        ((nu.List.of(c, b.id),), "c b"),
        ((a.children(), a, a.first_child(), ROOT_CELL.children()), "a1 a2 a b c"),
        ((ROOT_CELL.children().reversed(),), "c b a"),
        ((ROOT_CELL.children().to_list(), Cells.of()), "a b c"),
        # not there
        ((Cell.from_path("/nope"), b, "nope", [ids["a"], "nope"], "/a", ""), "b a"),
        ((Cell.from_path("/nope").children(), Cell.from_id("nope").name), ""),
    ):
        assert await named(Cells.of(*given)) == found
        assert await named(Cells.of(c).union(*given)) == " ".join(
            ["c", *(name for name in found.split() if name != "c")]
        )


async def test_it_goes_wherever_a_stream_goes(cells, ids):
    await cells.run(Held.log.set([]))
    await cells.run(nu.ForEachDo(ROOT_CELL.children(), lambda id: Held.log.append(id)))
    assert await cells.run(Held.log) == [ids["a"], ids["b"], ids["c"]]
    assert await cells.run(ROOT_CELL.children().count()) == 3
    assert await cells.run(ROOT_CELL.children().to_set()) == {ids["a"], ids["b"], ids["c"]}


# --- keeping some ---


@BOTH
async def test_a_test_is_a_function_or_some_cells(cells, ids, named):
    every, a = ROOT_CELL.descendants(), Cell.from_id(ids["a"])
    for test, fit in (
        (web, "a a1 b1 c"),
        (lambda c: c.children().exists(), "a a1 b"),
        (lambda c: c.children().filter(web).exists(), "a b"),
        (lambda c: c.parent().contains(ids["a2"]), "a a1 a2 b c"),
        (a, "a"),
        (a.descendants(), "a1 deep a2"),
        (Cells.of(ids["c"], ROOT, a), "a c"),
        (Cell.from_path("/nope"), ""),
        (Cells.of(), ""),
        ([ids["c"], "nope", ids["a"]], "a c"),
        (Cells.of(ids["c"], ROOT).to_list(), "c"),
        (partial(lambda name, c: c.name == name, "b"), "b"),
        # reads NULL for every one
        (lambda c: c.attributes.get_item("no", nu.NullForm()), ""),
    ):
        assert await named(every.filter(test)) == fit
        left = [name for name in "a a1 deep a2 b b1 c".split() if name not in fit.split()]
        assert await named(every.exclude(test)) == " ".join(left)


def test_what_can_be_no_test_is_refused():
    for test in (Run.from_id("x"), Runs.tops(), 3, None):
        for keep in (Cells.tops().filter, Cells.tops().exclude):
            with pytest.raises(TypeError, match="a test is a function, a Cell or some to be one"):
                keep(test)


async def test_filters_go_on_from_filters(ids, named):
    every = ROOT_CELL.descendants()
    assert await named(
        every.filter(web).exclude(called("c")).filter(lambda c: c.parent().exists())
    ) == ("a a1 b1")
    assert (
        await named(every.filter(every.filter(every.filter(web)).exclude(called("a")))) == "a1 b1 c"
    )
    assert await named(every.exclude(every.exclude(web))) == "a a1 b1 c"


@WAYS
async def test_a_bad_selector_is_refused_even_with_no_cell_to_try_it_on(cells, ids, read):
    for some in (ROOT_CELL.children(), Cells.of()):
        for tested in (some.filter("[name"), some.exclude("[name")):
            with pytest.raises(ValueError, match=r"^selector '\[name', position 5: "):
                await read(tested.to_list())


# --- one of them, or a value ---


@WAYS
async def test_one_of_them(cells, ids, read):
    some = ROOT_CELL.children()
    for one, name in (
        (some.first(), "a"),
        (some.last(), "c"),
        (some.nth(0), "a"),
        (some.nth(nu.Int(1) + 1), "c"),
        (some.nth(3), None),
        (some.nth(-1), None),
        (some.nth(nu.NullForm()), None),
        (some.filter(called("nope")).first(), None),
        (some.filter(called("nope")).last(), None),
        (some.filter(called("nope")).nth(0), None),
    ):
        assert none(await read(one)) == ids.get(name)
        assert none(await read(one.name)) == name
        assert await read(one.exists()) is (name is not None)
    assert await read(some.exists()) is True
    assert await read(some.filter(called("nope")).exists()) is False


async def test_a_change_of_one_that_is_not_there_is_refused(cells, ids):
    with pytest.raises(Missing):
        await cells.run(ROOT_CELL.children().filter(called("nope")).first().detach())


@BOTH
@WAYS
async def test_a_function_gets_each_cell(cells, ids, read):
    paths = ROOT_CELL.children().map(lambda c: c.path())
    assert await read(paths.to_list()) == ["/a", "/b", "/c"]
    assert await read(paths.first()) == "/a"
    assert await read(ROOT_CELL.children().map(Cell.path).to_list()) == ["/a", "/b", "/c"]
    # one that takes an id is no different
    names = ROOT_CELL.children().map(lambda c: c.name)
    assert await read(names.to_list()) == ["a", "b", "c"]


# --- a function in a function ---


@BOTH
@WAYS
async def test_a_function_in_a_function_has_its_own_cell(cells, ids, read):
    two = ROOT_CELL.children().map(
        lambda a: a.children().map(lambda b: a.name + "/" + b.name + "/" + a.name).to_list()
    )
    assert await read(two.to_list()) == [["a/a1/a", "a/a2/a"], ["b/b1/b"], []]
    # the inner ones as streams
    flat = ROOT_CELL.children().map(lambda a: a.children().map(lambda b: a.name + b.name)).flatten()
    assert await read(flat.to_list()) == ["aa1", "aa2", "bb1"]
    assert await read(flat.first()) == "aa1"
    # the same name for both
    same = ROOT_CELL.children().map(lambda c: c.children().map(lambda c: c.name).to_list())
    assert await read(same.to_list()) == [["a1", "a2"], ["b1"], []]


@BOTH
@WAYS
async def test_three_deep_each_reads_all_three(cells, ids, read):
    three = ROOT_CELL.children().map(
        lambda a: a.children().map(
            lambda b: b.children().map(lambda c: a.name + b.name + c.name + b.name + a.name)
        )
    )
    assert await read(three.flatten().flatten().to_list()) == ["aa1deepa1a"]
    kept = ROOT_CELL.children().filter(
        lambda a: (
            a.children()
            .filter(
                lambda b: (
                    b.children()
                    .filter(lambda c: nu.And(a.name == "a", b.name == "a1", c.name == "deep"))
                    .exists()
                    .and_(a.name == "a")
                )
            )
            .exists()
        )
    )
    assert await read(kept.to_list()) == [ids["a"]]


@WAYS
async def test_steps_and_tests_in_a_function_read_the_outer_cell(cells, ids, read):
    pairs = ROOT_CELL.children().map(
        lambda a: (
            a.children()
            .filter(a.children().filter(web))
            .union(a)
            .parent()
            .filter(lambda up: up.contains(a))
            .map(lambda up: a.name + ":" + up.name.fallback("root"))
            .to_list()
        )
    )
    assert await read(pairs.to_list()) == [["a:a", "a:root"], ["b:b", "b:root"], ["c:root"]]


@WAYS
async def test_one_function_used_twice(cells, ids, read):
    def name(c):
        return c.name

    twice = ROOT_CELL.children().map(lambda a: a.children().map(name).to_list())
    assert await read(twice.to_list()) == [["a1", "a2"], ["b1"], []]
    assert await read(ROOT_CELL.children().map(name).to_list()) == ["a", "b", "c"]


@BOTH
@WAYS
async def test_a_function_inside_itself_has_its_own_cell(cells, ids, read):
    def inside(cell, depth):
        """The name of each cell below, after the one it is in, as deep as told."""

        def one(c):
            here = nu.List.of(cell.name.fallback("root") + ">" + c.name)
            return here + inside(c, depth - 1).flatten().to_list() if depth else here

        return cell.children().map(one)

    pairs = ["root>a", "a>a1", "a1>deep", "a>a2", "root>b", "b>b1", "root>c"]
    assert await read(inside(ROOT_CELL, 2).flatten().to_list()) == pairs

    def mark(cell, depth):
        return cell.children().each(
            lambda c: (
                (mark(c, depth - 1) if depth else nu.Noop())
                >> c.set_attribute("in", cell.name.fallback("root"))
            )
        )

    await read(mark(ROOT_CELL, 2))
    marks = ROOT_CELL.descendants().map(lambda c: c.attributes["in"])
    assert await read(marks.to_list()) == ["root", "a", "a1", "a", "root", "b", "root"]


@WAYS
async def test_functions_made_in_one_place_are_two(cells, ids, read):
    def like(use):
        return lambda c: use(c)

    two = ROOT_CELL.children().map(
        like(
            lambda a: (
                a.children()
                .filter(like(lambda b: b.parent().name == a.name))
                .map(like(lambda b: a.name + ">" + b.name))
                .to_list()
            )
        )
    )
    assert await read(two.to_list()) == [["a>a1", "a>a2"], ["b>b1"], []]


async def test_a_function_that_fails_leaves_nothing_behind(cells, ids):
    with pytest.raises(ZeroDivisionError):
        ROOT_CELL.children().map(lambda c: 1 / 0)
    names = ROOT_CELL.children().map(lambda c: c.children().map(lambda d: c.name).to_list())
    assert await cells.run(names.to_list()) == [["a", "a"], ["b"], []]


# --- doing something with each ---


@BOTH
@WAYS
async def test_each_takes_all_before_it_does_the_first(cells, ids, read, named):
    """The body puts new cells where it is looking, and takes others away."""
    grown = ROOT_CELL.children().each(
        lambda c: (
            add(ROOT, nu.Str("new-") + c.name)
            >> nu.IfDo(c.name == "a", Cell.from_id(ids["b"]).detach())
        )
    )
    await read(kv.atomic(grown))
    names = ROOT_CELL.children().map(lambda c: c.name).to_list()
    assert await read(names) == ["a", "c", "new-a", "new-b", "new-c"]


async def test_the_body_of_each_may_wait_while_others_write(cells, ids):
    waiting = ROOT_CELL.children().each(lambda c: nu.Delay(0.01) >> c.set_attribute("seen", True))
    await cells.run(waiting | add(ROOT, "d"))
    seen = ROOT_CELL.children().filter(lambda c: c.attributes.contains("seen"))
    assert await cells.run(seen.count()) == 3


async def test_an_each_in_an_each(cells, ids):
    await cells.run(Held.log.set([]))
    both = ROOT_CELL.children().each(
        lambda a: a.children().each(lambda b: Held.log.append(a.name + b.name))
    )
    await cells.run(both)
    assert await cells.run(Held.log) == ["aa1", "aa2", "bb1"]


# --- changes of all of them ---


@BOTH
@WAYS
async def test_a_change_is_of_every_one(cells, ids, read, named):
    some, every = ROOT_CELL.children(), ROOT_CELL.descendants()

    def x(c):
        return c.cls.contains("x")

    for change, fits, found in (
        (some.set_attribute("n", 1), lambda c: c.attributes.get_item("n", 0) == 1, "a b c"),
        (some.filter(web).remove_attribute("n"), lambda c: c.attributes.contains("n"), "b"),
        (
            every.add_class("x", "y"),
            lambda c: x(c).and_(c.cls.contains("y")),
            "a a1 deep a2 b b1 c",
        ),
        (some.remove_class("x", "web"), x, "a1 deep a2 b1"),
        (every.toggle_class("x"), x, "a b c"),
        (every.toggle_class("x", some.exists()), x, "a a1 deep a2 b b1 c"),
        (every.descendants().filter(web).toggle_class("x", False), x, "a deep a2 b c"),
        (Cells.of(ids["a1"], ids["c"]).toggle_class("x", False), x, "a deep a2 b"),
        (some.children().detach(), lambda c: True, "a b c"),
    ):
        await read(change)
        assert await named(every.filter(fits)) == found
    assert await named(Cells.of(ids["a1"]).descendants()) == "deep"


@BOTH
@WAYS
async def test_one_goes_around_many_and_away_again(cells, ids, read, named):
    box = Cell.from_id(ids["loose"])
    await read(box.set_name("box"))
    some = ROOT_CELL.children().exclude(web).union(ids["a2"])
    await read(some.wrap_all(box))
    assert await named(ROOT_CELL.children()) == "a loose c"
    assert await named(box.children()) == "b a2"
    await read(box.children().unwrap())
    assert await named(ROOT_CELL.children()) == "a b a2 c"
    assert await read(box.is_top())


#: Each change of many, on ``some``, with ``box`` for the one that needs a cell.
CHANGES = {
    "detach": lambda some, box: some.detach(),
    "set_attribute": lambda some, box: some.set_attribute("n", 1),
    "remove_attribute": lambda some, box: some.remove_attribute("n"),
    "add_class": lambda some, box: some.add_class("x"),
    "remove_class": lambda some, box: some.remove_class("web"),
    "toggle_class": lambda some, box: some.toggle_class("web"),
    "wrap_all": lambda some, box: some.wrap_all(box),
    "unwrap": lambda some, box: some.unwrap(),
}


@pytest.mark.parametrize("change", CHANGES)
async def test_a_change_of_none_changes_nothing(cells, ids, change):
    stored = kv.atomic(nu.List.of(Store.cells.extract(), Store.cell_children.extract()))
    was = await cells.run(stored)
    await cells.run(
        CHANGES[change](ROOT_CELL.descendants().filter(called("nope")), Cell.from_id(ids["b"]))
    )
    assert await cells.run(stored) == was


async def test_a_change_of_none_asks_for_no_parent_but_for_right_names(cells, ids):
    none = ROOT_CELL.descendants().filter(called("nope"))
    await cells.run(none.wrap_all("no such cell"))
    for wrong in (
        none.set_attribute("id", 1),
        none.set_attribute("x", [1]),
        none.remove_attribute("a.b"),
        none.add_class("x", "a.b"),
        none.remove_class("a.b"),
        none.toggle_class("a.b"),
    ):
        with pytest.raises(Refused):
            await cells.run(wrong)


async def test_a_change_is_of_all_or_of_none(cells, ids, named):
    some = ROOT_CELL.children()
    with pytest.raises(Refused):
        await cells.run(some.union(ROOT).detach())
    with pytest.raises(Refused):
        await cells.run(some.unwrap())
    with pytest.raises(Refused):
        await cells.run(some.wrap_all(ids["b"]))
    assert await named(some) == "a b c"


# --- one state ---


@BOTH
@WAYS
async def test_a_walk_is_one_state_and_a_function_reads_when_its_turn_comes(cells, ids, read):
    """The body renames the last one and adds another, while the stream is still read."""
    await read(Held.log.set([]))
    change = Cell.from_id(ids["c"]).set_name("z") >> nu.IfDo(
        Cell.from_path("/late").exists().not_(), add(ROOT, "late")
    )
    names = ROOT_CELL.children().map(lambda c: c.name)
    await read(nu.ForEachDo(names, lambda name: Held.log.append(name) >> change))
    assert await read(Held.log) == ["a", "b", "z"]


@BOTH
async def test_in_an_atomic_all_of_it_sees_what_was_written(cells, ids):
    paths = (
        ROOT_CELL.children()
        .filter(lambda c: c.cls.contains("new"))
        .map(lambda c: c.path())
        .to_list()
    )
    b = Cell.from_id(ids["b"])
    changed = b.set_name("x") >> b.add_class("new") >> add(ROOT, "y", cls=["new"])
    await cells.run(kv.atomic(changed >> Held.log.set(paths)))
    assert await cells.run(Held.log) == ["/x", "/y"]


@BOTH
async def test_one_that_stopped_early_holds_nothing_up(cells, ids):
    for n in range(20):
        await cells.run(ROOT_CELL.descendants().parent().filter(web).first())
        await cells.run(add(ROOT, nu.Str("n") + nu.str(n)))
    assert await cells.run(ROOT_CELL.children().count()) == 23


# --- on from all of them ---


async def test_what_all_find_is_there_once_in_the_order_found(ids, named):
    some = Cells.of(ids["b"], ids["a1"], ids["a2"], ids["c"])
    for step, found in {
        "parent": "root a",
        "first_child": "b1 deep",
        "last_child": "b1 deep",
        "next": "c a2",
        "previous": "a a1 b",
        "top": "root",
        "children": "b1 deep",
        "descendants": "b1 deep",
        "ancestors": "root a",
        "siblings": "a c a2 a1 b",
        "next_all": "c a2",
        "previous_all": "a a1 b",
    }.items():
        assert await named(getattr(some, step)()) == found, step
        assert await named(getattr(Cells.of(), step)()) == "", step


@BOTH
async def test_descendants_go_as_deep_as_told(cells, ids, named):
    root, some = ROOT_CELL, Cells.of(ids["b"], ROOT, ids["a"])
    for depth, one, many in (
        (0, "", ""),
        (-1, "", ""),
        (1, "a b c", "b1 a b c a1 a2"),
        (2, "a a1 a2 b b1 c", "b1 a a1 a2 b c deep"),
        (3, "a a1 deep a2 b b1 c", "b1 a a1 deep a2 b c"),
        (None, "a a1 deep a2 b b1 c", "b1 a a1 deep a2 b c"),
        (nu.Int(1) + 1, "a a1 a2 b b1 c", "b1 a a1 a2 b c deep"),
        (nu.NullForm(), "", ""),
    ):
        assert await named(root.descendants(depth)) == one
        assert await named(some.descendants(depth=depth)) == many
    # a depth that is read from the cell of a function
    await cells.run(Cell.from_id(ids["a"]).set_attribute("n", 2))
    deep = root.children().map(
        lambda a: a.descendants(a.attributes.get_item("n", 0)).map(lambda b: a.name + b.name)
    )
    assert await cells.run(deep.flatten().to_list()) == ["aa1", "adeep", "aa2"]


async def test_a_selector_is_read_from_each_of_them(cells, ids, named):
    some = Cells.of(ids["b"], ids["a"], ROOT)
    for found, names in (
        (some.select(".web"), "b1 a1 a c"),
        (some.select(":scope > *"), "b1 a1 a2 a b c"),
        (some.select_one("*"), "b1 a1 a"),
        (some.select_one(".web ~ *"), "a2"),
        (some.closest(".web"), "a"),
        (some.closest(":scope"), "b a root"),
        (some.closest(":root").select(".web + *"), "a2 b"),
        (some.select(".web").closest(":not(.web)").select_one(".web"), "b1 a"),
        (Cells.of().select("*"), ""),
        (some.select(Cell.from_id(ids["loose"]).name), ""),
        (some.closest(Cell.from_id(ids["loose"]).name), ""),
    ):
        assert await named(found) == names
    for bad in (Cells.of().select("[a"), some.select_one("[a"), Cells.of().closest("[a")):
        with pytest.raises(ValueError, match=r"^selector '\[a', position 2: "):
            await cells.run(bad.to_list())


async def test_a_selector_can_come_from_the_outer_cell(cells, ids):
    beside = ROOT_CELL.children().map(
        lambda a: (
            ROOT_CELL.children().exclude(a.name).select(nu.Str("#") + a.first_child()).count()
            + ROOT_CELL.children().filter(a.name).select(nu.Str("#") + a.first_child()).count() * 10
        )
    )
    with_children = Cells.of(ids["a"], ids["b"])
    assert await cells.run(beside.first()) == 10
    same = with_children.map(lambda a: with_children.children().closest(a.name).first().name)
    assert await cells.run(same.to_list()) == ["a", "b"]


@pytest.mark.parametrize("cells", ["sqlite"], indirect=True)
@WAYS
async def test_the_first_reads_nothing_of_the_others(cells, ids, read):
    for first in (
        ROOT_CELL.children().children().first(),
        ROOT_CELL.children().filter(web).first_child().first(),
        ROOT_CELL.children().map(lambda c: c.children().first().name).first(),
        nu.Bool(ROOT_CELL.children().descendants().exists()),
    ):
        cells.keys.clear()
        await read(first)
        touched = {id for id in ids.values() for key in cells.keys if id in key}
        assert ids["a"] in touched
        assert not touched & {ids["b"], ids["c"], ids["b1"]}


@WAYS
@BOTH
@pytest.mark.parametrize("seed", range(5))
async def test_any_chain_on_a_random_tree_finds_what_the_spec_says(cells, seed, how, read):
    """Some cells, then up to four steps, each a walk, a test or a union."""
    rng = seeded(seed)
    tree = grow(cells, rng, size=6 + 4 * seed)
    ids, meaning = list(tree.cells), Meaning(tree)

    def some():
        return [rng.choice(ids) for _ in range(rng.randrange(1, 4))]

    def link(chain, found):
        kinds = (
            "walk",
            "walk",
            "walk",
            "depth",
            "select",
            "test",
            "function",
            "cells",
            "cell",
            "union",
        )
        kind, away, other = rng.choice(kinds), rng.random() < 0.5, some()
        selector = random_selector(rng, tuple(ids))
        text = spell(rng, selector)
        if kind == "walk":
            step = rng.choice(TO_ONE + TO_MANY)
            return getattr(chain, step)(), tree.of_many(step, found), step
        if kind == "depth":
            depth = rng.randrange(4)
            return (
                chain.descendants(depth=depth),
                tree.of_many("descendants", found, depth),
                f"{depth} levels",
            )
        if kind == "select":
            use = rng.choice(("select", "select_one", "closest"))
            if use == "closest":
                each = [[meaning.closest(id, selector)] for id in found]
            else:
                each = [meaning.select(id, selector) for id in found]
                each = [ids[:1] for ids in each] if use == "select_one" else each
            flat = dict.fromkeys(id for ids in each for id in ids if id is not None)
            return getattr(chain, use)(text), list(flat), f"{use} {text!r}"
        if kind == "union":
            return chain.union(other), list(dict.fromkeys(found + other)), f"union {other}"
        test, fit = {
            "test": (text, lambda id: meaning.matches(id, selector)),
            "function": (lambda c: c.children().exists(), lambda id: bool(tree.kids[id])),
            "cells": (Cells.of(other), lambda id: id in other),
            "cell": (Cell.from_id(other[0]), lambda id: id == other[0]),
        }[kind]
        kept = [id for id in found if fit(id) is not away]
        return (
            (chain.exclude if away else chain.filter)(test),
            kept,
            f"{kind} {away} {other} {text!r}",
        )

    for _ in range(12):
        start = some()
        chain, found, said = Cells.of(start), list(dict.fromkeys(start)), [f"from {start}"]
        for _ in range(rng.randrange(1, 5)):
            chain, found, step = link(chain, found)
            said.append(step)
        said = f"seed {seed}: {', '.join(said)} in\n{tree}"
        assert await read(chain.to_list()) == found, said
        assert await read(chain.count()) == len(found), said
        assert none(await read(chain.first())) == (found[0] if found else None), said
        assert none(await read(chain.last())) == (found[-1] if found else None), said
        assert none(await read(chain.nth(1))) == (found[1] if len(found) > 1 else None), said
        assert await read(chain.reversed().to_list()) == found[::-1], said
        names = await read(chain.map(lambda c: c.name.fallback("")).to_list())
        assert names == [tree.cells[id][0] or "" for id in found], said


async def test_a_moved_cell_is_found_where_it_is(ids, named, cells):
    walk = ROOT_CELL.children().children()
    assert await named(walk) == "a1 a2 b1"
    await cells.run(Cell.from_id(ids["c"]).append(ids["a1"]))
    assert await named(walk) == "a2 b1 a1"
