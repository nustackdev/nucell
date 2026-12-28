"""Build, move and detach cells in an in-memory tree, printing it after each step.

Run it::

    .venv/bin/python examples/tree.py
"""

from __future__ import annotations

import nu
import nustd.kv as kv
from nucell.cell import Cell, Cells, add
from nucell.store import ROOT, Store, init_store


@nu.host
def Line(depth: int, name: str, cls: list, attributes: dict) -> str:  # noqa: N802
    """One cell as text."""
    marks = "".join(f" .{word}" for word in cls)
    return f"{'    ' * depth}{name}{marks}{f' {attributes}' if attributes else ''}"


def tree(top: Cell, depth: int = 0) -> nu.Nu:
    """Print ``top`` and all inside it, each further in than what it is in."""

    def line(cell: Cell) -> nu.Nu:
        name = cell.name.fallback("(no name)")
        return nu.print(Line(cell.ancestors().count() + depth, name, cell.cls, cell.attributes))

    return Cells.of(top, top.descendants()).each(line)


def show(title: str) -> nu.Nu:
    """Print each tree, the one of root first, all read as one."""
    others = Cells.tops().filter(lambda top: top.id != ROOT)
    drawn = tree(Cell.from_id(ROOT)) >> others.each(
        lambda top: nu.print("another tree:") >> tree(top, 1)
    )
    return nu.print(f"-- {title}") >> kv.atomic(drawn) >> nu.print()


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
