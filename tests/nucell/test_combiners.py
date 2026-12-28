"""The combiners: what they find from a cell, by class and by attribute."""

from __future__ import annotations

import pytest
from cell_model import ATTRIBUTES, CLASSES, VALUES, Held, grow, seeded

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.combiners import (
    ANY,
    ancestors_by_attribute,
    ancestors_by_class,
    children_by_attribute,
    children_by_class,
    descendants_by_attribute,
    descendants_by_class,
)
from nucell.errors import Refused
from nucell.store import ROOT


BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)
WAYS = pytest.mark.parametrize("how", ["sync", "async"])

ROOT_CELL = Cell.from_id(ROOT)


@pytest.fixture
def ids(cells):
    """The cells by name::

    /
    ├── team        .board          size=3
    │   ├── inner   .board.web      size="3"
    │   │   └── chart   .web        done
    │   └── helper  .web.service    icon=bot
    └── status      .web            size=3.0
    """
    ids = {"root": ROOT}
    for name, parent, cls, attributes in (
        ("team", "root", ["board"], {"size": 3}),
        ("inner", "team", ["board", "web"], {"size": "3"}),
        ("chart", "inner", ["web"], {"done": True}),
        ("helper", "team", ["web", "service"], {"icon": "bot"}),
        ("status", "root", ["web"], {"size": 3.0}),
    ):
        ids[name] = cells.made(add, ids[parent], name, cls=cls, attributes=attributes)
    return ids


@pytest.fixture
def named(cells, ids):
    """The names of what a stream of ids has."""
    names = {id: name for name, id in ids.items()}

    async def named(found):
        return " ".join([names[id] for id in await cells.run(found.to_list())])

    return named


@BOTH
async def test_each_finds_what_it_says(cells, ids, named):
    team, chart = Cell.from_id(ids["team"]), Cell.from_id(ids["chart"])
    for found, names in (
        (descendants_by_class(ROOT_CELL, ["web"]), "inner chart helper status"),
        (descendants_by_class(ROOT_CELL, ["web", "board"]), "inner"),
        (descendants_by_class(ROOT_CELL, ["web"], depth=2), "inner helper status"),
        (descendants_by_class(team, ["board"]), "inner"),
        (descendants_by_class(team, []), "inner chart helper"),
        (descendants_by_class(team, ["nope"]), ""),
        (children_by_class(ROOT_CELL, ["web"]), "status"),
        (children_by_class(team, ("web",)), "inner helper"),
        (ancestors_by_class(chart, ["board"]), "inner team"),
        (ancestors_by_class(chart, ["board", "web"]), "inner"),
        # it is not one of them itself
        (ancestors_by_class(chart, ["web"]), "inner"),
        (descendants_by_attribute(ROOT_CELL, "size"), "team inner status"),
        (descendants_by_attribute(ROOT_CELL, "size", ANY), "team inner status"),
        (descendants_by_attribute(ROOT_CELL, "size", depth=1), "team status"),
        (descendants_by_attribute(ROOT_CELL, "size", 3), "team status"),
        (descendants_by_attribute(ROOT_CELL, "size", "3"), "inner"),
        (descendants_by_attribute(ROOT_CELL, "done", True), "chart"),
        (descendants_by_attribute(ROOT_CELL, "done", False), ""),
        (children_by_attribute(ROOT_CELL, "size"), "team status"),
        (children_by_attribute(team, "icon", "bot"), "helper"),
        (ancestors_by_attribute(chart, "size"), "inner team"),
        (ancestors_by_attribute(chart, "size", 3), "team"),
        # what every cell has is no attribute
        (descendants_by_attribute(ROOT_CELL, "name"), ""),
    ):
        assert await named(found) == names
    assert await cells.run(ancestors_by_class(chart, ["board"]).first()) == ids["inner"]


async def test_what_to_look_for_can_be_read_from_the_store(cells, ids, named):
    helper = Cell.from_id(ids["helper"])
    team = Cell.from_id(ids["team"])
    for found, names in (
        (descendants_by_class(ROOT_CELL, helper.cls), "helper"),
        (descendants_by_class(ROOT_CELL, nu.List.of(nu.Str("bo") + "ard")), "team inner"),
        (
            descendants_by_class(ROOT_CELL, ["web"], team.attributes["size"] - 1),
            "inner helper status",
        ),
        (
            descendants_by_attribute(ROOT_CELL, nu.Str("si") + "ze", team.attributes["size"]),
            "team status",
        ),
        # nothing is read
        (descendants_by_class(ROOT_CELL, nu.List.of(ROOT_CELL.name)), ""),
        (descendants_by_attribute(ROOT_CELL, ROOT_CELL.name), ""),
        (descendants_by_attribute(ROOT_CELL, "size", ROOT_CELL.name), ""),
        (descendants_by_attribute(ROOT_CELL, ROOT_CELL.name, 3), ""),
    ):
        assert await named(found) == names


async def test_true_is_1_and_false_is_0_as_in_python(cells):
    has = {"f": False, "zero": 0, "nil": 0.0, "t": True, "one": 1, "text": "True"}
    ids = {name: cells.made(add, ROOT, name, attributes={"a": has[name]}) for name in has}
    for value, names in (
        (False, ["f", "zero", "nil"]),
        (0, ["f", "zero", "nil"]),
        (True, ["t", "one"]),
        ("True", ["text"]),
    ):
        found = children_by_attribute(ROOT_CELL, "a", value)
        assert await cells.run(found.to_list()) == [ids[name] for name in names]


@pytest.mark.parametrize(
    "classes",
    ["web", "", nu.Str("we") + "b", ROOT_CELL.attributes["word"]],
    ids=["text", "empty", "computed", "stored"],
)
async def test_a_text_for_the_classes_is_refused(cells, classes):
    """Not taken as its letters, which could be the class of another cell. Also with none to ask."""
    await cells.run(ROOT_CELL.set_attribute("word", "web"))
    alone = Cell.from_id(cells.made(add, ROOT, "letters", cls=["w", "e", "b"]))
    for found in (
        descendants_by_class(ROOT_CELL, classes),
        children_by_class(ROOT_CELL, classes),
        ancestors_by_class(alone, classes),
        children_by_class(alone, classes),
    ):
        with pytest.raises(Refused, match="not a list of words"):
            await cells.run(found.to_list())


async def test_from_no_cell_nothing_is_found(cells, ids):
    gone = Cell.from_path("/nope")
    for by_class in (descendants_by_class, children_by_class, ancestors_by_class):
        assert await cells.run(by_class(gone, ["web"]).to_list()) == []
    for by_attribute in (descendants_by_attribute, children_by_attribute, ancestors_by_attribute):
        assert await cells.run(by_attribute(gone, "size").to_list()) == []
        assert await cells.run(by_attribute(gone, "size", 3).to_list()) == []


@WAYS
async def test_one_in_the_function_of_another_reads_both_cells(cells, ids, read):
    pairs = descendants_by_class(ROOT_CELL, ["board"]).map(
        lambda a: children_by_class(a, ["web"]).map(lambda b: a.name + ">" + b.name).to_list()
    )
    assert await read(pairs.to_list()) == [["team>inner", "team>helper"], ["inner>chart"]]
    same = descendants_by_attribute(ROOT_CELL, "size").filter(
        lambda a: descendants_by_class(a, a.cls).exists()
    )
    assert await read(same.to_list()) == [ids["team"]]


@BOTH
@WAYS
@pytest.mark.parametrize("seed", range(6))
async def test_on_a_random_tree_they_find_what_the_spec_says(cells, read, seed):
    rng = seeded(seed)
    tree = grow(cells, rng, size=6 + 5 * seed)
    for id in rng.sample(list(tree.cells), 6):
        cell, depth = Cell.from_id(id), rng.choice((None, 0, 1, 2, 3))
        classes = rng.sample(CLASSES, rng.randrange(3))
        # Some of them are equal and not the same, like 3 and 3.0.
        name, value = rng.choice(ATTRIBUTES), rng.choice(VALUES)
        below, inside, above = tree.descendants(id, depth), tree.kids[id], tree.ancestors(id)
        for found, meant in (
            (descendants_by_class(cell, classes, depth), tree.with_class(below, classes)),
            (children_by_class(cell, classes), tree.with_class(inside, classes)),
            (ancestors_by_class(cell, classes), tree.with_class(above, classes)),
            (
                descendants_by_attribute(cell, name, depth=depth),
                tree.with_attribute(below, name),
            ),
            (
                descendants_by_attribute(cell, name, value, depth),
                tree.with_attribute(below, name, value),
            ),
            (children_by_attribute(cell, name), tree.with_attribute(inside, name)),
            (children_by_attribute(cell, name, value), tree.with_attribute(inside, name, value)),
            (ancestors_by_attribute(cell, name), tree.with_attribute(above, name)),
            (ancestors_by_attribute(cell, name, value), tree.with_attribute(above, name, value)),
        ):
            said = f"seed {seed}, #{id}, {classes}, {name}={value!r}, {depth} in\n{tree}"
            assert await read(found.to_list()) == meant, said


# --- one state ---


@BOTH
async def test_a_loop_goes_on_with_what_was_there(cells, ids):
    """Its body takes away what the cells are found by."""
    found = descendants_by_class(ROOT_CELL, ["web"])
    loop = nu.ForEachDo(
        found, lambda id: Held.log.append(id) >> ROOT_CELL.descendants().remove_class("web")
    )
    await cells.run(Held.log.set([]) >> loop)
    assert await cells.run(Held.log) == [
        ids[name] for name in ("inner", "chart", "helper", "status")
    ]
    assert await cells.run(found.to_list()) == []


@BOTH
async def test_in_an_atomic_it_sees_what_was_written_before_it(cells, ids):
    change = Cell.from_id(ids["team"]).add_class("web") >> Cell.from_id(ids["inner"]).detach()
    found = descendants_by_class(ROOT_CELL, ["web"]).to_list()
    await cells.run(kv.atomic(change >> Held.log.set(found)))
    assert await cells.run(Held.log) == [ids[name] for name in ("team", "helper", "status")]


async def test_the_first_reads_nothing_of_the_others(cells, ids):
    cells.keys.clear()
    assert await cells.run(descendants_by_class(ROOT_CELL, ["web"]).first()) == ids["inner"]
    touched = {id for id in ids.values() for key in cells.keys if id in key}
    assert ids["inner"] in touched
    assert not touched & {ids["chart"], ids["helper"], ids["status"]}
