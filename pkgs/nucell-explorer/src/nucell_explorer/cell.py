"""One cell: what it is, what it holds, how it ran, and what is in it."""

from __future__ import annotations

import nu
import nustd.itertools as it
import nustd.kv as kv
from nucell.cell import Cell, Cells
from nucell.run import Runs
from nucell.store import ROOT, Store
from nustd import ui

from . import pages
from .hearing import Hearing
from .listing import Head, Listing, few, keep_right, newest
from .parts import Fact, Long, fact, fact_link, long
from .rows import CELL_COLUMNS, RUN_COLUMNS, Attribute, cell_row, columns, link
from .tree import DEEP, line_of


__all__ = ["Detail", "cell_view"]


#: How many words of a class are shown.
WORDS = 50


class Heading(ui.Row):
    """What the cell is called."""

    icon = ui.IconRef.slot(size="lg", tone="secondary")
    name = ui.HeadingRef.slot(level=1, size="xl")


class Class(ui.Column):
    """The words of its class. Each is a link to the cells that have it."""

    label = ui.TextRef.slot(value="Class", size="xs", tone="muted")
    words = ui.RowRef.slot(ui.LinkRef, gap=2, wrap=True)


class Facts(ui.Grid):
    """What it is, at a glance."""

    id = Fact.slot(gap=0)
    words = Class.slot(gap=0)
    spec = Fact.slot(gap=0)
    version = Fact.slot(gap=0)
    parent = Fact.slot(gap=0)


_TABLE = {"clickable_rows": True, "row_key": "id", "density": "compact", "variant": "default"}


class Attributes(Listing):
    """Its attributes."""

    table = ui.DataTableRef.slot(
        columns=columns(
            {"key": "name", "label": "Name", "cell": ui.LinkRef, "wrap": "nowrap"},
            {"key": "value", "label": "Value", "cell": ui.TextRef.slot(mono=True, size="sm")},
            {"key": "type", "label": "Type", "hide_below": 380},
        ),
        label="Attributes",
        **_TABLE,
    )
    empty = ui.TextRef.slot(value="No attributes", size="sm", tone="muted")


class RunsHead(Head):
    """With the way to all of them, where they can be filtered."""

    all = ui.LinkRef.slot(label="Open in Runs", variant="muted", arrow=True)


class RunsOf(Listing):
    """Its runs."""

    head = RunsHead.slot(gap=3)
    table = ui.DataTableRef.slot(
        columns=[column for column in RUN_COLUMNS if column["key"] not in ("cell", "spec")],
        label="Runs",
        **_TABLE,
    )
    empty = ui.TextRef.slot(value="It never ran", size="sm", tone="muted")


class Inside(Listing):
    """What is directly inside it."""

    table = ui.DataTableRef.slot(columns=CELL_COLUMNS, label="Children", **_TABLE)
    empty = ui.TextRef.slot(value="Nothing inside", size="sm", tone="muted")


class Detail(ui.Column):
    """One cell."""

    trail = ui.BreadcrumbRef.slot()
    heading = Heading.slot(gap=2)
    alone = ui.AlertRef.slot(variant="info", title="Not under root")
    facts = Facts.slot(gap=3, min_cell_width=170)
    attributes = Attributes.slot(gap=2)
    runs = RunsOf.slot(gap=2)
    inside = Inside.slot(gap=2)
    args = Long.slot(gap=2)


@nu.host
def _Trail(line: list) -> list:  # noqa: N802
    """The way down to a cell, as links, from the ``[id, name]`` of each."""
    crumbs = [{"label": name or id, "href": f"/cells?id={id}"} for id, name in line]
    if line[0][0] == ROOT:
        crumbs[0]["label"] = "/"
    return [{"label": "…"}, *crumbs[1:]] if len(line) > DEEP + 1 else crumbs


def _known(cell: Cell) -> nu.Nu:
    """All that is told of the cell itself, in one read."""
    named = nu.List(line_of(cell)).iter()
    trail = named.map(lambda id: nu.List.of(id, Cell.from_id(id).name.fallback("")))
    parent, spec = cell.parent(), cell.spec.fallback("")
    above = nu.If(parent.id == ROOT, "/", parent.name.fallback(parent.id.fallback("")))
    found = nu.Dict.of(
        id=cell.id,
        name=nu.If(cell.id == ROOT, "/", cell.name.fallback(cell.id)),
        icon=pages.icon(cell),
        trail=trail.to_list(),
        words=it.islice(nu.Iter(cell.cls), WORDS).to_list(),
        spec=link("/find", "q", spec),
        version=cell.version.fallback(""),
        parent=link("/cells", "id", parent.fallback(""), above),
        alone=nu.If(cell.top().id == ROOT, "", nu.If(cell.is_top(), _TOP, _IN_TOP)),
    )
    return kv.atomic(found)


_TOP = "This cell has no parent and is not root: it is a top of its own, and has no path."
_IN_TOP = "The top of its tree is not root, so it has no path."


def _draw(at: Detail, known: nu.Ref) -> nu.Nu:
    facts, words, icon = at.facts, nu.List(known["words"]), at.heading.icon
    trail = _Trail(known["trail"])

    def word(pair: nu.Ref) -> nu.Nu:
        return facts.words.words[pair[0]].set(link("/find", "q", pair[1])["href"], pair[1])

    return (
        nu.IfDo(
            nu.List(trail).len() == 1, at.trail.hide(), at.trail.set(trail) >> at.trail.display()
        )
        >> at.heading.name.set(known["name"])
        >> nu.IfDo(known["icon"] == "", icon.hide(), icon.set(known["icon"]) >> icon.display())
        >> fact(facts.id, "Id", known["id"])
        >> facts.words.words.truncate(words.len())
        >> nu.ForEachDo(nu.Enumerate(words), word)
        >> nu.IfDo(words.len() == 0, facts.words.hide(), facts.words.display())
        >> fact_link(facts.spec, "Spec", known["spec"])
        >> fact(facts.version, "Version", known["version"])
        >> fact_link(facts.parent, "Parent", known["parent"])
        >> nu.IfDo(
            known["alone"] == "",
            at.alone.hide(),
            at.alone.set_body(known["alone"]) >> at.alone.display(),
        )
    )


def cell_view(at: Detail, cell: Cell, history: ui.HistoryRef) -> nu.Nu:
    """Keep ``at`` showing ``cell``, one that is there. Never ends."""

    def facts(held: nu.Ref) -> nu.Nu:
        def drawn(known: nu.Ref) -> nu.Nu:
            return nu.IfDo(known != held, held.set(known) >> _draw(at, known))

        # A name above it may change as well, and that says nothing on the cell.
        change = nu.OnAny(cell.on_change(), cell.on_content_change(), pages.on_cells())
        return keep_right(change, nu.let(drawn, known=_known(cell)))

    def attributes(limit: nu.Ref) -> nu.Nu:
        def page(found: nu.Ref) -> nu.Nu:
            rows = nu.List(found["items"]).iter().map(lambda item: Attribute(item)).to_list()
            return nu.Dict.of(rows=rows, more=found["more"])

        return kv.atomic(nu.let(page, found=pages.attributes(cell, limit)))

    def inside(limit: nu.Ref) -> nu.Nu:
        def page(found: nu.Ref) -> nu.Nu:
            cells = Cells.of(nu.List(found["ids"]))
            rows = cells.map(lambda child: cell_row(child, child.name.fallback(child.id)))
            return nu.Dict.of(rows=rows.to_list(), more=found["more"])

        return kv.atomic(nu.let(page, found=pages.first(Store.cell_children, cell, limit)))

    args, ran = cell.args.fallback(""), Runs.on_by_state_change("going")

    def one_run(id: nu.Str) -> nu.Nu:
        return history.push(nu.Str("/runs/one?id=") + id)

    def one_cell(id: nu.Str) -> nu.Nu:
        return history.push(nu.Str("/cells?id=") + id)

    titles = (
        at.attributes.head.title.set("Attributes")
        >> at.args.head.title.set("Args")
        >> at.runs.head.title.set("Runs")
        >> at.runs.head.all.set_href(link("/runs", "cell", cell.id)["href"])
        >> at.inside.head.title.set("Children")
    )
    return titles >> nu.ParallelAsync(
        nu.let(facts, held=None),
        few(at.attributes, attributes, cell.on_change(), size=10),
        long(at.args, args, cell.on_content_change(), every=Hearing.every),
        newest(at.runs, nu.Dict.of(cell=cell.id), one_run, size=5),
        few(at.inside, inside, nu.OnAny(cell.on_children_change(), ran), size=10, pick=one_cell),
    )
