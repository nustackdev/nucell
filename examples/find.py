"""Find cells by path, by class and by attribute, ask what one has, and react to a change.

Run it::

    .venv/bin/python examples/find.py
"""

from __future__ import annotations

import asyncio

import nu
import nustd.kv as kv
from nucell.cell import Cell, Cells, add
from nucell.combiners import (
    ancestors_by_class,
    children_by_class,
    descendants_by_attribute,
    descendants_by_class,
)
from nucell.store import Store, init_store


root, team = Cell.from_path("/"), Cell.from_path("/team")
ideas, helper = team / "ideas", team / "helper"


def tree() -> nu.Nu:
    """``/team`` with ``ideas`` and ``helper``, and ``/status``."""
    return (
        add(root, "team", cls=["board"])
        >> add(team, "ideas", cls=["web"])
        >> add(team, "helper", cls=["web", "service"], attributes={"icon": "bot"})
        >> add(root, "status", cls=["web"])
    )


def paths(cells: Cells) -> nu.Nu:
    """The paths of ``cells``, as one line."""
    return nu.Str(", ").join(cells.map(lambda cell: cell.path()).to_list())


def is_web(cell: Cell) -> nu.Bool:
    return cell.cls.contains("web")


def finding() -> nu.Nu:
    """Paths, steps and combiners. Nothing here changes the tree."""
    return (
        nu.print("/team/helper has", helper.cls, helper.attributes)
        >> nu.print("../ideas from there is", (helper / "../ideas").path())
        >> nu.print("/team/nope is", (team / "nope").name.fallback("not there"))
        >> nu.print("children of root:", paths(root.children()))
        >> nu.print("web, in root:", paths(descendants_by_class(root, ["web"])))
        >> nu.print("web, directly in root:", paths(children_by_class(root, ["web"])))
        >> nu.print("bots, in team:", paths(descendants_by_attribute(team, "icon", "bot")))
        >> nu.print("the board helper is on:", ancestors_by_class(helper, ["board"]).first().path())
        >> nu.print("not web, in root:", paths(root.descendants().exclude(is_web)))
        >> nu.print("helper is web:", is_web(helper))
    )


def watching() -> nu.Nu:
    """Print the children of ``/team`` whenever one of them comes, goes or moves."""
    look = nu.Reconcile(team.on_children_change(), nu.print("team has", paths(team.children())))
    pause = nu.Delay(0.05)
    changes = (
        pause
        >> nu.print("- add notes")
        >> add(team, "notes")
        >> pause
        >> nu.print("- rename ideas, which is no news for the parent")
        >> ideas.set_name("plans")
        >> pause
        >> nu.print("- move helper to the root")
        >> root.append(helper)
        >> pause
    )
    return look & changes


if __name__ == "__main__":
    program = init_store() >> tree() >> finding() >> nu.Delay(0.05) >> watching()
    asyncio.run(nu.arun(nu.With(kv.memory_navigator(tags=(Store,)), body=program)))
