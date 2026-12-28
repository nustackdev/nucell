"""The streams of a ``Cell``: what they read, and what a loop over one sees when the system changes."""

from __future__ import annotations

import pytest
from cell_model import Held

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.combiners import children_by_class, descendants_by_class
from nucell.errors import Refused
from nucell.store import ROOT


#: A loop that sees its own changes would never end.
pytestmark = pytest.mark.timeout(60)

BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)

#: All below the root, in tree order, and those with ``web`` in their class.
EVERY = ["team", "inner", "inner/chart", "inner/status", "team/helper", "/status", "/draft"]
WEB = ["inner", "inner/chart", "team/helper", "/status"]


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


# --- what is read ---


@pytest.fixture
def reads(cells, tree):
    """Run a term. Yields the cells it looked at, and those whose children it looked for."""

    async def reads(term):
        cells.keys.clear()
        await cells.run(term)
        return [[tree[id] for id in cells.read(what)] for what in ("cells", "cell_children")]

    return reads


async def test_a_walk_down_opens_no_cell_below_its_depth(reads):
    root = Cell.from_id(ROOT)
    assert await reads(root.descendants(1).to_list()) == [["/"], ["/"]]
    assert await reads(root.descendants(2).to_list()) == [["/"], ["/", "team", "/status", "/draft"]]
    assert await reads(root.descendants(0).to_list()) == [["/"], ["/"]]
    looked, opened = await reads(children_by_class(root, ["web"]).to_list())
    assert (looked, opened) == (["/", "team", "/status", "/draft"], ["/"])


async def test_a_stream_stops_reading_when_it_is_no_longer_pulled(reads):
    root = Cell.from_id(ROOT)
    assert await reads(root.descendants().first()) == [["/"], ["/"]]
    webs = descendants_by_class(root, ["web"])
    assert await reads(webs.first()) == [["/", "team", "inner"], ["/", "team"]]
    assert await reads(webs.map(lambda c: c.name == "chart").any()) == [
        ["/", "team", "inner", "inner/chart"],
        ["/", "team", "inner"],
    ]


@pytest.mark.parametrize("cells", ["sqlite"], indirect=True)
async def test_children_are_read_one_by_one_as_they_are_pulled(cells):
    wide, root = Cell.from_id(cells.made(add, ROOT, "wide")), Cell.from_id(ROOT)
    many = nu.ForRangeDo(0, 300, lambda n: add(wide, nu.Str("n") + nu.str(n)))
    await cells.run(kv.atomic(many))
    for stream in (wide.children(), wide.descendants(), root.children().children()):
        cells.scanned.clear()
        await cells.run(stream.first())
        assert 0 < len(cells.scanned) < 10


# --- a loop over a stream ---


STREAMS = {
    "children": (lambda ids: Cell.from_id(ids["team"]).children(), ["inner", "team/helper"]),
    "siblings": (lambda ids: Cell.from_id(ids["/draft"]).siblings(), ["team", "/status"]),
    "ancestors": (lambda ids: Cell.from_id(ids["inner/chart"]).ancestors(), ["inner", "team", "/"]),
    "descendants": (lambda ids: Cell.from_id(ids["team"]).descendants(), EVERY[1:5]),
    "by class": (lambda ids: descendants_by_class(Cell.from_id(ROOT), ["web"]), WEB),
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
    stream = cells.run_sync(Cell.from_id(ROOT).descendants())
    assert tree[next(stream)] == "team"
    cells.run_sync(
        Cell.from_id(ids["inner"]).detach() >> Cell.from_id(ids["team"]).prepend(ids["/draft"])
    )
    assert [tree[id] for id in stream] == EVERY[1:]
    assert cells.run_sync(named(Cell.from_id(ROOT).descendants())) == [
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
    webs = descendants_by_class(Cell.from_id(ROOT), ["web"]).to_list()
    loop = nu.ForEachDo(webs, lambda id: LOG.append(id) >> CHANGES[change](id))
    await cells.run(LOG.set([]) >> kv.atomic(loop))
    assert [tree[id] for id in await cells.run(LOG)] == WEB


@BOTH
async def test_in_an_atomic_a_stream_reads_what_was_written_before_it(cells, tree, ids):
    change = Cell.from_id(ids["inner"]).detach() >> add(ids["team"], "new", cls=["web"], first=True)
    await cells.run(
        kv.atomic(
            change >> LOG.set(named(descendants_by_class(Cell.from_id(ids["team"]), ["web"])))
        )
    )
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
        stream = cells.run_sync(Cell.from_id(ROOT).descendants())
        assert tree[next(stream)] == "team"
        if n % 2:
            stream.close()
        assert cells.run_sync(Cell.from_id(ROOT).descendants().first()) == ids["team"]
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
