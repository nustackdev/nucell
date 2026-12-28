"""The tree of the cells: opened level by level, a page of children at a time."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.itertools as it
import nustd.kv as kv
from nucell.cell import Cells
from nucell.run import Runs
from nucell.store import ROOT

from . import pages
from .listing import keep_right
from .rows import tree_row


if TYPE_CHECKING:
    from nucell.cell import Cell
    from nustd import ui


__all__ = ["DEEP", "LEVEL", "Tree", "line_of", "reveal", "tree_view"]


#: The key of the node that holds the tops that are not root. No cell has such an id.
OTHERS = "(others)"

#: How many children a cell shows at first, and how many more each time.
LEVEL = 50

#: The tree opens itself down to a cell only when that is no deeper than this.
DEEP = 40


class Tree(nu.Shape):
    """What the tree of a tab holds, also while another page is shown."""

    #: By a cell that was opened: how many of its children to show.
    limits = nu.ObjectRef.slot()
    #: The cells from the top down to the one that is selected.
    line = nu.ObjectRef.slot()
    #: The nodes as they were drawn.
    nodes = nu.ObjectRef.slot()


# --- plain Python over what was read ---


def _above(line: list) -> list:
    """The nodes to open so that the last of ``line`` can be seen."""
    return [ROOT if line[0] == ROOT else OTHERS, *line[:-1]]


@nu.host
def _Limits(limits: dict, line: list) -> dict:  # noqa: N802
    return {**dict.fromkeys(_above(line), LEVEL), **limits}


@nu.host
def _More(limits: dict, parent: str) -> dict:  # noqa: N802
    return {**limits, parent: limits.get(parent, 0) + LEVEL}


@nu.host
def _Expanded(expanded: list, line: list) -> list:  # noqa: N802
    return list(dict.fromkeys([*expanded, *_above(line)]))


@nu.host
def _Ids(levels: dict, line: list) -> list:  # noqa: N802
    return list(dict.fromkeys([ROOT, *line, *(id for at in levels.values() for id in at["ids"])]))


@nu.host
def _Kind(key: str) -> list:  # noqa: N802
    """What a node stands for, ``cell``, ``more``, ``wait`` or ``others``, and of which cell."""
    kind, _, id = key.rpartition(":")
    return ["others", ""] if key == OTHERS else [kind or "cell", id]


@nu.host
def _Nodes(levels: dict, line: list, rows: list, others: bool) -> list:  # noqa: N802
    """The levels as the nodes of a ``TreeRef``, one list.

    A cell with something in it that is not read yet gets one node to stand for it, so that it
    can be opened. Those on ``line`` are always there, also past the end of what a level shows.
    """
    held = {row["key"]: row for row in rows}
    nodes: list[dict] = []

    def cell(id: str, parent: str) -> None:
        row = held.get(id)
        if row is None:
            return
        label = "/" if id == ROOT else row["label"]
        nodes.append({"key": id, "parent": parent, "label": label, "badge": row["badge"]})
        below(id, row["inside"])

    def below(parent: str, inside: bool) -> None:
        if parent not in levels:
            if inside:
                nodes.append({"key": f"wait:{parent}", "parent": parent, "label": "…"})
            return
        ids = levels[parent]["ids"]
        # One that is past the end comes first, where it is seen, with a gap after it.
        for above, id in zip([OTHERS, *line], line, strict=False):
            if above == parent and id not in ids and id != ROOT:
                cell(id, parent)
                nodes.append({"key": f"wait:{parent}", "parent": parent, "label": "…"})
        for id in ids:
            cell(id, parent)
        if levels[parent]["more"]:
            icon = "chevrons-down"
            nodes.append({"key": f"more:{parent}", "parent": parent, "label": "More", "icon": icon})

    cell(ROOT, "")
    if others:
        nodes.append({"key": OTHERS, "parent": "", "label": "Other tops"})
        below(OTHERS, True)
    return nodes


# --- the terms ---


def line_of(cell: Cell) -> nu.List:
    """The cells from the top down to this one. Only the nearest, when it is far down."""
    above = it.islice(cell.ancestors(), DEEP + 1)
    return nu.List(it.chain(nu.List.of(cell.id), above).to_list()).reversed().to_list()


def _look(tree: ui.TreeRef) -> nu.Nu:
    """Read every level that was opened, and draw the tree if it is another now."""

    def nodes(levels: nu.Ref) -> nu.Nu:
        rows = Cells.of(nu.List(_Ids(levels, Tree.line))).map(tree_row).to_list()
        others = nu.List(pages.tops(1)["ids"]).len() > 0
        return _Nodes(levels, Tree.line, rows, others)

    def draw(found: nu.Ref) -> nu.Nu:
        return nu.IfDo(found != Tree.nodes, Tree.nodes.set(found) >> tree.set(found))

    return nu.let(draw, found=kv.atomic(nu.let(nodes, levels=pages.levels(Tree.limits, OTHERS))))


def reveal(tree: ui.TreeRef, line: nu.Nu) -> nu.Nu:
    """Open the tree down to the last of ``line``, and select it."""
    line = nu.List(line)
    down = (
        Tree.limits.set(_Limits(Tree.limits, line))
        >> _look(tree)
        >> tree.set_expanded(_Expanded(tree.expanded(), line))
    )
    select = tree.set_selected(line.last_elem())
    return Tree.line.set(line) >> nu.IfDo(line.len() <= DEEP, down) >> select


def tree_view(tree: ui.TreeRef, history: ui.HistoryRef, again: nu.Nu) -> nu.Nu:
    """Keep the tree right, and open, page and pick in it. Never ends."""

    def more(parent: nu.Nu) -> nu.Nu:
        return Tree.limits.set(_More(Tree.limits, parent)) >> _look(tree)

    def picked(kind: nu.Ref) -> nu.Nu:
        # Only a cell can be selected. A click on another node gives the selection back.
        back = tree.set_selected(nu.List(Tree.line).last_elem())
        to = history.push(nu.Str("/cells?id=") + nu.Str(kind[1]))
        return nu.SwitchDo(kind[0], {"cell": to, "more": more(kind[1]) >> back}, default=back)

    def toggled(ev: nu.Ref) -> nu.Nu:
        unread = nu.Dict(Tree.limits).contains(ev["key"]).not_()
        return nu.IfDo(nu.And(ev["open"], unread), more(ev["key"]))

    change = nu.OnAny(pages.on_cells(), Runs.on_by_state_change("going"))
    return nu.ParallelAsync(
        keep_right(change, _look(tree)),
        nu.ReactEvery(again, _look(tree)),
        nu.ReactEvery(
            nu.OnAny(tree.on_select(), tree.on_open()),
            lambda ev: nu.let(picked, kind=_Kind(ev["key"])),
        ),
        nu.ReactEvery(tree.on_toggle(), toggled),
    )
