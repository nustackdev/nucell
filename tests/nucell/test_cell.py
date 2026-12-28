"""``Cell``: by path and by id, what it has, where it leads, and what none looks like."""

from __future__ import annotations

import threading

import pytest
from cell_model import Held, grow, none, seeded

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, make, ops
from nucell.errors import Missing, NucellError, Refused
from nucell.store import ROOT


BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)


@pytest.fixture
def ids(cells):
    """The cells of ``WORLD`` by name::

    /
    ├── team
    │   ├── ideas
    │   └── helper
    └── status

    old             a top
    └── draft
    (loose)         a top, with no name
    """
    team = cells.made(add, ROOT, "team", cls=["board"])
    old = cells.made(add, ROOT, "old")
    ids = {
        "root": ROOT,
        "team": team,
        "ideas": cells.made(add, team, "ideas"),
        "helper": cells.made(
            add, team, "helper", cls=["web", "svc"], attributes={"n": 3}, spec="x.spec", version="1"
        ),
        "status": cells.made(add, ROOT, "status"),
        "old": old,
        "draft": cells.made(add, old, "draft"),
        "loose": cells.made(make),
    }
    cells.run_sync(Cell.from_id(old).detach())
    return ids


TO_ONE = ("parent", "first_child", "last_child", "next", "previous", "top")
TO_MANY = ("children", "descendants", "ancestors", "siblings", "next_all", "previous_all")


def looks(name, **what):
    """All that can be read of a cell. What is left out is empty."""
    empty = {"name": name, "cls": [], "attributes": {}, "path": None}
    content = {"spec": None, "version": None, "args": None}
    steps = dict.fromkeys(TO_ONE) | {step: [] for step in TO_MANY}
    is_top = "parent" not in what and "exists" not in what
    return {"exists": True, "is_top": is_top, **empty, **content, **steps, **what}


WORLD = {
    "root": looks(
        None,
        path="/",
        top="root",
        first_child="team",
        last_child="status",
        children=["team", "status"],
        descendants=["team", "ideas", "helper", "status"],
    ),
    "team": looks(
        "team",
        cls=["board"],
        path="/team",
        parent="root",
        top="root",
        first_child="ideas",
        last_child="helper",
        next="status",
        children=["ideas", "helper"],
        siblings=["status"],
        next_all=["status"],
        ancestors=["root"],
        descendants=["ideas", "helper"],
    ),
    "ideas": looks(
        "ideas",
        path="/team/ideas",
        parent="team",
        top="root",
        next="helper",
        siblings=["helper"],
        next_all=["helper"],
        ancestors=["team", "root"],
    ),
    "helper": looks(
        "helper",
        cls=["web", "svc"],
        attributes={"n": 3},
        spec="x.spec",
        version="1",
        args="",
        path="/team/helper",
        parent="team",
        top="root",
        previous="ideas",
        siblings=["ideas"],
        previous_all=["ideas"],
        ancestors=["team", "root"],
    ),
    "status": looks(
        "status",
        path="/status",
        parent="root",
        top="root",
        previous="team",
        siblings=["team"],
        ancestors=["root"],
        previous_all=["team"],
    ),
    "old": looks(
        "old",
        top="old",
        first_child="draft",
        last_child="draft",
        children=["draft"],
        descendants=["draft"],
    ),
    "draft": looks("draft", parent="old", top="old", ancestors=["old"]),
    "loose": looks(None, top="loose"),
}

NOTHING = looks(None, exists=False, cls=None, attributes=None)


async def look(cells, cell, ids):
    """All that ``cell`` reads, with names for ids. See ``looks``."""
    names = {id: name for name, id in ids.items()}
    has = ("name", "cls", "attributes", "spec", "version", "args")
    seen = {what: none(await cells.run(getattr(cell, what))) for what in has}
    seen["exists"] = await cells.run(cell.exists())
    seen["is_top"] = await cells.run(cell.is_top())
    seen["path"] = none(await cells.run(cell.path()))
    for step in TO_ONE:
        seen[step] = names.get(none(await cells.run(getattr(cell, step)())))
    for step in TO_MANY:
        found = await cells.run(getattr(cell, step)().to_list())
        seen[step] = [names[id] for id in found]
    return seen


def test_look_covers_every_public_read():
    """A new property or method on ``Cell`` needs a place in this file."""
    public = {name for name in vars(Cell) if not name.startswith("_")}
    others = {"from_path", "from_id", "id", "contains", "is_before"}
    others |= {"select", "select_one", "matches", "closest"}
    watches = {"on_change", "on_content_change", "on_entry_change", "on_children_change"}
    # The changes. The methods are named as the functions they call.
    changes = set(ops.__all__) & public
    assert public == set(NOTHING) | others | watches | changes


# --- reaching one ---


@BOTH
@pytest.mark.parametrize("name", WORLD)
async def test_what_a_cell_has_and_where_it_leads(cells, ids, name):
    cell = Cell.from_id(ids[name])
    assert await look(cells, cell, ids) == WORLD[name]
    assert await cells.run(cell) == await cells.run(cell.id) == ids[name]


@pytest.mark.parametrize("name", WORLD)
async def test_every_way_to_give_a_cell_reads_the_same(cells, ids, name):
    id, path = ids[name], WORLD[name]["path"]
    await cells.run(Held.id.set(id))
    ways = [Cell.from_id(id), Cell.from_id(nu.Str(id) + ""), Cell.from_id(Cell.from_id(id))]
    ways += [Cell.from_id(Held.id), Cell.from_id(id) / "."]
    if path:
        ways += [
            Cell.from_path(path),
            Cell.from_path(nu.Str(path) + ""),
            Cell.from_id("nope") / path,
        ]
        ways += [Cell.from_path(Cell.from_id(id).path())]
    for cell in ways:
        assert await cells.run(cell) == id
        assert await look(cells, cell, ids) == WORLD[name]


async def test_an_id_that_is_no_cell_does_not_exist(cells):
    assert not await cells.run(Cell.from_id("nope").exists())
    with pytest.raises(Missing, match=r"^no cell nope$"):
        await cells.run(Cell.from_id("nope").detach())


@BOTH
@pytest.mark.parametrize("id", ["", "a/b", "é", "Root", "__order__", "__meta__", "x" * 5000])
async def test_an_id_the_system_does_not_have_is_no_cell(cells, ids, id):
    assert await look(cells, Cell.from_id(id), ids) == NOTHING


@pytest.mark.parametrize(
    ("path", "name"),
    [
        ("/", "root"),
        ("/.", "root"),
        ("/team", "team"),
        ("/./team/.", "team"),
        ("/team/..", "root"),
        ("/team/ideas/../helper", "helper"),
        ("/..", None),
        ("/team/../..", None),
        ("/nope", None),
        ("/nope/..", None),
        ("/team/status", None),
        ("/ideas", None),
        ("/Team", None),
        ("/old", None),
    ],
)
async def test_a_path_leads_to_one_cell_or_none(cells, ids, path, name):
    assert none(await cells.run(Cell.from_path(path))) == ids.get(name)


@pytest.mark.parametrize(
    ("start", "path", "name"),
    [
        ("team", "ideas", "ideas"),
        ("ideas", ".", "ideas"),
        ("ideas", "..", "team"),
        ("ideas", "../helper", "helper"),
        ("ideas", "../../status", "status"),
        ("ideas", "../ideas/..", "team"),
        ("ideas", "../..", "root"),
        ("ideas", "../../..", None),
        ("ideas", "../../../team", None),
        ("ideas", "helper", None),
        ("ideas", "nope/..", None),
        ("ideas", "/status", "status"),
        ("ideas", "/", "root"),
        ("old", "draft", "draft"),
        ("draft", "..", "old"),
        ("draft", "../draft", "draft"),
        ("draft", "../..", None),
        ("draft", "/team", "team"),
        ("loose", ".", "loose"),
        ("loose", "..", None),
    ],
)
async def test_a_path_starts_from_the_cell_or_from_root(cells, ids, start, path, name):
    cell = Cell.from_id(ids[start])
    assert none(await cells.run(cell / path)) == ids.get(name)
    assert none(await cells.run(cell / (nu.Str(path) + ""))) == ids.get(name)


async def test_a_path_goes_on_from_a_path(cells, ids):
    ideas = Cell.from_id(ids["ideas"])
    assert await cells.run(ideas / ".." / ".." / "team/helper") == ids["helper"]
    assert await cells.run((ideas.parent().parent() / "status").parent()) == ROOT


async def test_a_cell_is_found_by_any_name_a_slug_can_be(cells, ids):
    for name in ("__order__", "__meta__", "0", "-", "_", "None", "n" * 300):
        id = cells.made(add, ids["team"], name)
        assert await cells.run(Cell.from_path(f"/team/{name}")) == id
        assert await cells.run(Cell.from_id(id).path()) == f"/team/{name}"


# --- when it is looked up ---


async def test_a_path_follows_the_place_and_an_id_the_cell(cells, ids):
    by_path, by_id = Cell.from_path("/team/ideas"), Cell.from_id(ids["ideas"])
    for change, at_path, path in (
        (Cell.from_id(ids["ideas"]).set_name("plans"), None, "/team/plans"),
        (Cell.from_id(ids["helper"]).set_name("ideas"), "helper", "/team/plans"),
        (Cell.from_id(ROOT).append(ids["ideas"]), "helper", "/plans"),
        (Cell.from_id(ids["ideas"]).detach(), "helper", None),
        (Cell.from_id(ids["helper"]).detach(), None, None),
        (
            Cell.from_id(ids["ideas"]).set_name("ideas")
            >> Cell.from_id(ids["team"]).append(ids["ideas"]),
            "ideas",
            None,
        ),
    ):
        await cells.run(change)
        assert none(await cells.run(by_path)) == ids.get(at_path)
        assert await cells.run(by_id) == ids["ideas"]
        if path:
            assert await cells.run(by_id.path()) == path


async def test_a_term_is_read_when_the_cell_is_used(cells, ids):
    by_path, by_id = Cell.from_path(Held.text), Cell.from_id(Held.text)
    below, chosen = Cell.from_id(ROOT) / Held.text, Cell.from_id(ROOT).select(Held.text).to_list()
    for name in ("team", "status"):
        await cells.run(Held.text.set(f"/{name}"))
        assert await cells.run(by_path.name) == name
        await cells.run(Held.text.set(name))
        assert await cells.run(below.name) == name
        assert await cells.run(chosen) == [ids[name]]
        await cells.run(Held.text.set(ids[name]))
        assert await cells.run(by_id.name) == name


TAKES_TEXT = {
    "from_path": lambda text: Cell.from_path(text),
    "/": lambda text: Cell.from_id(ROOT) / text,
    "select": lambda text: Cell.from_id(ROOT).select(text).to_list(),
    "select_one": lambda text: Cell.from_id(ROOT).select_one(text),
    "matches": lambda text: Cell.from_id(ROOT).matches(text),
    "closest": lambda text: Cell.from_id(ROOT).closest(text),
}


@pytest.mark.parametrize(
    ("take", "text", "why"),
    [
        ("from_path", "team/ideas", "path 'team/ideas' has no start: write cell / 'team/ideas', "),
        (
            "from_path",
            "..",
            "path '..' has no start: write cell / '..', with the cell it starts from",
        ),
        ("from_path", "/a//b", "path '/a//b', position 3: a step is missing"),
        ("from_path", "", "path '', position 0: a step is missing"),
        ("/", "a b", "path 'a b', position 1: "),
        ("select", ".a >", "selector '.a >', position 4: "),
        ("select_one", "> a", "selector '> a', position 0: "),
        ("matches", "[name", "selector '[name', position 5: "),
        ("closest", ":is(a", "selector ':is(a', position 5: "),
    ],
)
async def test_bad_text_is_refused_when_it_runs(cells, take, text, why):
    for given in (text, nu.Str(text) + ""):
        with pytest.raises(ValueError) as raised:
            await cells.run(TAKES_TEXT[take](given))
        assert str(raised.value).startswith(why)


@BOTH
async def test_reads_join_the_atomic_around_them(cells, ids):
    new, seen = Cell.from_path("/team/new"), Held.log
    change = add(ids["team"], "new") >> new.set_class(["x"]) >> new.set_attribute("n", 1)
    read = seen.set(nu.List.of(new.exists(), new.path(), new.cls, new.attributes))
    await cells.run(kv.atomic(change >> read))
    assert await cells.run(seen) == [True, "/team/new", ["x"], {"n": 1}]
    with pytest.raises(Refused):
        await cells.run(kv.atomic(new.set_name("gone") >> Cell.from_id(ROOT).detach()))
    assert await cells.run(new.exists())


@BOTH
def test_a_read_sees_one_state_of_the_system(cells):
    """While another thread renames a cell and its parent together, no path mixes the two."""
    top = cells.made(add, ROOT, "a")
    cell = Cell.from_id(cells.made(add, top, "a"))

    def rename_both():
        for name in "bababababababababababababababa":
            cells.run_sync(kv.atomic(Cell.from_id(top).set_name(name) >> cell.set_name(name)))

    writer, seen = threading.Thread(target=rename_both), set()
    writer.start()
    while writer.is_alive():
        seen.add(cells.run_sync(cell.path()))
        seen.add(cells.run_sync(Cell.from_path("/a/b").exists()))
    writer.join()
    assert seen <= {"/a/a", "/b/b", False}


# --- what it has ---


@BOTH
async def test_attributes_come_back_as_what_they_were(cells):
    given = {"s": "é ☃", "e": "", "i": 3, "big": 10**50, "f": 3.0, "t": True, "o": False}
    id = cells.made(add, ROOT, "a", attributes=given)
    read = await cells.run(Cell.from_id(id).attributes)
    assert {k: (type(v), v) for k, v in read.items()} == {k: (type(v), v) for k, v in given.items()}


async def test_what_it_has_can_be_worked_with_as_what_it_is(cells, ids):
    helper = Cell.from_id(ids["helper"])
    assert await cells.run(helper.name.upper() + "!") == "HELPER!"
    assert await cells.run(helper.cls.contains("web"))
    assert await cells.run(helper.attributes.get_item("n") + 1) == 4
    assert await cells.run(helper.path().split("/")) == ["", "team", "helper"]
    names = Cell.from_id(ROOT).children().map(lambda c: c.name).to_list()
    assert await cells.run(names) == ["team", "status"]


async def test_a_moved_cell_takes_its_new_place_in_tree_order(cells, ids):
    await cells.run(
        Cell.from_id(ids["team"]).prepend(ids["helper"]) >> Cell.from_id(ROOT).append(ids["team"])
    )
    root = await look(cells, Cell.from_id(ROOT), ids)
    assert root["children"] == ["status", "team"]
    assert root["descendants"] == ["status", "team", "helper", "ideas"]


# --- none ---


NOWHERE = [
    (lambda ids: Cell.from_path("/nope"), "at /nope: no nope in root"),
    (lambda ids: Cell.from_path("/team/a/b"), "at /team/a/b: no a in {team}"),
    (lambda ids: Cell.from_path("/team/../.."), "at /team/../..: no .. in root"),
    (lambda ids: Cell.from_id(ROOT).parent(), "at ..: no .. in root"),
    (lambda ids: Cell.from_id(ids["old"]).parent(), "at ..: no .. in {old}"),
    (lambda ids: Cell.from_id(ids["old"]) / "draft/x", "at draft/x: no x in {draft}"),
    (lambda ids: Cell.from_path("/status") / "../zip", "at ../zip: no zip in root"),
    (lambda ids: Cell.from_id("nope"), "nope"),
    # the first place where it got lost
    (lambda ids: (Cell.from_id("nope") / "x").parent(), "nope"),
    (lambda ids: Cell.from_path("/a/b") / "../c", "at /a/b: no a in root"),
    (lambda ids: Cell.from_id(Cell.from_path("/nope")), "at /nope: no nope in root"),
    # a path or an id that reads NULL
    (
        lambda ids: Cell.from_path(Cell.from_id(ids["old"]).path()),
        "at the path <NULL {old}, which is not under root",
    ),
    (lambda ids: Cell.from_path(Cell.from_id("nope").name), "at the path <NULL "),
    (lambda ids: Cell.from_id(ROOT) / Cell.from_id(ids["loose"]).name, "at the path <NULL "),
    (lambda ids: Cell.from_id(Cell.from_id(ids["loose"]).name), ""),
]


@pytest.mark.parametrize(("cell", "where"), NOWHERE)
async def test_no_cell_reads_empty_and_a_change_says_where_it_looked(cells, ids, cell, where):
    cell = cell(ids)
    assert await look(cells, cell, ids) == NOTHING
    for read in (cell, cell.id, cell / "team"):
        assert none(await cells.run(read)) is None
    assert await cells.run(cell.select("*").to_list()) == []
    assert await cells.run(cell.matches("*")) is False
    for one, other in ((cell, ROOT), (Cell.from_id(ROOT), cell), (cell, cell)):
        assert await cells.run(one.contains(other)) is False
        assert await cells.run(one.is_before(other)) is False
    for change in (cell.detach(), add(cell, "x"), cell.append(ids["ideas"]), cell.set_class([])):
        with pytest.raises(Missing) as missing:
            await cells.run(change)
        assert str(missing.value).startswith("no cell " + where.format(**ids))


async def test_a_selector_that_reads_null_finds_nothing(cells, ids):
    for text in (Cell.from_id(ids["loose"]).name, Cell.from_id("nope").path()):
        assert await cells.run(Cell.from_id(ROOT).select(text).to_list()) == []
        assert await cells.run(Cell.from_id(ROOT).matches(text)) is False


async def test_a_fallback_stands_in_for_what_is_not_there(cells, ids):
    nope = Cell.from_path("/nope")
    assert await cells.run(nope.name.fallback("nobody")) == "nobody"
    assert await cells.run(nope.path().fallback("nowhere")) == "nowhere"
    assert await cells.run(nope.cls.fallback([])) == []
    assert await cells.run(nope.fallback(Cell.from_path("/team"))) == ids["team"]
    with pytest.raises(TypeError, match="nothing is stored here"):
        await cells.run(nope.cls.contains("web"))


# --- in ops ---


async def test_a_cell_goes_wherever_an_id_goes(cells, ids):
    root, team, status = map(Cell.from_path, ("/", "/team", "/status"))
    await cells.run(
        status.before(team / "ideas")
        >> status.append(Cell.from_id(ids["old"]))
        >> (team / "helper").after(status / "old/draft")
    )
    order = ["team", "helper", "draft", "ideas", "status", "old"]
    assert (await look(cells, root, ids))["descendants"] == order


async def test_an_op_names_the_sibling_that_is_missing(cells, ids):
    with pytest.raises(NucellError, match=r"^no cell at /zip: no zip in root$"):
        await cells.run(add(ROOT, "x", before=Cell.from_path("/zip")))
    assert not await cells.run(Cell.from_path("/x").exists())


# --- long, deep and random ---


async def test_a_path_may_be_long(cells, ids):
    around = "/ideas/.." * 5_000
    assert await cells.run(Cell.from_path("/team" + around)) == ids["team"]
    assert await cells.run(Cell.from_id(ids["ideas"]) / ("." + "/." * 5_000)) == ids["ideas"]


async def test_a_tree_may_be_deeper_than_python_can_nest(cells):
    depth = 1_100
    down = nu.ForRangeDo(0, depth, lambda _: add(Held.id, "d", into=Held.id))
    await cells.run(kv.atomic(Held.id.set(ROOT) >> down))
    last = Cell.from_id(await cells.run(Held.id))
    path = "/d" * depth
    assert await cells.run(last.path()) == path
    assert await cells.run(Cell.from_path(path) == last)
    assert await cells.run(last / "/".join([".."] * depth)) == ROOT
    assert await cells.run(last.ancestors().count()) == depth
    assert await cells.run(last.top()) == ROOT
    assert await cells.run(Cell.from_id(ROOT).contains(last))
    assert await cells.run((last / "../..").is_before(last))
    assert await cells.run(Cell.from_id(ROOT).descendants().count()) == depth
    assert await cells.run(Cell.from_id(ROOT).select("d d > d").count()) == depth - 2
    assert await cells.run(last.matches("d > d d"))


# --- two cells ---


@pytest.mark.parametrize(
    ("one", "other", "contains", "is_before"),
    [
        ("team", "team", True, False),
        ("team", "ideas", True, True),
        ("ideas", "team", False, False),
        ("root", "helper", True, True),
        ("ideas", "helper", False, True),
        ("helper", "ideas", False, False),
        ("helper", "status", False, True),
        ("status", "helper", False, False),
        ("old", "draft", True, True),
        ("draft", "old", False, False),
        # in two trees
        ("root", "draft", False, False),
        ("draft", "root", False, False),
        ("old", "loose", False, False),
        ("loose", "team", False, False),
    ],
)
async def test_two_cells(cells, ids, one, other, contains, is_before):
    cell = Cell.from_id(ids[one])
    for given in (ids[other], nu.Str(ids[other]) + "", Cell.from_id(ids[other])):
        assert await cells.run(cell.contains(given)) is contains
        assert await cells.run(cell.is_before(given)) is is_before


async def test_text_beside_a_cell_is_an_id_and_no_path(cells, ids):
    for text in ("/team", "team", "nope", ""):
        assert await cells.run(Cell.from_id("nope").contains(text)) is False
        assert await cells.run(Cell.from_id(ROOT).contains(text)) is False
        assert await cells.run(Cell.from_id(ROOT).is_before(text)) is False


# --- what is read ---


@pytest.fixture
def row(cells):
    """Ten cells under root, with one in each, in order. What was read so far is forgotten."""
    row = [cells.made(add, ROOT, f"c{n}") for n in range(10)]
    for id in row:
        cells.made(add, id, "in")
    cells.keys.clear()
    cells.scanned.clear()
    return row


@pytest.mark.parametrize("cells", ["sqlite"], indirect=True)
@pytest.mark.parametrize(
    ("step", "leads_to", "most"),
    [
        (lambda row: Cell.from_id(ROOT).first_child(), 0, 1),
        (lambda row: Cell.from_id(ROOT).last_child(), 9, 1),
        (lambda row: Cell.from_id(row[4]).next(), 5, 1),
        (lambda row: Cell.from_id(row[4]).previous(), 3, 1),
        (lambda row: Cell.from_id(ROOT).children().first(), 0, 1),
        (lambda row: Cell.from_id(ROOT).children().nth(2), 2, 3),
        (lambda row: Cell.from_id(ROOT).descendants().first(), 0, 1),
        (lambda row: Cell.from_id(row[4]).siblings().first(), 0, 1),
    ],
)
@pytest.mark.parametrize("how", ["sync", "async"])
async def test_a_step_reads_no_more_children_than_it_needs(cells, row, step, leads_to, most, how):
    """One more may be looked at, to know where to stop."""
    term = step(row)
    assert (cells.run_sync(term) if how == "sync" else await cells.run(term)) == row[leads_to]
    in_order = ("cell_children", ROOT, "ids", "__order__")
    came_by = [key for key in cells.scanned if key[1:5] == in_order and len(key) > 5]
    assert 1 <= len(set(came_by)) <= most + 1


async def test_a_walk_down_opens_a_cell_only_when_it_gets_there(cells, row):
    third = Cell.from_id(ROOT).descendants().nth(3)
    assert await cells.run(third) == await cells.run(Cell.from_id(row[1]).first_child())
    cells.keys.clear()
    await cells.run(third)
    assert [id for id in cells.read("cell_children") if id in row] == row[:2]


async def test_a_walk_up_reads_no_further_than_it_is_pulled(cells, ids):
    cells.keys.clear()
    assert await cells.run(Cell.from_id(ids["ideas"]).ancestors().first()) == ids["team"]
    assert cells.read("indexes", "cells", "parent") == [ids["ideas"]]


# --- random trees ---


@pytest.mark.parametrize("how", ["sync", "async"])
@BOTH
@pytest.mark.parametrize("seed", range(6))
async def test_every_walk_on_a_random_tree_goes_where_the_spec_says(cells, seed, how):
    rng = seeded(seed)
    tree = grow(cells, rng, size=2 + 3 * seed)

    async def read(term):
        return none(cells.run_sync(term) if how == "sync" else await cells.run(term))

    for id in tree.cells:
        cell, said = Cell.from_id(id), f"seed {seed}, #{id} in\n{tree}"
        has = tuple([await read(what) for what in (cell.name, cell.cls, cell.attributes)])
        assert has == tree.cells[id], said
        assert await read(cell.path()) == tree.path(id), said
        assert await read(cell.is_top()) == tree.is_top(id), said
        for step in TO_ONE:
            assert await read(getattr(cell, step)()) == getattr(tree, step)(id), f"{step}, {said}"
        for step in TO_MANY:
            found = await read(getattr(cell, step)().to_list())
            assert found == getattr(tree, step)(id), f"{step}, {said}"
        for other in rng.sample(list(tree.cells), min(5, len(tree.cells))):
            assert await read(cell.contains(other)) == tree.contains(id, other), f"{other}, {said}"
            assert await read(cell.is_before(other)) == tree.is_before(id, other), (
                f"{other}, {said}"
            )
        for _ in range(4):
            steps = [rng.choice(("..", ".", "a", "b", "c")) for _ in range(rng.randrange(1, 5))]
            path = rng.choice(("", "", "/")) + "/".join(steps)
            assert await read(cell / path) == tree.follow(id, path), f"{path!r}, {said}"
