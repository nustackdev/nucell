"""Build, move and detach cells in an in-memory tree, printing it after each step.

Run it::

    .venv/bin/python examples/tree.py
"""

from __future__ import annotations

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.store import ROOT, Store, init_store


@nu.host
def Drawn(cells: dict, children: dict, tops: dict) -> str:  # noqa: N802
    """Each tree as text, the one of root first."""

    def draw(id: str, depth: int) -> list[str]:
        cell = cells[id]
        marks = "".join(f" .{c}" for c in cell["cls"])
        attributes = f" {dict(cell['attributes'])}" if cell["attributes"] else ""
        line = f"{'    ' * depth}{cell.get('name', '(no name)')}{marks}{attributes}"
        return [line, *(d for kid in children[id]["ids"] for d in draw(kid, depth + 1))]

    lines = draw(ROOT, 0)
    for id in set(tops) - {ROOT}:
        lines += ["another tree:", *draw(id, 1)]
    return "\n".join(lines) + "\n"


def show(title: str) -> nu.Nu:
    """Print the whole tree, read as one."""
    drawn = Drawn(Store.cells, Store.cell_children, Store.indexes.cells.tops)
    return nu.print(f"-- {title}") >> kv.atomic(nu.print(drawn))


def steps(team_id: nu.Ref, helper_id: nu.Ref) -> nu.Nu:
    """The program. Each ref is set to the id of the cell it is named after."""
    root, team, helper = (Cell.from_id(id) for id in (ROOT, team_id, helper_id))
    return (
        root.set_name("home")
        >> add(root, "team", into=team_id)
        >> add(team, "ideas")
        >> add(team, "helper", cls=["web", "service"], attributes={"icon": "bot"}, into=helper_id)
        >> show("the tree of the spec")
        >> team.prepend(helper)
        >> show("helper first")
        >> team.before(helper)
        >> show("helper moved to the root, before team")
        >> team.detach()
        >> show("team out of the tree, ideas with it")
        >> nu.TryCatch(
            kv.atomic(add(root, "notes") >> add(root, "helper")),
            catch=lambda err: nu.print("refused: ", err, "\n"),
        )
        >> show("two adds as one, the second refused: no notes")
        >> helper.append(team)
        >> show("team back in, under helper")
    )


if __name__ == "__main__":
    program = init_store() >> nu.let(steps, team_id="", helper_id="")
    nu.run(nu.With(kv.memory_navigator(tags=(Store,)), body=program))
