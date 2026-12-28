"""Entities: a kind, the collections cells keep of it, ``search`` and ``clear``."""

from __future__ import annotations

import pytest
from cell_model import Held
from run_specs import log

import nu
import nustd.kv as kv
from nu.lang import UNSET, Unset
from nucell.cell import Cell, add
from nucell.errors import Missing
from nucell.store import ROOT
from nucell_std.entity import (
    Entity,
    SupportsMatch,
    SupportsRender,
    collection,
    item,
    kind_name,
    search,
)
from nucell_std.state import State, clear, state


pytestmark = pytest.mark.timeout(30)

NOTE = "testing.Note"


class Note(Entity, name=NOTE):
    #: ``name`` is a slot here, apart from the name of the kind.
    name = kv.StrRef.slot()
    stars = kv.FloatRef.slot()

    @classmethod
    def match(
        cls,
        item: Note,
        *,
        text: nu.StrArg | Unset = UNSET,
        min_stars: nu.FloatArg | Unset = UNSET,
    ) -> nu.Bool:
        checks: list[nu.Nu] = []
        if text is not UNSET:
            checks.append(nu.Str(item.name.fallback("")).contains(text))
        if min_stars is not UNSET:
            checks.append(nu.Float(item.stars.fallback(0.0)) >= min_stars)
        return nu.And(*checks) if checks else nu.Bool(True)


class Plain(Entity, name="testing.Plain"):
    """A kind that can do nothing."""

    name = kv.StrRef.slot()


class Counter(nu.Shape):
    value = kv.IntRef.slot()


@pytest.fixture
def ids(cells):
    """Three cells, by name."""
    return {name: cells.made(add, ROOT, name) for name in "abc"}


@pytest.fixture
def said(runs):
    """Run a program with a new ``State`` store, and tell what it said."""

    async def said(program):
        await runs.cells.run(nu.With(kv.memory_navigator(tags=(State,)), body=program))
        return runs.said

    return said


def keep(cell, key, kind=Note, **fields):
    """One item at the cell called ``cell``."""
    held = item(kind, key, Cell.from_path(f"/{cell}"))
    return kv.atomic(nu.Sequential(*(getattr(held, k).set(v) for k, v in fields.items())))


def keys(cell, kind=Note):
    held = collection(kind, Cell.from_path(f"/{cell}"))
    return kv.atomic(nu.If(held.exists(), nu.list(held.keys()), None))


# --- a kind ---


def test_a_kind_has_a_full_name_and_the_verbs_it_defines():
    assert kind_name(Note) == NOTE
    assert isinstance(Note, SupportsMatch)
    assert not isinstance(Note, SupportsRender)
    assert not isinstance(Plain, SupportsMatch)
    with pytest.raises(TypeError, match="declares no name"):
        type("Nameless", (Entity,), {})
    for wrong in ("Note", "testing.", ".Note", "a.b.c"):
        with pytest.raises(ValueError, match=r"<package>\.<Name>"):
            type("Misnamed", (Entity,), {}, name=wrong)


def test_only_a_kind_can_be_collected_and_only_one_with_match_searched():
    for wrong in (Counter, NOTE, Entity):
        with pytest.raises(TypeError, match="no Entity subclass"):
            collection(wrong, ROOT)
    with pytest.raises(TypeError, match="no match"):
        search(Plain)


# --- collections ---


async def test_a_collection_keeps_its_order_and_its_items_are_typed(ids, said):
    held = collection(Note, ids["a"])
    assert isinstance(held["x"].stars, kv.FloatRef)
    program = (
        keep("a", "z", name="one")
        >> keep("a", "b", name="two", stars=1.5)
        >> kv.atomic(held.set_item("a", {"name": "three", "stars": 2.0}))
        >> log(keys("a"), kv.atomic(held["b"].stars + held["a"].stars))
        >> kv.atomic(held.move("a", before="z") >> held.del_item("b"))
        >> log(keys("a"))
    )
    assert await said(program) == [["z", "b", "a"], 3.5, ["a", "z"]]


async def test_cells_and_kinds_are_kept_apart(ids, said):
    program = (
        keep("a", "x", name="a")
        >> keep("b", "x", name="b")
        >> keep("a", "x", Plain, name="plain")
        >> kv.atomic(collection(Note, ids["a"]).erase())
        >> log(keys("a"), keys("b"), keys("a", Plain), keys("b", Plain))
    )
    assert await said(program) == [None, ["x"], ["x"], None]


async def test_a_collection_of_a_cell_that_is_not_there_is_missing(ids, said):
    missing = nu.TryCatch(keep("nope", "x", name="n"), errors=Missing, catch=log("missing"))
    assert await said(missing >> log(kv.atomic(State.entities.exists()))) == ["missing", False]


# --- search ---


def hits(found):
    return [(hit["cell"], hit["key"]) for hit in found["hits"]]


async def test_search_goes_over_all_cells_a_page_at_a_time_in_every_tree(ids, said):
    a, b, c = ids.values()
    page = kv.atomic(search(Note, text=Held.text, after=Held.id, limit=nu.Int(1) + 1))
    program = (
        log(kv.atomic(search(Note)))
        >> keep("a", "1", name="basil", stars=1.0)
        >> keep("a", "2", name="mint")
        >> keep("b", "1", name="wild basil", stars=3.0)
        >> keep("c", "1", name="basil")
        >> keep("c", "2", Plain, name="basil")
        >> Cell.from_id(b).detach()
        >> Held.text.set("basil")
        >> Held.id.set("")
        >> log(page)
        >> Held.id.set(b)
        >> log(page, kv.atomic(search(Note, min_stars=2)))
    )
    empty, first, second, starred = await said(program)
    assert empty == {"hits": [], "after": ""}
    assert (hits(first), first["after"]) == ([(a, "1"), (b, "1")], b)
    assert (hits(second), second["after"]) == ([(c, "1")], "")
    assert starred["hits"] == [{"kind": NOTE, "cell": b, "key": "1"}]


async def test_search_from_a_cell_that_keeps_none_any_more_is_missing(ids, said):
    lost = kv.atomic(search(Note, after=ids["a"]))
    program = keep("a", "1", name="x") >> keep("b", "1", name="x") >> clear(ids["a"])
    with pytest.raises(Missing, match=f"search cursor {ids['a']}"):
        await said(program >> log(lost))


# --- clear ---


async def test_clear_erases_all_of_one_cell_and_nothing_else(ids, said):
    def fill(cell):
        count = state(Counter, Cell.from_path(f"/{cell}")).value
        return (
            kv.atomic(count.set(1)) >> keep(cell, "x", name="n") >> keep(cell, "x", Plain, name="p")
        )

    def left(cell):
        count = nu.Int(kv.atomic(state(Counter, ids[cell]).value))
        return log(nu.List.of(count.fallback(None), keys(cell), keys(cell, Plain)))

    program = (
        clear(ids["c"])  # it never kept anything
        >> fill("a")
        >> fill("b")
        >> clear(Cell.from_path("/a"))
        >> left("a")
        >> left("b")
    )
    assert await said(program) == [[None, None, None], [1, ["x"], ["x"]]]


async def test_clear_takes_a_cell_that_is_not_under_root_and_refuses_one_that_is_not_there(
    ids, said
):
    b = Cell.from_id(ids["b"])
    count = state(Counter, b).value
    program = (
        kv.atomic(count.set(1))
        >> b.detach()
        >> clear(b)
        >> log(kv.atomic(count))
        >> nu.TryCatch(clear(Cell.from_path("/b")), errors=Missing, catch=log("missing"))
    )
    assert await said(program) == [None, "missing"]
