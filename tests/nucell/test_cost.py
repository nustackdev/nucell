"""What the ops touch in the store: the keys they write, and that the system may grow around them."""

from __future__ import annotations

import pytest

import nu
import nustd.kv as kv
from nucell.cell import Cell, Cells, add, make
from nucell.store import ROOT, Store, init_store


N0, N1, N9 = (Cell.from_path(path) for path in ("/n0", "/n1", "/n9"))

OPS = {
    "init_store": init_store(),
    "make": make(),
    "add": add(ROOT, "new"),
    "add first": add(ROOT, "new", first=True),
    "add before": add(ROOT, "new", before=N1),
    "add after": add(ROOT, "new", after=N1),
    "append": Cell.from_id(ROOT).append(N1),
    "prepend": Cell.from_id(ROOT).prepend(N1),
    "before": N9.before(N1),
    "after": N9.after(N1),
    "append elsewhere": N0.append(N1),
    "append into a full one": N0.set_name("new") >> N1.append(Cell.from_path("/new")),
    "detach": N1.detach(),
    "detach and append": N1.detach() >> Cell.from_id(ROOT).append(N1 / "/n0"),
    "set_name": N1.set_name("new"),
    "set_class": N1.set_class(["web"]),
    "set_attributes": N1.set_attributes({"size": 1}),
    "set_attribute": N1.set_attribute("size", 1),
    "remove_attribute": N1.remove_attribute("size"),
    "set_content": N1.set_content("x.other", "1"),
    "add with a spec": add(ROOT, "new", spec="x.spec", version="1"),
    "clone": N1.clone(into=Store.cells[ROOT].attributes["copy"]),
    "append many": N0.append(N1, N9),
    "before itself": N1.before(N1),
    "replace_with": N1.replace_with(N9),
    "replace_children": N9.replace_children(N1),
    "add_class": N1.add_class("web"),
    "wrap_all": Cells.of(N1, N9).wrap_all(N0),
}


@pytest.mark.parametrize("op", OPS)
def test_an_op_costs_the_same_in_a_large_system(small_and_large, op):
    """Among 20 and among 500 siblings, with 20 and with 500 cells below, all of one Spec.

    Nothing is committed.
    """
    calls = []
    for system in small_and_large:
        with pytest.raises(ZeroDivisionError):
            system.trace(kv.atomic(OPS[op] >> nu.Raise("undo", exc_cls=ZeroDivisionError)))
        calls.append(system.calls)
    small, large = calls
    assert large <= small * 1.2


ideas, team = Cell.from_path("/team/ideas"), Cell.from_path("/team")
last = Cell.from_path("/team/last")

#: The records each op writes: by the names of the cells, or with ``new`` for the one it makes.
RECORDS = {
    "make": (
        make(),
        {
            "cells new",
            "cells new cls",
            "cells new attributes",
            "cell_children new",
            "cell_children new ids",
            "indexes cells child new",
            "indexes cells tops new",
        },
    ),
    "add": (
        add(team, "x"),
        {
            "cells new",
            "cells new name",
            "cells new cls",
            "cells new attributes",
            "cell_children new",
            "cell_children new ids",
            "cell_children team ids",
            "indexes cells child new",
            "indexes cells child team",
            "indexes cells parent new",
            "indexes cells by_name x",
        },
    ),
    "move": (
        Cell.from_id(ROOT).append(ideas),
        {
            "cell_children team ids",
            "cell_children root ids",
            "indexes cells child team",
            "indexes cells child root",
            "indexes cells parent ideas",
        },
    ),
    "reorder": (team.append(ideas), {"cell_children team ids", "indexes cells parent ideas"}),
    "reorder two": (
        team.prepend(last, ideas),
        {"cell_children team ids", "indexes cells parent last"},
    ),
    "next to itself": (ideas.before(ideas), set()),
    "where it is": (team.append(last), set()),
    "an added class it has": (ideas.add_class(), set()),
    "a removed class it has not": (ideas.remove_class("x"), set()),
    "replace_with": (
        ideas.replace_with(last),
        {
            "cell_children team ids",
            "indexes cells child team",
            "indexes cells parent ideas",
            "indexes cells tops ideas",
        },
    ),
    "detach": (
        ideas.detach(),
        {
            "cell_children team ids",
            "indexes cells child team",
            "indexes cells parent ideas",
            "indexes cells tops ideas",
        },
    ),
    "rename": (
        ideas.set_name("x"),
        {
            "cells ideas name",
            "indexes cells child team",
            "indexes cells by_name ideas",
            "indexes cells by_name x",
        },
    ),
    "the same name": (ideas.set_name("ideas"), set()),
    "class": (ideas.set_class(["web"]), {"cells ideas cls", "indexes cells by_class web"}),
    "the class it has": (last.set_class(["web", "x"]), set()),
    "one word more, one less": (
        last.set_class(["y", "x"]),
        {"cells last cls", "indexes cells by_class web", "indexes cells by_class y"},
    ),
    "the same words again": (last.set_class(["x", "web", "x"]), {"cells last cls"}),
    "attributes": (
        ideas.set_attributes({"size": 1}),
        {"cells ideas attributes", "indexes cells by_attribute size"},
    ),
    "the attributes it has": (last.set_attributes({"n": 1, "at": ""}), set()),
    "another value among attributes": (
        last.set_attributes({"n": 2, "at": ""}),
        {"cells last attributes"},
    ),
    "set_attribute": (
        ideas.set_attribute("size", 1),
        {"cells ideas attributes", "indexes cells by_attribute size"},
    ),
    "the value it has": (last.set_attribute("n", 1), set()),
    "another value": (last.set_attribute("n", 2), {"cells last attributes"}),
    "the same number of another type": (last.set_attribute("n", 1.0), {"cells last attributes"}),
    "remove_attribute": (ideas.remove_attribute("size"), set()),
    "first content": (
        ideas.set_content("x.spec", "1"),
        {
            "cell_content ideas",
            "cell_content ideas spec",
            "cell_content ideas version",
            "cell_content ideas args",
            "indexes cells by_spec x.spec",
        },
    ),
}


@pytest.mark.parametrize("op", RECORDS)
async def test_an_op_writes_these_records_and_no_other(traced, op):
    """``ideas`` has a cell in it, and that one is never written."""
    op, records = RECORDS[op]
    traced.trace(
        add(ROOT, "team")
        >> add(team, "ideas")
        >> add(ideas, "deep")
        >> add(team, "last", cls=["web", "x"], attributes={"n": 1, "at": ""})
    )
    cells = (await traced.stored())["cells"]
    names = {ROOT: ROOT} | {id: cell["name"] for id, cell in cells.items() if id != ROOT}
    traced.trace(op)
    made = set((await traced.stored())["cells"]) - set(cells)
    names |= dict.fromkeys(made, "new")
    assert {
        " ".join(names.get(part, part) for part in key[: 4 if key[0] == "indexes" else 3])
        for key in traced.written
    } == records


@pytest.mark.parametrize("system", [0, 1], ids=["small", "large"])
def test_moving_a_cell_writes_as_much_whatever_is_below_it(small_and_large, system):
    system = small_and_large[system]
    system.trace(Cell.from_id(ROOT).append(N1))
    alone = len(system.written)
    system.trace(Cell.from_id(ROOT).append(N9))
    assert len(system.written) == alone
