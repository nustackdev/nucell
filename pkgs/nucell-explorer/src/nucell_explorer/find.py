"""Find cells and runs by a word: an id, a path, a name, a class, an attribute, a Spec."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nucell.cell import Cell, Cells
from nucell.run import Run, Runs
from nucell.store import Store
from nustd import ui

from . import pages
from .listing import Listing, few
from .parts import follow
from .rows import CELL_COLUMNS, called, cell_row, columns, link, title


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["FindPage", "find_view"]


class Found(Listing):
    """The cells that one index has for the word."""

    table = ui.DataTableRef.slot(
        columns=[{**CELL_COLUMNS[0], "label": "Cell"}, *CELL_COLUMNS[1:]],
        label="Cells",
        clickable_rows=True,
        row_key="id",
        density="compact",
        variant="default",
    )


def _word(label: str) -> list[dict]:
    return columns({"key": "word", "label": label, "cell": ui.LinkRef})


class Words(Listing):
    """The words of one index."""

    table = ui.DataTableRef.slot(
        columns=_word("Class"),
        row_key="id",
        density="compact",
        variant="default",
    )
    empty = ui.TextRef.slot(value="None yet", size="sm", tone="muted")


class AllWords(ui.Row):
    """What there is to find by, while nothing is looked for."""

    classes = Words.slot(gap=2)
    attributes = Words.slot(gap=2)
    specs = Words.slot(gap=2)


class Exact(ui.Column):
    """What the word names by itself."""

    cell = ui.PageLinkRef.slot(icon="box", description="The cell with this id or path")
    run = ui.PageLinkRef.slot(icon="circle-play", description="The run with this id")
    runs = ui.PageLinkRef.slot(icon="circle-play", description="All runs that began with this Spec")


class FindPage(ui.Column):
    """What was found, by how it was found."""

    title = ui.HeadingRef.slot(level=1, size="xl")
    nothing = ui.EmptyStateRef.slot(
        label="Nothing found",
        description="A word is found whole, as it is written: an id, a path, a name, "
        "a word of a class, the name of an attribute, or a Spec.",
        icon="search-x",
    )
    exact = Exact.slot(gap=1)
    name = Found.slot(gap=2)
    cls = Found.slot(gap=2)
    attribute = Found.slot(gap=2)
    spec = Found.slot(gap=2)
    words = AllWords.slot(gap=6, align="start")


#: The parts of the page that are lists, with their title, the index they read, and its watch.
_BY = (
    ("name", "By name", "by_name", Cells.by_name, Cells.on_by_name_change),
    ("cls", "By class", "by_class", Cells.by_class, Cells.on_by_class_change),
    ("attribute", "By attribute", "by_attribute", Cells.by_attribute, Cells.on_by_attribute_change),
    ("spec", "By Spec", "by_spec", Cells.by_spec, Cells.on_by_spec_change),
)


def _found(by: nu.DictRef, word: nu.Str) -> Callable[[nu.Ref], nu.Nu]:
    def read(limit: nu.Ref) -> nu.Nu:
        def page(found: nu.Ref) -> nu.Nu:
            cells = Cells.of(nu.List(found["ids"]))
            rows = cells.map(lambda cell: cell_row(cell, title(cell)))
            return nu.Dict.of(rows=rows.to_list(), more=found["more"])

        return kv.atomic(nu.let(page, found=pages.first(by, word, limit)))

    return read


def _words(by: nu.DictRef) -> Callable[[nu.Ref], nu.Nu]:
    def read(limit: nu.Ref) -> nu.Nu:
        def page(found: nu.Ref) -> nu.Nu:
            one = (
                nu.List(found["ids"])
                .iter()
                .map(lambda word: nu.Dict.of(id=word, word=link("/find", "q", word)))
            )
            return nu.Dict.of(rows=one.to_list(), more=found["more"])

        return kv.atomic(nu.let(page, found=pages.words(by, limit)))

    return read


def _look_up(at: FindPage, word: nu.Str, history: ui.HistoryRef) -> nu.Nu:
    """Show all that the word finds. Never ends."""
    by = Store.indexes.cells
    cell = called(word)
    run, ran = Run.from_id(word), Runs.by_spec(word)

    def exact(cell: nu.Ref) -> nu.Nu:
        cell = Cell.from_id(cell)
        known = nu.Or(cell.exists(), run.exists(), ran.exists())
        any_of = [find(word).exists() for _, _, _, find, _ in _BY]
        return (
            nu.IfDo(
                cell.exists(),
                at.exact.cell.set(href=link("/cells", "id", cell.id)["href"], title=title(cell))
                >> at.exact.cell.display(),
                at.exact.cell.hide(),
            )
            >> nu.IfDo(
                run.exists(),
                at.exact.run.set(
                    href=link("/runs/one", "id", word)["href"],
                    title=title(run.cell).fallback(word),
                    meta=run.state,
                )
                >> at.exact.run.display(),
                at.exact.run.hide(),
            )
            >> nu.IfDo(
                ran.exists(),
                at.exact.runs.set(href=link("/runs", "spec", word)["href"], title=word)
                >> at.exact.runs.display(),
                at.exact.runs.hide(),
            )
            >> nu.IfDo(known, at.exact.display(), at.exact.hide())
            >> nu.IfDo(nu.Or(known, *any_of), at.nothing.hide(), at.nothing.display())
        )

    lists = [
        few(
            getattr(at, part),
            _found(getattr(by, index), word),
            on(word),
            size=20,
            whole=True,
            pick=lambda id: history.push(nu.Str("/cells?id=") + id),
        )
        for part, _, index, _, on in _BY
    ]
    return (
        at.title.set(word)
        >> at.words.hide()
        >> kv.atomic_steps(nu.let(exact, cell=nu.Fallback(cell, "")))
        >> nu.ParallelAsync(*lists)
    )


def _all_words(at: FindPage) -> nu.Nu:
    """Show the words there are. Never ends."""
    by, words = Store.indexes.cells, at.words
    lists = (
        ("Class", words.classes, by.by_class),
        ("Attribute", words.attributes, by.by_attribute),
        ("Spec", words.specs, by.by_spec),
    )
    titles = at.title.set("What there is to find by")
    for name, part, _ in lists:
        titles = titles >> part.head.hide() >> part.table.set_columns(_word(name))
    for part in (at.nothing, at.exact, at.name, at.cls, at.attribute, at.spec):
        titles = titles >> part.hide()
    return (
        titles
        >> at.words.display()
        >> nu.ParallelAsync(
            *(
                few(part, _words(index), index.on_children_change(), size=20)
                for _, part, index in lists
            )
        )
    )


def find_view(at: FindPage, history: ui.HistoryRef, box: ui.InputRef, again: nu.Nu) -> nu.Nu:
    """Keep ``at`` showing what the word in the address finds. Never ends."""

    def looked(query: nu.Dict) -> nu.Nu:
        def look(word: nu.Ref) -> nu.Nu:
            word = nu.Str(word)
            return box.set(word) >> nu.IfDo(word == "", _all_words(at), _look_up(at, word, history))

        return nu.let(look, word=nu.Str(query.get_item("q", "")).strip())

    titles = nu.Noop()
    for part, name, *_ in _BY:
        titles = titles >> getattr(at, part).head.title.set(name)
    return titles >> follow(history, "/find", again, looked)
