"""``select``, ``select_one``, ``matches`` and ``closest``: which cells a selector finds.

And the streams of a ``Cell``: what they read, and what a loop over one sees when the system changes.
"""

from __future__ import annotations

import pytest
from cell_model import Held, Meaning, grow, none, random_selector, seeded, smallest, spell

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.cell.find import Reader
from nucell.errors import Missing, Refused
from nucell.lang.selector import parse_selector
from nucell.store import ROOT


#: A loop that sees its own changes would never end.
pytestmark = pytest.mark.timeout(60)

BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)


@pytest.fixture
def tree(cells):
    """What the tests call the cells, by id. ``team`` is a board, ``inner`` a board inside it."""
    made = {ROOT: "/"}
    for parent, name, cls, attributes in (
        ("/", "team", ["board"], {}),
        ("team", "inner", ["board", "web"], {}),
        ("inner", "inner/chart", ["web"], {"count": 3, "done": True}),
        ("inner", "inner/status", [], {}),
        ("team", "team/helper", ["web", "service"], {"icon": "bot", "title": 'a "b"'}),
        ("/", "/status", ["web"], {"count": "3", "done": False, "price": 1.5}),
        ("/", "/draft", [], {}),
    ):
        ids = {name: id for id, name in made.items()}
        id = cells.made(add, ids[parent], name.split("/")[-1], cls=cls, attributes=attributes)
        made[id] = name
    return made


@pytest.fixture
def ids(tree):
    return {name: id for id, name in tree.items()}


async def found(cells, tree, selector, cell=ROOT):
    return [tree[id] for id in await cells.run(Cell.from_id(cell).select(selector).to_list())]


# --- what is found ---


SELECTORS = {
    "*": ["team", "inner", "inner/chart", "inner/status", "team/helper", "/status", "/draft"],
    "status": ["inner/status", "/status"],
    ".web": ["inner", "inner/chart", "team/helper", "/status"],
    ".web.service": ["team/helper"],
    ".board .web": ["inner", "inner/chart", "team/helper"],
    ".board > .web": ["inner", "inner/chart", "team/helper"],
    ".board > .board > .web": ["inner/chart"],
    ".board .board .web": ["inner/chart"],
    "team > .web": ["inner", "team/helper"],
    "team status": ["inner/status"],
    "team > status": [],
    "team > * > *": ["inner/chart", "inner/status"],
    "[count]": ["inner/chart", "/status"],
    "[count=3]": ["inner/chart", "/status"],
    "[done]": ["inner/chart", "/status"],
    "[done=true]": ["inner/chart"],
    "[done=false]": ["/status"],
    "[price=1.5]": ["/status"],
    "[title=bot]": [],
    r'[title="a \"b\""]': ["team/helper"],
    "status.web[count=3]": ["/status"],
    "[name=status]": ["inner/status", "/status"],
    "[class=web][name=helper]": ["team/helper"],
    "[class][name][id]": ["team", "inner", "inner/chart", "team/helper", "/status"],
    "[title^=a]": ["team/helper"],
    '[title$="\\""]': ["team/helper"],
    '[title*=" "]': ["team/helper"],
    '[title*=""]': [],
    "[icon*=o]": ["team/helper"],
    "[icon^=ot]": [],
    "[icon$=bo]": [],
    "[count^=3]": ["inner/chart", "/status"],
    "[done$=ue]": ["inner/chart"],
    "[class*=er]": ["team/helper"],
    "[name^=sta]": ["inner/status", "/status"],
    "draft, [icon=bot], team": ["team", "team/helper", "/draft"],
    "status, .web, *": [
        "team",
        "inner",
        "inner/chart",
        "inner/status",
        "team/helper",
        "/status",
        "/draft",
    ],
    ":is(team, inner) > .web": ["inner", "inner/chart", "team/helper"],
    ":is(.board .board) > *": ["inner/chart", "inner/status"],
    ".web:not(.board, [icon])": ["inner/chart", "/status"],
    ".web:not(.board > *)": ["/status"],
    "inner + helper": ["team/helper"],
    "team + draft": [],
    "team ~ draft": ["/draft"],
    "draft ~ team": [],
    "team + status + draft": ["/draft"],
    "team ~ * ~ *": ["/draft"],
    "chart ~ status": ["inner/status"],
    "inner chart + status": ["inner/status"],
    ":has(status)": ["team", "inner"],
    ":has(> status)": ["inner"],
    ":has(+ status)": ["team", "inner/chart"],
    ":has(~ draft)": ["team", "/status"],
    ":has(+ * + draft)": ["team"],
    ":has(+ helper > *)": [],
    ":has(> inner > status)": ["team"],
    ":has(inner status, ~ draft)": ["team", "/status"],
    ":has(:is(team status))": ["team", "inner"],
    ":has(team status)": [],
    ".board:not(:has(> .board))": ["inner"],
    ":root": [],
    ":root > .web": ["/status"],
    ":scope": [],
    ":scope > .web": ["/status"],
    ":scope > .board .web": ["inner", "inner/chart", "team/helper"],
    ":empty": ["inner/chart", "inner/status", "team/helper", "/status", "/draft"],
    ":first-child": ["team", "inner", "inner/chart"],
    ":last-child": ["inner/status", "team/helper", "/draft"],
    ":first-child:last-child": [],
    ":first-child + *": ["inner/status", "team/helper", "/status"],
    "Status": [],
    ".we": [],
    ".Web": [],
    "[icon=Bot]": [],
    "[Icon]": [],
    "#nope": [],
}


@BOTH
async def test_select_from_root_finds_what_matches_says(cells, tree):
    for selector, names in SELECTORS.items():
        assert await found(cells, tree, selector) == names, selector
        first = none(await cells.run(Cell.from_id(ROOT).select_one(selector)))
        assert tree.get(first) == next(iter(names), None), selector
        if ":scope" in selector:
            continue
        matching = {
            name for id, name in tree.items() if await cells.run(Cell.from_id(id).matches(selector))
        }
        assert matching - {"/"} == set(names), selector


@pytest.mark.parametrize(
    ("selector", "fits"),
    [
        ("*", True),
        (":root", True),
        (":scope", True),
        (":first-child:last-child", True),
        (":has(team status)", True),
        (":has(> inner)", False),
        (":has(~ *), :has(+ *), * > *", False),
        (":empty", False),
        ("[id]", True),
        ("[name], [class]", False),
    ],
)
async def test_the_top_is_a_cell_like_any_other(cells, tree, selector, fits):
    assert await cells.run(Cell.from_id(ROOT).matches(selector)) == fits


async def test_the_start_only_limits_where_to_look(cells, tree, ids):
    """What is above it, and what is beside it, counts."""
    team, inner = ids["team"], ids["inner"]
    assert await found(cells, tree, "team > .web", team) == ["inner", "team/helper"]
    assert await found(cells, tree, ".board .web", inner) == ["inner/chart"]
    assert await found(cells, tree, "team:has(+ status) status", inner) == ["inner/status"]
    assert await found(cells, tree, f"#{ROOT} > * > *", team) == ["inner", "team/helper"]
    assert await found(cells, tree, "* > *", team) == SELECTORS["*"][1:5]
    assert await found(cells, tree, "team, draft", team) == []
    assert await found(cells, tree, f"#{inner}") == ["inner"]
    assert await found(cells, tree, f"#{inner}", inner) == []


async def test_scope_is_the_cell_the_selector_is_used_from(cells, tree, ids):
    team, chart = ids["team"], Cell.from_id(ids["inner/chart"])
    assert await found(cells, tree, ":scope > .web", team) == ["inner", "team/helper"]
    assert await found(cells, tree, ":scope > .web > .web", team) == ["inner/chart"]
    assert await found(cells, tree, ":scope > :not(:last-child), :scope status", team) == [
        "inner",
        "inner/status",
    ]
    assert await found(cells, tree, ":scope > * ~ *", team) == ["team/helper"]
    assert await found(cells, tree, ":scope + *, :scope ~ *", team) == []
    assert await found(cells, tree, ":not(:scope > *)", team) == ["inner/chart", "inner/status"]
    assert await found(cells, tree, ":has(:scope)", team) == []
    assert await cells.run(chart.matches("inner > :scope:first-child"))
    assert not await cells.run(chart.matches(":scope > *"))
    assert none(await cells.run(chart.closest(":has(:scope)"))) == ids["inner"]


async def test_closest_goes_up_from_the_cell_itself(cells, tree, ids):
    chart = Cell.from_id(ids["inner/chart"])
    for selector, name in (
        (".web", "inner/chart"),
        (".board", "inner"),
        ("team, status", "team"),
        (".board:not(.web)", "team"),
        ("* + *", None),
        (":has(+ status)", "inner/chart"),
        (":not(:scope)", "inner"),
        (":root", "/"),
        ("draft", None),
    ):
        assert tree.get(none(await cells.run(chart.closest(selector)))) == name, selector
    assert await cells.run(chart.closest("team").name) == "team"
    assert await cells.run(chart.closest("nope").exists()) is False


async def test_a_detached_cell_is_the_top_of_a_tree_of_its_own(cells, tree, ids):
    await cells.run(Cell.from_id(ids["inner"]).detach())
    assert await found(cells, tree, "status") == ["/status"]
    assert await found(cells, tree, ".web", ids["inner"]) == ["inner/chart"]
    assert await found(cells, tree, ":root > :first-child", ids["inner"]) == ["inner/chart"]
    chart, inner = Cell.from_id(ids["inner/chart"]), Cell.from_id(ids["inner"])
    assert await cells.run(chart.matches("inner > chart"))
    assert not await cells.run(chart.matches("team chart"))
    assert await cells.run(inner.matches(":root:first-child:last-child"))
    assert none(await cells.run(chart.closest(":root"))) == ids["inner"]


@pytest.mark.parametrize(
    ("value", "same", "others"),
    [
        ("3", "3", ["3.0", "03", " 3"]),
        (3, "3", ["3.0", "03", "true"]),
        (3.0, "3.0", ["3"]),
        (1, "1", ["true", "True"]),
        (0, "0", ["", "false"]),
        (-1, "-1", ["1"]),
        (1e22, "1e+22", ["1e22", "10000000000000000000000"]),
        (float("inf"), "inf", ["Infinity"]),
        (True, "true", ["True", "1"]),
        (False, "false", ["False", "0", ""]),
        ("true", "true", ["True"]),
        ("", "", [" ", "None"]),
        (" pad ", " pad ", ["pad"]),
        ('a "b" \\', 'a "b" \\', ['a "b"']),
        ("x] > .y", "x] > .y", ["x"]),
        ("é", "é", ["e\u0301", "e"]),
        ("a\nb", "a\nb", ["a b"]),
        (10**50, "1" + "0" * 50, ["1e+50"]),
    ],
)
async def test_a_value_is_compared_as_text(cells, value, same, others):
    cell = Cell.from_id(cells.made(add, ROOT, "a", attributes={"v": value}))

    async def is_found(selector):
        matching = await cells.run(cell.matches(selector))
        assert matching == (await cells.run(Cell.from_id(ROOT).select(selector).count()) == 1)
        return matching

    def quoted(text):
        return '[v="' + text.replace("\\", "\\\\").replace('"', '\\"') + '"]'

    assert await is_found("[v]")
    assert await is_found(quoted(same))
    for other in others:
        assert not await is_found(quoted(other)), other


async def test_a_number_too_long_to_write_equals_no_text(cells):
    huge = 10**5000
    await cells.run(
        Cell.from_id(ROOT).set_attributes({"n": huge}) >> add(ROOT, "a", attributes={"n": huge})
    )
    for selector, finds in (("[n]", True), ("[n=1]", False), ("[n=None]", False)):
        assert await cells.run(Cell.from_id(ROOT).matches(selector)) == finds
        assert await cells.run(Cell.from_id(ROOT).select(selector).count()) == finds


async def test_a_name_or_class_that_is_not_there_is_not_had(cells):
    root = Cell.from_id(ROOT)
    assert await cells.run(root.matches("[id]"))
    assert not await cells.run(root.matches("[name]"))
    assert not await cells.run(root.matches("[class]"))
    await cells.run(Cell.from_id(ROOT).set_name("home") >> Cell.from_id(ROOT).set_class(["a"]))
    assert await cells.run(root.matches("[name][class]"))


async def test_an_attribute_is_never_taken_for_what_every_cell_has(cells):
    taken = {"cls": "x", "Id": "x", "attributes": "x", "path": "x"}
    marked = cells.made(add, ROOT, "a", cls=["real"], attributes=taken)
    cells.made(add, ROOT, "b", cls=["real"])
    for name in taken:
        assert await cells.run(Cell.from_id(ROOT).select(f"[{name}]").to_list()) == [marked]
        assert await cells.run(Cell.from_id(ROOT).select(f"[{name}=real]").to_list()) == []


async def test_bad_text_is_refused_on_no_cell_too(cells):
    nowhere, bad = Cell.from_path("/nope"), nu.Str("a!") + "b"
    for read in (
        nowhere.matches(bad),
        nowhere.closest(bad),
        nowhere.select(bad).to_list(),
        nowhere.select_one(bad),
    ):
        with pytest.raises(ValueError, match="position 1"):
            await cells.run(read)


async def test_no_cell_and_no_selector_find_nothing(cells, tree):
    root, nowhere = Cell.from_id(ROOT), Cell.from_path("/nope")
    for cell, selector in ((nowhere, "*"), (root, nowhere.name), (nowhere, nowhere.name)):
        assert await cells.run(cell.select(selector).to_list()) == []
        assert await cells.run(cell.matches(selector)) is False
        assert none(await cells.run(cell.select_one(selector))) is None
        assert none(await cells.run(cell.closest(selector))) is None


async def test_what_is_found_is_a_cell_to_go_on_from(cells, tree, ids):
    root = Cell.from_id(ROOT)
    assert await cells.run(root.select_one("helper").parent().path()) == "/team"
    await cells.run(root.select_one("status").set_name("state"))
    assert await cells.run(Cell.from_id(ids["inner/status"]).name) == "state"
    with pytest.raises(Missing, match="no cell"):
        await cells.run(root.select_one("nope").set_name("x"))
    with pytest.raises(Missing, match="that matches 'nope' from "):
        await cells.run(root.closest("nope").set_name("x"))


# --- against the spec, at random ---


def agree(cells, tree, selector, text, how):
    """Hold every use of one random selector against the spec, from every cell."""
    meaning = Meaning(tree)

    def differs(text, selector=None):
        if selector is None:
            try:
                selector = parse_selector(text)
            except ValueError:
                return None
        for id in tree.cells:
            cell, inside = Cell.from_id(id), meaning.select(id, selector)
            for use, term, meant in (
                ("select", cell.select(text).to_list(), inside),
                ("select_one", cell.select_one(text), next(iter(inside), None)),
                ("matches", cell.matches(text), meaning.matches(id, selector)),
                ("closest", cell.closest(text), meaning.closest(id, selector)),
            ):
                got = none(cells.run_sync(term))
                if got != meant:
                    return f"{use}({text!r}) from #{id}: {got}, not {meant}"
        return None

    if wrong := differs(text, selector):
        text = smallest(text, differs) if differs(text) else text
        pytest.fail(f"{how}, {differs(text) or wrong}, in\n{tree}")


@pytest.mark.parametrize("seed", range(20))
def test_a_random_selector_on_a_random_tree_finds_what_the_spec_says(cells, seed):
    rng = seeded(seed)
    tree = grow(cells, rng, size=1 + seed)
    for _ in range(12):
        selector = random_selector(rng, tuple(tree.cells))
        agree(cells, tree, selector, spell(rng, selector), f"seed {seed}")


@pytest.mark.parametrize("cells", ["sqlite"], indirect=True)
@pytest.mark.parametrize("seed", range(100, 103))
def test_the_same_on_sqlite(cells, seed):
    rng = seeded(seed)
    tree = grow(cells, rng, size=10)
    for _ in range(12):
        selector = random_selector(rng, tuple(tree.cells))
        agree(cells, tree, selector, spell(rng, selector), f"seed {seed}")


@pytest.mark.parametrize("seed", range(150, 160))
def test_one_reader_for_many_selectors_and_cells(cells, seed):
    """What it found out for one is of no harm to the next."""
    rng = seeded(seed)
    tree = grow(cells, rng, size=12)
    meaning, ids = Meaning(tree), list(tree.cells)
    selectors = [random_selector(rng, tuple(ids)) for _ in range(4)]
    parsed = [parse_selector(spell(rng, selector)) for selector in selectors]
    reader = Reader(
        {
            id: {"cls": cls, "attributes": attributes} | ({"name": name} if name else {})
            for id, (name, cls, attributes) in tree.cells.items()
        },
        {id: {"ids": kids} for id, kids in tree.kids.items()},
        {kid: id for id, kids in tree.kids.items() for kid in kids},
    )
    for _ in range(300):
        id, n = rng.choice(ids), rng.randrange(len(parsed))
        why = f"seed {seed}, {selectors[n]} from #{id}, in\n{tree}"
        assert reader.matches(id, parsed[n]) == meaning.matches(id, selectors[n]), why
        assert reader.closest(id, parsed[n]) == meaning.closest(id, selectors[n]), why
        assert list(reader.below(id, parsed[n])) == meaning.select(id, selectors[n]), why


@pytest.mark.parametrize("seed", range(200, 210))
def test_selectors_add_up_like_sets(cells, seed):
    rng = seeded(seed)
    tree = grow(cells, rng, size=12)
    for _ in range(12):
        a, b = (spell(rng, random_selector(rng, tuple(tree.cells))) for _ in "ab")
        for start in tree.cells:

            def chosen(selector, start=start):
                return cells.run_sync(Cell.from_id(start).select(selector).to_list())

            below, in_a, in_b = tree.below(start), chosen(a), chosen(b)
            why = f"seed {seed}, {a!r} and {b!r} from #{start}, in\n{tree}"
            either = [id for id in below if id in in_a or id in in_b]
            assert chosen(f"{a},{b}") == chosen(f":is({a},{b})") == either, why
            assert chosen(f":is({a}):is({b})") == [id for id in in_a if id in in_b], why
            assert chosen(f":not({a})") == [id for id in below if id not in in_a], why
            assert chosen(f":not(:not({a}))") == in_a, why


def test_many_ways_to_match_find_a_cell_once(cells):
    line = [ROOT]
    for _ in range(40):
        line.append(cells.made(add, line[-1], "a"))
    root = Cell.from_id(ROOT)
    assert cells.run_sync(root.select("a " * 20).to_list()) == line[20:]
    assert cells.run_sync(root.select("b " + "a " * 20).to_list()) == []
    assert cells.run_sync(root.select(f":has({'a ' * 20})").to_list()) == line[1:21]
    row = [cells.made(add, line[-1], f"a{n}") for n in range(40)]
    assert cells.run_sync(root.select(" ~ ".join(["[name^=a]"] * 20)).to_list()) == row[19:]
    assert cells.run_sync(root.select("b ~ " + "* ~ " * 20 + "*").to_list()) == []


@BOTH
def test_in_an_atomic_a_selector_sees_what_was_written_before_it(cells, tree, ids):
    change = Cell.from_id(ids["team"]).prepend(ids["/draft"])
    root = Cell.from_id(ROOT)
    read = Held.log.set(
        root.select("draft + inner, team > :first-child, status:last-child").to_list()
    )
    cells.run_sync(kv.atomic(change >> read))
    names = ["/draft", "inner", "inner/status", "/status"]
    assert [tree[id] for id in cells.run_sync(Held.log)] == names


# --- what is read ---


@pytest.fixture
def reads(cells, tree):
    """Run a term. Yields the cells it looked at, and those whose children it looked for."""

    async def reads(term):
        cells.keys.clear()
        await cells.run(term)
        return [[tree[id] for id in cells.read(what)] for what in ("cells", "cell_children")]

    return reads


async def test_select_goes_no_deeper_than_a_match_can_be(reads):
    # The root is read once more than a match needs, as ``from_id`` looks it up.
    root = Cell.from_id(ROOT)
    looked, opened = await reads(root.select(":scope > .web").to_list())
    assert (looked, opened) == (["/", "team", "/status", "/draft"], ["/"])
    looked, opened = await reads(root.select(":scope > team > .web, :scope > draft").to_list())
    assert (looked, opened) == (
        ["/", "team", "inner", "team/helper", "/status", "/draft"],
        ["/", "team", "/status", "/draft"],
    )
    looked, opened = await reads(root.select(":scope ~ .web, :scope").to_list())
    assert (looked, opened) == (["/"], [])
    looked, opened = await reads(root.children().to_list())
    assert (looked, opened) == (["/"], ["/"])


async def test_select_stops_reading_when_it_is_no_longer_pulled(reads):
    root = Cell.from_id(ROOT)
    assert await reads(root.select(".web").first()) == [["/", "team", "inner"], ["/", "team"]]
    assert await reads(root.descendants().first()) == [["/"], ["/"]]
    assert await reads(root.select("status").map(lambda _: True).any()) == [
        ["/", "team", "inner", "inner/chart", "inner/status"],
        ["/", "team", "inner", "inner/chart"],
    ]


async def test_matches_reads_upwards_and_only_as_far_as_it_has_to(cells, tree, ids):
    line = ["inner/chart", "inner", "team", "/"]
    for selector, looked_at, climbed_from in (
        (".web", 1, 0),
        (".nope", 1, 0),
        ("team .nope", 1, 0),
        ("team > .web", 2, 1),
        (".board .web", 2, 1),
        ("team .web", 3, 2),
        (".nope .web", 4, 4),
    ):
        cells.keys.clear()
        await cells.run(Cell.from_id(ids["inner/chart"]).matches(selector))
        assert [tree[id] for id in cells.read("cells")] == line[:looked_at], selector
        assert [tree[id] for id in cells.read("indexes", "cells", "parent")] == line[
            :climbed_from
        ], selector
        assert cells.read("cell_children") == []


@pytest.mark.parametrize("cells", ["sqlite"], indirect=True)
async def test_children_are_read_one_by_one_as_they_are_pulled(cells):
    wide, root = Cell.from_id(cells.made(add, ROOT, "wide")), Cell.from_id(ROOT)
    many = nu.ForRangeDo(0, 300, lambda n: add(wide, nu.Str("n") + nu.str(n)))
    await cells.run(kv.atomic(many))
    for stream in (wide.children(), wide.select("[id]"), root.select("wide > *")):
        cells.scanned.clear()
        await cells.run(stream.first())
        assert 0 < len(cells.scanned) < 10


async def test_a_cell_is_looked_at_once_however_many_parts_it_may_be(cells):
    await cells.run(Held.id.set(ROOT))
    grow_down = add(Held.id, "a", cls=["a"], into=Held.id)
    await cells.run(kv.atomic(nu.ForRangeDo(0, 40, lambda _: grow_down)))
    cells.keys.clear()
    assert await cells.run(Cell.from_id(ROOT).select(".a " * 20).count()) == 21
    classes = [key[2] for key in cells.keys if key[-1] == "cls"]
    assert len(classes) == len(set(classes)) == 41  # Root too.


@pytest.fixture
def looks(monkeypatch):
    """The cells that were held against a part of a selector, one after the other."""
    looks, is_part = [], Reader._is
    monkeypatch.setattr(
        Reader, "_is", lambda self, id, part: looks.append(id) or is_part(self, id, part)
    )
    return looks


#: How many of a row of 200, and of a line of 200, fit.
LONG_WAYS = {
    "row": {
        ".none ~ .w": 0,
        ".w ~ .none ~ .w": 0,
        ".w ~ .w": 199,
        ":has(~ .none)": 0,
        ".w:has(~ .none) ~ .w": 0,
        ":not(:has(~ .none))": 200,
        ":has(~ .w)": 199,
    },
    "line": {
        ".none .w": 0,
        ".w .none .w": 0,
        ".w .w": 199,
        ":has(.none)": 0,
        ".w:has(.none) .w": 0,
        ":not(:has(.none))": 200,
        ":has(.w)": 199,
    },
}


@pytest.mark.parametrize("shape", LONG_WAYS)
def test_a_long_way_is_gone_once_however_many_ask(cells, looks, shape):
    top = Cell.from_id(cells.made(add, ROOT, "top"))
    cells.run_sync(Held.id.set(top))
    adds = {
        "row": lambda n: add(top, nu.Str("n") + nu.str(n), cls=["w"]),
        "line": lambda n: add(Held.id, "a", cls=["w"], into=Held.id),
    }
    cells.run_sync(kv.atomic(nu.ForRangeDo(0, 200, adds[shape])))
    for selector, fit in LONG_WAYS[shape].items():
        for found in (top.select(selector), top.descendants().filter(selector)):
            looks.clear()
            assert cells.run_sync(found.count()) == fit, selector
            assert len(looks) < 5 * 200, selector


async def test_what_many_look_at_is_read_once(cells, tree, ids):
    root = Cell.from_id(ROOT)
    cells.keys.clear()
    found = root.descendants().select(".board .web")
    assert await cells.run(found.count()) == 3
    classes = [key[2] for key in cells.keys if key[-1] == "cls"]
    assert len(classes) == len(set(classes))


# --- a loop over a stream ---


STREAMS = {
    "children": (lambda ids: Cell.from_id(ids["team"]).children(), ["inner", "team/helper"]),
    "siblings": (lambda ids: Cell.from_id(ids["/draft"]).siblings(), ["team", "/status"]),
    "ancestors": (lambda ids: Cell.from_id(ids["inner/chart"]).ancestors(), ["inner", "team", "/"]),
    "descendants": (lambda ids: Cell.from_id(ids["team"]).descendants(), SELECTORS["*"][1:5]),
    "select": (lambda ids: Cell.from_id(ROOT).select(".web"), SELECTORS[".web"]),
}

CHANGES = {
    "detach each": lambda id: nu.IfDo(id != ROOT, Cell.from_id(id).detach()),
    "unmark each": lambda id: Cell.from_id(id).set_class([]) >> Cell.from_id(id).set_attributes({}),
    "add below each": lambda id: add(id, "new", cls=["web"], first=True),
    "move each to the end": lambda id: nu.IfDo(id != ROOT, Cell.from_id(id).parent().append(id)),
}

LOG = Held.log


def named(stream):
    """The names of the cells of a stream."""
    return stream.map(lambda c: c.name).to_list()


@pytest.mark.parametrize(
    ("cells", "drive"), [("memory", nu.run), ("sqlite", nu.run_in_loop)], indirect=["cells"]
)
@pytest.mark.parametrize("stream", STREAMS)
@pytest.mark.parametrize("change", CHANGES)
def test_a_stream_goes_on_with_what_was_there(cells, drive, tree, ids, stream, change):
    stream, there = STREAMS[stream]
    loop = nu.ForEachDo(stream(ids), lambda id: LOG.append(id) >> CHANGES[change](id))
    drive(LOG.set([]) >> loop, cells.ctx)
    assert [tree[id] for id in cells.run_sync(LOG)] == there


@BOTH
def test_what_is_pulled_late_is_as_old_as_the_first(cells, tree, ids):
    stream = cells.run_sync(Cell.from_id(ROOT).select("*"))
    assert tree[next(stream)] == "team"
    cells.run_sync(
        Cell.from_id(ids["inner"]).detach() >> Cell.from_id(ids["team"]).prepend(ids["/draft"])
    )
    assert [tree[id] for id in stream] == SELECTORS["*"][1:]
    assert cells.run_sync(named(Cell.from_id(ROOT).select("*"))) == [
        "team",
        "draft",
        "helper",
        "status",
    ]


@BOTH
async def test_a_loop_reads_what_it_changed(cells, tree):
    """Only the stream is old. A read in the body is a new one."""
    again = nu.IfDo(Cell.from_path("/made").exists().not_(), add(ROOT, "made"))
    await cells.run(nu.ForEachDo(Cell.from_id(ROOT).descendants(), lambda _: again))
    assert await cells.run(named(Cell.from_id(ROOT).children())) == [
        "team",
        "status",
        "draft",
        "made",
    ]


@BOTH
@pytest.mark.parametrize("change", ["detach each", "add below each", "move each to the end"])
async def test_in_an_atomic_a_list_is_taken_first_and_changed_after(cells, tree, change):
    webs = Cell.from_id(ROOT).select(".web").to_list()
    loop = nu.ForEachDo(webs, lambda id: LOG.append(id) >> CHANGES[change](id))
    await cells.run(LOG.set([]) >> kv.atomic(loop))
    assert [tree[id] for id in await cells.run(LOG)] == SELECTORS[".web"]


@BOTH
async def test_in_an_atomic_a_stream_reads_what_was_written_before_it(cells, tree, ids):
    change = Cell.from_id(ids["inner"]).detach() >> add(ids["team"], "new", cls=["web"], first=True)
    await cells.run(kv.atomic(change >> LOG.set(named(Cell.from_id(ids["team"]).select(".web")))))
    assert await cells.run(LOG) == ["new", "helper"]


@BOTH
async def test_a_refused_change_ends_the_loop_and_undoes_only_its_own_atomic(cells, tree):
    root = Cell.from_id(ROOT)
    loop = nu.ForEachDo(
        root.children().to_list(),
        lambda id: (
            nu.Reject(Cell.from_id(id).name == "status", "no", exc_cls=Refused)
            >> Cell.from_id(id).detach()
        ),
    )
    with pytest.raises(Refused):
        await cells.run(kv.atomic(loop))
    assert await cells.run(named(root.children())) == ["team", "status", "draft"]
    with pytest.raises(Refused):
        await cells.run(loop)
    assert await cells.run(named(root.children())) == ["status", "draft"]


@BOTH
def test_a_stream_dropped_halfway_leaves_the_system_free(cells, tree, ids):
    for n in range(20):
        stream = cells.run_sync(Cell.from_id(ROOT).select("*"))
        assert tree[next(stream)] == "team"
        if n % 2:
            stream.close()
        assert cells.run_sync(Cell.from_id(ROOT).select("*").first()) == ids["team"]
        cells.run_sync(add(ids["/draft"], f"n{n}"))
    assert cells.run_sync(Cell.from_id(ids["/draft"]).children().count()) == 20


@BOTH
async def test_loops_over_streams_nest(cells, tree):
    root = Cell.from_id(ROOT)
    inside = nu.ForEachDo(
        root.children(),
        lambda id: nu.ForEachDo(
            Cell.from_id(id).children(), lambda kid: LOG.append(kid) >> Cell.from_id(kid).detach()
        ),
    )
    await cells.run(LOG.set([]) >> inside)
    assert [tree[id] for id in await cells.run(LOG)] == ["inner", "team/helper"]
    assert await cells.run(named(root.descendants())) == ["team", "status", "draft"]
