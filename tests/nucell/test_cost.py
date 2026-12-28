"""What the ops touch in the store: the keys they write, and that the system may grow around them."""

from __future__ import annotations

import pytest

import nu
import nustd.kv as kv
from nucell.cell import (
    Cell,
    add,
    attach,
    del_attribute,
    detach,
    edit,
    make,
    ops,
    set_attribute,
    set_content,
)
from nucell.store import ROOT, Store, init_store


N0, N1, N9 = (Cell.from_path(path) for path in ("/n0", "/n1", "/n9"))

OPS = {
    "init_store": init_store(),
    "make": make(),
    "add": add(ROOT, "new"),
    "add first": add(ROOT, "new", first=True),
    "add before": add(ROOT, "new", before=N1),
    "add after": add(ROOT, "new", after=N1),
    "attach last": attach(N1, ROOT),
    "attach first": attach(N1, ROOT, first=True),
    "attach before": attach(N1, ROOT, before=N9),
    "attach after": attach(N1, ROOT, after=N9),
    "attach elsewhere": attach(N1, N0),
    "attach into a full one": edit(N0, name="new") >> attach(Cell.from_path("/new"), N1),
    "detach": detach(N1),
    "detach and attach": detach(N1) >> attach(N1.at("/n0"), ROOT),
    "edit": edit(N1, name="new", cls=["web"], attributes={"size": 1}),
    "set_attribute": set_attribute(N1, "size", 1),
    "del_attribute": del_attribute(N1, "size"),
    "set_content": set_content(N1, "x.other", "1"),
    "add with a spec": add(ROOT, "new", spec="x.spec", version="1"),
    "clone": N1.clone(into=Store.cells[ROOT].attributes["copy"]),
    "append many": N0.append(N1, N9),
    "before": N1.before(N9),
    "before itself": N1.before(N1),
    "after": N9.after(N1),
    "replace_with": N1.replace_with(N9),
    "replace_children": N9.replace_children(N1),
    "add_class": N1.add_class("web"),
    "wrap_all": ops.wrap_all(nu.List.of(N1, N9), N0),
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
            "entries new",
            "entries new children",
            "indexes by_name new",
            "indexes detached new",
        },
    ),
    "add": (
        add(team, "x"),
        {
            "cells new",
            "cells new name",
            "cells new cls",
            "cells new attributes",
            "entries new",
            "entries new children",
            "entries team children",
            "indexes by_name new",
            "indexes by_name team",
            "indexes parents new",
        },
    ),
    "move": (
        attach(ideas, ROOT),
        {
            "entries team children",
            "entries root children",
            "indexes by_name team",
            "indexes by_name root",
            "indexes parents ideas",
        },
    ),
    "reorder": (attach(ideas, team), {"entries team children", "indexes parents ideas"}),
    "reorder two": (
        team.prepend(last, ideas),
        {"entries team children", "indexes parents last"},
    ),
    "next to itself": (ideas.before(ideas), set()),
    "where it is": (team.append(last), set()),
    "an added class it has": (ideas.add_class(), set()),
    "a removed class it has not": (ideas.remove_class("x"), set()),
    "replace_with": (
        ideas.replace_with(last),
        {
            "entries team children",
            "indexes by_name team",
            "indexes parents ideas",
            "indexes detached ideas",
        },
    ),
    "detach": (
        detach(ideas),
        {
            "entries team children",
            "indexes by_name team",
            "indexes parents ideas",
            "indexes detached ideas",
        },
    ),
    "rename": (edit(ideas, name="x"), {"cells ideas name", "indexes by_name team"}),
    "the same name": (edit(ideas, name="ideas"), set()),
    "class": (edit(ideas, cls=["web"]), {"cells ideas cls"}),
    "attributes": (edit(ideas, attributes={"size": 1}), {"cells ideas attributes"}),
    "set_attribute": (set_attribute(ideas, "size", 1), {"cells ideas attributes"}),
    "del_attribute": (del_attribute(ideas, "size"), set()),
    "nothing": (edit(ideas), set()),
    "first content": (
        set_content(ideas, "x.spec", "1"),
        {
            "content ideas",
            "content ideas spec",
            "content ideas version",
            "content ideas args",
            "indexes by_spec x.spec",
        },
    ),
}


@pytest.mark.parametrize("op", RECORDS)
async def test_an_op_writes_these_records_and_no_other(traced, op):
    """``ideas`` has a cell in it, and that one is never written."""
    op, records = RECORDS[op]
    traced.trace(add(ROOT, "team") >> add(team, "ideas") >> add(ideas, "deep") >> add(team, "last"))
    cells = (await traced.stored())["cells"]
    names = {ROOT: ROOT} | {id: cell["name"] for id, cell in cells.items() if id != ROOT}
    traced.trace(op)
    made = set((await traced.stored())["cells"]) - set(cells)
    names |= dict.fromkeys(made, "new")
    assert {
        " ".join(names.get(part, part) for part in key[:3]) for key in traced.written
    } == records


@pytest.mark.parametrize("system", [0, 1], ids=["small", "large"])
def test_moving_a_cell_writes_as_much_whatever_is_below_it(small_and_large, system):
    system = small_and_large[system]
    system.trace(attach(N1, ROOT))
    alone = len(system.written)
    system.trace(attach(N9, ROOT))
    assert len(system.written) == alone
