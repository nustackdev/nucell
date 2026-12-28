"""The store: what ``init_store`` makes of it, and what a new cell starts with."""

from __future__ import annotations

import random
import time

import pytest
from model import STORES

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, make
from nucell.errors import Exists, Refused
from nucell.lang import is_slug
from nucell.store import FORMAT, ROOT, Store, init_store, new_cell, new_cell_id


EMPTY = {
    "cells": {ROOT: {"cls": [], "attributes": {}}},
    "cell_children": {ROOT: {"ids": []}},
    "cell_content": {},
    "indexes": {
        "parent": {},
        "child": {ROOT: {"ids": {}}},
        "by_name": {},
        "by_class": {},
        "by_attribute": {},
        "by_spec": {},
        "tops": {ROOT: True},
    },
}


@pytest.fixture
def drawn_again():
    """Starts the random numbers over, so the same ids are drawn as the last time."""
    state = random.getstate()
    yield lambda: random.seed(7)
    random.setstate(state)


# --- init_store ---


@pytest.mark.parametrize("store", STORES)
async def test_init_makes_a_root_with_nothing_in_it(open_store, store):
    with open_store(store) as system:
        before = time.time()
        await system.run(init_store())
        info = await system.run(kv.atomic(Store.info))
        assert await system.stored() == EMPTY
    assert info == {"format": FORMAT, "created_at": info["created_at"]}
    assert before <= info["created_at"] <= time.time()


async def test_init_again_changes_nothing(system, ids):
    root = Cell.from_id(ROOT)
    await system.run(
        root.set_name("home") >> root.add_class("web") >> root.set_attribute("icon", "bot")
    )
    info, stored = await system.run(kv.atomic(Store.info)), await system.stored()
    await system.run(init_store())
    assert await system.run(kv.atomic(Store.info)) == info
    assert await system.stored() == stored


@pytest.mark.parametrize(
    "part",
    [
        Store.cell_content,
        Store.indexes.cells.by_class,
        Store.indexes.cells.by_attribute,
        Store.indexes.cells.by_spec,
        Store.indexes.cells.tops,
    ],
)
async def test_init_makes_what_is_missing_and_keeps_the_rest(system, ids, part):
    stored = await system.stored()
    await system.run(kv.atomic(part.erase()))
    await system.run(init_store())
    assert await system.stored() == stored


async def test_init_that_breaks_anywhere_makes_nothing(traced):
    """The store breaks at the first call, then at the second, and so on to the last."""
    traced.trace(
        kv.atomic(Store.cells.erase() >> Store.cell_content.erase() >> Store.cell_children.erase())
    )
    for call in range(1, 1000):
        try:
            traced.trace(init_store(), break_at=call)
            break
        except Exception:
            assert not traced.written
    assert call > 5
    assert await traced.stored() == EMPTY


@pytest.mark.parametrize("store", ["sqlite", "lmdb"])
async def test_a_system_is_there_when_its_store_is_opened_again(open_store, store):
    if store not in STORES:
        pytest.skip(f"{store} is not installed")
    with open_store(store, "kept") as system:
        await system.run(init_store() >> add(ROOT, "team", cls=["web"]))
        stored = await system.stored()
    with open_store(store, "kept") as system:
        await system.run(init_store())
        assert await system.stored() == stored


@pytest.mark.parametrize("other", [FORMAT - 1, FORMAT + 1])
async def test_a_store_of_another_format_is_refused_and_left_alone(open_store, other):
    with open_store("memory") as system:
        await system.run(kv.atomic(Store.info.format.set(other)))
        reason = f"^the store has format {other}, this nucell reads {FORMAT}$"
        with pytest.raises(Refused, match=reason):
            await system.run(init_store())
        assert await system.run(kv.atomic(Store.info)) == {"format": other}
        assert not await system.run(kv.atomic(Store.cells.exists()))


async def test_a_program_that_is_not_given_the_system_can_not_reach_it():
    for term in (init_store(), Cell.from_id(ROOT).name, add(ROOT, "x")):
        with pytest.raises(LookupError, match="Store"):
            await nu.arun(term, nu.Context())


# --- new cells ---


async def test_a_new_cell_is_empty_and_has_no_name(system):
    await system.run(kv.atomic(new_cell("n1") >> Store.indexes.cells.tops.set_item("n1", True)))
    assert await system.stored() == {
        "cells": {**EMPTY["cells"], "n1": {"cls": [], "attributes": {}}},
        "cell_children": {**EMPTY["cell_children"], "n1": {"ids": []}},
        "cell_content": {},
        "indexes": {
            "parent": {},
            "child": {ROOT: {"ids": {}}, "n1": {"ids": {}}},
            "by_name": {},
            "by_class": {},
            "by_attribute": {},
            "by_spec": {},
            "tops": {ROOT: True, "n1": True},
        },
    }


@pytest.mark.parametrize("op", [make, lambda **into: add(ROOT, "x", **into)], ids=["make", "add"])
async def test_a_cell_can_be_read_before_it_has_children(system, op):
    id = await system.made(op)
    for cell in (Cell.from_id(id), Cell.from_id(ROOT) / "/"):
        assert await system.run(cell.cls) == []
        assert await system.run(cell.attributes) == {}
    for term in (
        Store.cell_children[id].ids.len(),
        Store.indexes.cells.child[id].ids.len(),
        Store.cells[id].attributes.len(),
        Store.cells[id].cls.len(),
    ):
        assert await system.run(kv.atomic(term)) == 0
    assert await system.run(Cell.from_id(id).children().to_list()) == []


async def test_an_id_is_a_slug_and_no_two_are_the_same(system):
    await system.run(kv.atomic(nu.ForRangeDo(0, 200, lambda _: make())))
    made = set(await system.run(kv.atomic(Store.cells))) - {ROOT}
    assert len(made) == 200
    assert all(map(is_slug, made))


async def test_an_id_that_is_taken_is_drawn_again(system, drawn_again):
    drawn_again()
    first = await system.made(make)
    drawn_again()
    assert await system.made(make) != first
    assert len((await system.stored())["cells"]) == 3


async def test_a_new_cell_is_refused_when_every_id_drawn_is_taken(system, drawn_again):
    drawn_again()
    await system.run(kv.atomic(nu.ForRangeDo(0, 20, lambda _: make())))
    for op in (make(), add(ROOT, "x"), kv.atomic(new_cell_id())):
        drawn_again()
        await system.refused(op, Exists, "^no free id found$")
