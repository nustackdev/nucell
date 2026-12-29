"""The whole explorer: the bar on top, the address, and what is shown when there is no store."""

from __future__ import annotations

import nu
import nustd.kv as kv
from nucell.cell import Cell, Cells
from nucell.run import Run
from nucell.store import FORMAT, ROOT
from nustd import ui
from nustd.kv.refs.base import PrimitiveRef, ViewRef

from . import pages
from .cell import Detail, cell_view
from .find import FindPage, find_view
from .hearing import OFTEN, RARELY, Hearing, Hears
from .listing import PAGE
from .parts import follow
from .rows import called, title
from .runs import Kept, OneRun, RunsPage, run_view, runs_view
from .tree import Tree, line_of, reveal, tree_view


__all__ = ["App", "explorer"]


class Nav(ui.NavList):
    """The views."""

    cells = ui.NavLinkRef.slot(label="Cells", href="/cells", icon="network")
    runs = ui.NavLinkRef.slot(label="Runs", href="/runs", icon="circle-play")
    find = ui.NavLinkRef.slot(label="Find", href="/find", icon="tags")


class Heard(ui.Popover):
    """What it can hear, in a word, and in full when asked."""

    text = ui.TextRef.slot(size="sm", tone="secondary")


class Bar(ui.Row):
    """What is always there."""

    nav = Nav.slot(variant="horizontal", label="Views")
    box = ui.InputRef.slot(
        type="search", placeholder="A whole id, path, name, class, attribute or Spec"
    )
    heard = Heard.slot(size="md", icon="radio", width=320)
    again = ui.ButtonRef.slot(label="Refresh", icon="refresh-cw", variant="secondary")


class Side(ui.Column):
    """The tree, with a place of its own to scroll in."""

    tree = ui.TreeRef.slot(label="Cells")


class Right(ui.Column):
    """The cell of the address."""

    cell = Detail.slot(gap=5)
    missing = ui.EmptyStateRef.slot(
        label="No such cell",
        description="The store has none with this id.",
        icon="search-x",
        action="Go to the root",
        action_href="/cells",
    )


class CellsPage(ui.Row):
    """Side by side. In a narrow window the tree is above, and takes less than half of it."""

    side = Side.slot(scroll="y", min_height="100%", max_height="30vh", padding=1)
    right = Right.slot(scroll="y", height="100%", padding=1)


class RunPage(ui.Column):
    """The run of the address."""

    run = OneRun.slot(gap=5)
    missing = ui.EmptyStateRef.slot(
        label="No such run",
        description="The store has none with this id.",
        icon="search-x",
        action="All runs",
        action_href="/runs",
    )


class Page(ui.Container):
    """The frame of everything."""

    bar = Bar.slot(gap=3, wrap=True, grow={"box": 1})
    wrong = ui.EmptyStateRef.slot(icon="database")
    cells = CellsPage.slot(
        height="82vh",
        gap=6,
        align="stretch",
        stack_below=820,
        basis={"side": 300},
        grow={"right": 1},
    )
    runs = RunsPage.slot(gap=4, height="82vh")
    run = RunPage.slot()
    find = FindPage.slot(gap=6)
    lost = ui.EmptyStateRef.slot(
        label="No such page", icon="map-pin-off", action="Go to the cells", action_href="/cells"
    )


class App(nu.Shape):
    """What the explorer draws in a tab."""

    title = ui.TitleRef.slot(default="nucell explorer")
    history = ui.HistoryRef.slot()
    page = Page.slot(max_width="dashboard", gap=4)


# --- what it hears ---

_HEARD = {
    "all": (
        "Live",
        "Changes show as they happen, from any process.",
    ),
    "process": (
        "Live in this process",
        "Changes that this process makes show as they happen. What other processes change is not "
        f"heard over this store, so what is shown is read again every {OFTEN:.0f} seconds.",
    ),
    "nothing": (
        f"Refreshes every {OFTEN:.0f} s",
        "This store doesn't tell other processes what changes, so what is shown is read again "
        f"every {OFTEN:.0f} seconds. Over a store with Redis, changes show as they happen: start "
        "the explorer with --redis.",
    ),
}


def _say_heard(heard: Heard) -> nu.Nu:
    said = {
        what: heard.set_label(word) >> heard.text.set(text) for what, (word, text) in _HEARD.items()
    }
    return nu.SwitchDo(Hearing.what, said)


# --- the views ---

page, history, again = App.page, App.history, App.page.bar.again.on_click()


def _cells() -> nu.Nu:
    """The tree, and the cell of the address, root when it names none."""
    right = page.cells.right

    def shown(query: nu.Dict) -> nu.Nu:
        cell = Cell.from_id(query.get_item("id", ROOT))
        there = (
            right.missing.hide()
            >> right.cell.display()
            >> App.title.set(kv.atomic(title(cell)))
            >> reveal(page.cells.side.tree, kv.atomic(line_of(cell)))
            >> cell_view(right.cell, cell, history)
        )
        return nu.IfDo(cell.exists(), there, right.cell.hide() >> right.missing.display())

    one = follow(history, "/cells", again, shown)
    return nu.ParallelAsync(one, tree_view(page.cells.side.tree, history, again))


def _run() -> nu.Nu:
    """The run of the address."""

    def shown(query: nu.Dict) -> nu.Nu:
        run = Run.from_id(query.get_item("id", ""))
        there = (
            page.run.missing.hide()
            >> page.run.run.display()
            >> App.title.set(nu.Str("Run of ") + kv.atomic(title(run.cell).fallback("")))
            >> run_view(page.run.run, run, history)
        )
        return nu.IfDo(run.exists(), there, page.run.run.hide() >> page.run.missing.display())

    return follow(history, "/runs/one", again, shown)


def _box() -> nu.Nu:
    """The box in the bar finds, from any page."""

    def go(ev: nu.Ref) -> nu.Nu:
        word = nu.Str(ev["value"]).strip()

        def to(cell: nu.Ref) -> nu.Nu:
            """Straight to what an id or a path names, unless it is the name of a cell too."""
            one = nu.And(nu.Str(cell) != "", Cells.by_name(word).exists().not_())
            run = nu.Str("/runs/one?id=") + word
            other = nu.IfDo(
                Run.from_id(word).exists(), history.push(run), history.push(_find(word))
            )
            return nu.IfDo(one, history.push(nu.Str("/cells?id=") + nu.Str(cell)), other)

        return nu.IfDo(word != "", nu.let(to, cell=called(word).fallback("")))

    return nu.ReactEvery(page.bar.box.on_submit(), go)


@nu.host
def _find(word: str) -> str:
    return "/find?" + ui.encode_query(q=word)


def _views() -> nu.Nu:
    # A word that was looked for would read as a filter elsewhere.
    clean = page.bar.box.set("")
    views = ui.route(
        history,
        {
            "/": history.replace("/cells"),
            "/cells": page.cells.showing(clean >> _cells(), keep=True),
            "/runs": page.runs.showing(
                clean >> App.title.set("Runs") >> runs_view(page.runs, history, again), keep=True
            ),
            "/runs/one": page.run.showing(clean >> _run()),
            "/find": page.find.showing(
                App.title.set("Find") >> find_view(page.find, history, page.bar.box, again)
            ),
        },
        fallback=page.lost.showing(),
    )
    ready = _say_heard(page.bar.heard) >> nu.ParallelAsync(views, _box())
    hearing = nu.let(
        lambda what: nu.let(Hearing, ready, what=what, every=nu.If(what == "all", RARELY, OFTEN)),
        what=Hears(),
    )
    kept = nu.let(Kept, hearing, query={}, size=PAGE)
    return nu.let(Tree, kept, limits={ROOT: 50}, line=[ROOT], nodes=None)


def _wrong(found: nu.Ref) -> nu.Nu:
    """Say that there is nothing to show here."""
    other = nu.Str("This store has format ") + nu.str(found)
    return page.wrong.set(
        nu.If(found == 0, "No nucell store here", "A store of another format"),
        nu.If(
            found == 0,
            "This store has nothing of nucell in it, or was not made ready yet.",
            other + f", and this explorer reads format {FORMAT}.",
        ),
    )


def explorer() -> nu.Nu:
    """The program of a tab: everything there is to see of the store that ``Store`` is bound to.

    Give it to :func:`nustd.ui.serve`, inside what binds the store. So it can stand beside
    anything else that runs on that store::

        nu.With(
            kv.sqlite_navigator_redis("system.db", tags=(Store,)),
            body=init_store() >> nu.ParallelAsync(ui.serve(explorer()), run_all(...)),
        )

    It never writes to the store. In a store that is not made ready, or that has another
    format, it says so and looks again when asked.

    Raises:
        TypeError: It would write. Never, unless somebody changed the explorer.
    """

    def checked(found: nu.Ref) -> nu.Nu:
        ready = nu.WaitUntil(again, pages.format_of() == FORMAT, every=OFTEN)
        wrong = _wrong(found) >> ready >> page.wrong.erase()
        return nu.IfDo(found != FORMAT, wrong) >> _views()

    look = nu.let(checked, found=pages.format_of())
    return _read_only(kv.atomic_steps(ui.boot(App.title, history, page.bar) >> look))


def _read_only(program: nu.Nu) -> nu.Nu:
    """``program``, refused when any part of it would write to a kv store, whichever it is."""
    for ref in nu.tree.writes(program):
        if isinstance(ref, (ViewRef, PrimitiveRef)):
            msg = f"the explorer only reads, and this would write {ref!r}"
            raise TypeError(msg)
    return program
