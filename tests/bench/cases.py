"""What is measured, as a list. To measure something else, add a :class:`Case`."""

from __future__ import annotations

from typing import TYPE_CHECKING, NamedTuple

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, make

from .tree import Made, forget


if TYPE_CHECKING:
    from collections.abc import Callable

    from .tree import Tree


__all__ = ["CASES", "Case"]


class Case(NamedTuple):
    """One thing to measure."""

    #: The group and what it does. ``--only`` looks in here.
    name: str
    #: Builds the term. A stream is read to its end.
    term: Callable[[Tree], nu.Nu]
    #: For a change: what puts everything back. Not measured.
    undo: Callable[[Tree], nu.Nu] | None = None
    #: It looks for what is nowhere.
    in_vain: bool = False


def _add_many(t: Tree) -> nu.Nu:
    return nu.ForRangeDo(0, 100, lambda n: add(t.empty, nu.Str("n") + nu.str(n)))


def _forget_many(t: Tree) -> nu.Nu:
    return t.empty.children().each(lambda c: c.detach() >> forget(c))


def _back(cell: Callable[[Tree], Cell]) -> Callable[[Tree], nu.Nu]:
    """Puts a cell back before the sibling it has now. Worked out before the change."""

    def undo(t: Tree) -> nu.Nu:
        next, id = t.run(cell(t).next()), t.run(cell(t))
        return Cell.from_id(next).before(id)

    return undo


CASES = [
    # --- a cell and what it has ---
    Case("read from_id", lambda t: t.card),
    Case("read from_path", lambda t: Cell.from_path("/b5/c0")),
    Case("read name", lambda t: t.card.name),
    Case("read path", lambda t: t.card.path()),
    # --- one step ---
    Case("step parent", lambda t: t.card.parent()),
    Case("step first_child", lambda t: t.board.first_child()),
    Case("step last_child", lambda t: t.board.last_child()),
    Case("step next", lambda t: t.card.next()),
    Case("step previous", lambda t: t.card.previous()),
    # --- walks ---
    Case("up top", lambda t: t.card.top()),
    Case("up ancestors", lambda t: t.card.ancestors()),
    Case("up contains", lambda t: t.root.contains(t.card)),
    Case("up is_before", lambda t: t.card.is_before(t.leaf)),
    Case("inside children", lambda t: t.board.children()),
    Case("inside descendants", lambda t: t.root.descendants()),
    Case("inside descendants of part", lambda t: t.part.descendants()),
    Case("beside siblings", lambda t: t.card.siblings()),
    Case("beside next_all", lambda t: t.board.first_child().next_all()),
    Case("beside previous_all", lambda t: t.board.last_child().previous_all()),
    # --- many: from all inside one board ---
    Case("many first", lambda t: t.board.descendants().first()),
    Case("many count", lambda t: t.board.descendants().count()),
    Case("many filter selector", lambda t: t.board.descendants().filter(".web")),
    Case(
        "many filter function",
        lambda t: t.board.descendants().filter(lambda c: c.cls.contains("web")),
    ),
    Case(
        "many filter cells",
        lambda t: t.board.descendants().filter(t.board.children()),
    ),
    Case("many union", lambda t: t.board.descendants().union(t.other.descendants())),
    Case("many map name", lambda t: t.board.descendants().map(lambda c: c.name)),
    Case("many map path", lambda t: t.board.descendants().map(lambda c: c.path())),
    Case("many parent", lambda t: t.board.descendants().parent()),
    Case("many next", lambda t: t.board.descendants().next()),
    Case("many children", lambda t: t.board.descendants().children()),
    Case("many closest", lambda t: t.board.descendants().closest(".board")),
    Case("many select", lambda t: t.board.children().select(".board .web")),
    # --- selectors ---
    Case("select .web", lambda t: t.root.select(".web")),
    Case("select [size=7]", lambda t: t.root.select("[size=7]")),
    Case("select .board .card .web", lambda t: t.root.select(".board .card .web")),
    Case("select .web + .card", lambda t: t.root.select(".web + .card")),
    Case("select .web ~ .web", lambda t: t.root.select(".web ~ .web")),
    Case("select .none ~ .card", lambda t: t.root.select(".none ~ .card"), in_vain=True),
    Case("select :not(.web)", lambda t: t.root.select(":not(.web)")),
    Case("select :has(> .web)", lambda t: t.root.select(":has(> .web)")),
    Case("select .web:has(.web)", lambda t: t.root.select(".web:has(.web)")),
    Case("select .web:has(none)", lambda t: t.root.select(".web:has(none)"), in_vain=True),
    Case("select :scope > .board", lambda t: t.root.select(":scope > .board")),
    Case("select in part *", lambda t: t.part.select("*")),
    Case("select in part part > p5", lambda t: t.part.select("part > p5")),
    Case("select_one .web", lambda t: t.root.select_one(".web")),
    Case("matches .card", lambda t: t.card.matches(".card")),
    Case("matches .board .card", lambda t: t.card.matches(".board .card")),
    Case("matches :has(+ .card)", lambda t: t.card.matches(":has(+ .card)")),
    Case("closest .board", lambda t: t.card.closest(".board")),
    # --- new cells ---
    Case("new make", lambda t: make(into=Made.id), lambda t: forget(Made.id)),
    Case(
        "new add",
        lambda t: add(t.board, "new", into=Made.id),
        lambda t: Cell.from_id(Made.id).detach() >> forget(Made.id),
    ),
    Case(
        "new add with class and attributes",
        lambda t: add(t.board, "new", cls=["a", "b"], attributes={"x": 1, "y": 2}, into=Made.id),
        lambda t: Cell.from_id(Made.id).detach() >> forget(Made.id),
    ),
    Case("new add 100, one commit", lambda t: kv.atomic(_add_many(t)), _forget_many),
    Case("new add 100, 100 commits", _add_many, _forget_many),
    Case("new clone", lambda t: t.leaf.clone(into=Made.id), lambda t: forget(Made.id)),
    Case(
        "new clone with 10 inside",
        lambda t: t.part.clone(subtree=True, into=Made.id),
        lambda t: forget(Made.id),
    ),
    # --- places ---
    Case("place append leaf", lambda t: t.board.append(t.leaf), _back(lambda t: t.leaf)),
    Case("place append board", lambda t: t.part.append(t.board), _back(lambda t: t.board)),
    Case(
        "place reorder in 10",
        lambda t: t.part.prepend(t.leaf),
        _back(lambda t: t.leaf),
    ),
    Case(
        "place reorder in board",
        lambda t: t.board.prepend(t.board.last_child()),
        lambda t: t.board.append(t.board.first_child()),
    ),
    Case(
        "place append 10",
        lambda t: t.empty.append(t.part.children()),
        lambda t: t.part.append(t.empty.children()),
    ),
    Case("place detach leaf", lambda t: t.leaf.detach(), _back(lambda t: t.leaf)),
    Case("place detach board", lambda t: t.board.detach(), _back(lambda t: t.board)),
    # --- what a cell has ---
    Case(
        "set name", lambda t: t.card.set_name("new"), lambda t: t.card.set_name(t.run(t.card.name))
    ),
    Case(
        "set attribute",
        lambda t: t.leaf.set_attribute("x", 1),
        lambda t: t.leaf.remove_attribute("x"),
    ),
    Case(
        "set attributes",
        lambda t: t.leaf.set_attributes({"x": 1, "y": 2}),
        lambda t: t.leaf.set_attributes({}),
    ),
    Case("set add_class", lambda t: t.leaf.add_class("new"), lambda t: t.leaf.remove_class("new")),
    Case(
        "set add_class in board",
        lambda t: t.board.descendants().add_class("new"),
        lambda t: t.board.descendants().remove_class("new"),
    ),
]
