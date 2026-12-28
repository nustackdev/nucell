"""The ui program, in a tab that is no browser: what it shows, links, live, and what it reads."""

from __future__ import annotations

import asyncio

import pytest
from cell_model import Held, open_cells

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, make
from nucell.run import begin, end
from nucell.store import ROOT, Store
from nucell_explorer import explorer
from nucell_explorer.app import _read_only
from nucell_explorer.listing import PAGE
from nustd.ui import decode_query, encode_query

from .conftest import looking, until


pytestmark = pytest.mark.timeout(120)

BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)

TREE, CELL, RUNS = "page.cells.side.tree", "page.cells.right.cell", "page.runs.runs"


@pytest.fixture
def team(cells):
    """``/team`` with ``ideas`` and ``notes`` in it. ``ideas`` ran, and failed."""
    team = cells.made(add, ROOT, "team", cls=["board"], attributes={"size": 3, "icon": "lucide:x"})
    given = {"cls": ["web"], "spec": "x.ideas", "version": "2", "args": "args = {}"}
    ideas = cells.made(add, team, "ideas", **given)
    notes = cells.made(add, team, "notes")
    top = cells.made(begin, team)
    run = cells.made(begin, ideas, parent=top)
    cells.run_sync(end(run, "failed", error="Traceback\nValueError: no"))
    return {"team": team, "ideas": ideas, "notes": notes, "top": top, "run": run}


def shown(tab):
    """The tree, by parent: the labels of what is in it."""
    nodes = tab.at(TREE, "nodes") or []
    labels = {node["key"]: node["label"] for node in nodes}
    found = {}
    for node in nodes:
        found.setdefault(labels.get(node["parent"], ""), []).append(node["label"])
    return found


# --- cells ---


@BOTH
async def test_it_opens_on_the_root_with_its_children(cells, team):
    async with looking(cells.ctx) as tab:
        await until(tab, lambda: tab.rows(f"{CELL}.inside.table"))
        assert tab.history == ["/cells"]
        assert tab.rows(f"{CELL}.inside.table") == [team["team"]]
        assert shown(tab) == {"": ["/"], "/": ["team"], "team": ["…"]}
        assert tab.at(TREE, "selected") == ROOT


@BOTH
async def test_a_cell_shows_all_that_is_known_of_it(cells, team):
    async with looking(cells.ctx, f"/cells?id={team['ideas']}") as tab:
        await until(tab, lambda: tab.rows(f"{CELL}.runs.table"))
        await until(tab, lambda: tab.at(f"{CELL}.args.text"))
        assert tab.at("title") == "/team/ideas"
        assert tab.at(f"{CELL}.heading.name", "label") == "ideas"
        assert [crumb["label"] for crumb in tab.at(f"{CELL}.trail", "items")] == [
            "/",
            "team",
            "ideas",
        ]
        facts = f"{CELL}.facts"
        assert tab.at(f"{facts}.id.value") == team["ideas"]
        assert tab.at(f"{facts}.spec.link", "href") == "/find?q=x.ideas"
        assert tab.at(f"{facts}.version.value") == "2"
        assert tab.at(f"{facts}.parent.link", "href") == f"/cells?id={team['team']}"
        assert tab.at(f"{facts}.words.words.0", "label") == "web"
        assert tab.at(f"{CELL}.args.text") == "args = {}"
        assert tab.rows(f"{CELL}.runs.table") == [team["run"]]
        assert tab.sees(f"{CELL}.attributes.empty")
        assert not tab.sees(f"{CELL}.alone")
        # The tree is open down to it.
        await until(tab, lambda: tab.at(TREE, "selected") == team["ideas"])
        assert shown(tab)["team"] == ["ideas", "notes"]
        assert set(tab.at(TREE, "expanded")) == {ROOT, team["team"]}


async def test_a_top_that_is_not_root_says_so_and_has_a_place_in_the_tree(cells):
    top = cells.made(make, name="draft")
    inside = cells.made(add, top, "part")
    async with looking(cells.ctx, f"/cells?id={inside}") as tab:
        await until(tab, lambda: tab.sees(f"{CELL}.alone") and tab.at(f"{CELL}.alone", "body"))
        assert "top of its tree is not root" in tab.at(f"{CELL}.alone", "body")
        await until(tab, lambda: tab.at(TREE, "selected") == inside)
        assert shown(tab) == {"": ["/", "Other tops"], "Other tops": ["draft"], "draft": ["part"]}
        tab.go(f"/cells?id={top}")
        await until(tab, lambda: "a top of its own" in tab.at(f"{CELL}.alone", "body"))


async def test_the_tree_is_opened_a_level_at_a_time(cells, team):
    async with looking(cells.ctx) as tab:
        await until(tab, lambda: "team" in shown(tab))
        tab.fire(TREE, "toggle", key=team["team"], open=True)
        await until(tab, lambda: shown(tab)["team"] == ["ideas", "notes"])
        tab.fire(TREE, "select", key=team["notes"])
        await until(tab, lambda: tab.at(f"{CELL}.heading.name", "label") == "notes")
        assert tab.history[-1] == f"/cells?id={team['notes']}"


async def test_a_wide_level_has_more_and_a_cell_past_its_end_is_there_too(cells):
    n = nu.Str("n")
    cells.run_sync(kv.atomic(nu.ForRangeDo(0, 120, lambda i: add(ROOT, n + nu.str(i)))))
    last = cells.run_sync(Cell.from_path("/n119"))
    async with looking(cells.ctx, f"/cells?id={last}") as tab:
        await until(tab, lambda: tab.at(TREE, "selected") == last)
        level = shown(tab)["/"]
        assert (len(level), level[:3], level[-2:]) == (53, ["n119", "…", "n0"], ["n49", "More"])
        for _ in range(2):
            tab.fire(TREE, "select", key=f"more:{ROOT}")
        await until(tab, lambda: len(shown(tab)["/"]) == 120)
        assert shown(tab)["/"][-1] == "n119"
        assert tab.at(TREE, "selected") == last


async def test_an_id_that_is_none_says_so(cells):
    async with looking(cells.ctx, "/cells?id=nope") as tab:
        missing = "page.cells.right.missing"
        await until(tab, lambda: tab.sees(missing) and not tab.sees(CELL))
        tab.go("/runs/one?id=nope")
        await until(tab, lambda: tab.sees("page.run.missing") and not tab.sees("page.run.run"))
        tab.go("/nowhere")
        await until(tab, lambda: tab.sees("page.lost"))


# --- runs ---


@BOTH
async def test_the_filters_are_in_the_address(cells, team):
    async with looking(cells.ctx, "/runs") as tab:
        table = f"{RUNS}.table"
        await until(tab, lambda: tab.rows(table) == [team["run"], team["top"]])
        tab.fire("page.runs.filters.state", "change", value="failed")
        await until(tab, lambda: tab.rows(table) == [team["run"]])
        assert tab.history[-1] == "/runs?state=failed"
        tab.fire("page.runs.filters.state", "change", value="")
        tab.fire("page.runs.filters.cell", "change", value="/team")
        await until(tab, lambda: tab.rows(table) == [team["top"]])
        assert ui_query(tab) == {"cell": "/team"}
        for word in ("/nope", "/not//a path", "nope"):
            tab.fire("page.runs.filters.cell", "change", value=word)
            await until(tab, lambda: tab.sees(f"{RUNS}.empty"))
            tab.fire("page.runs.filters.drop", "click")
            await until(tab, lambda: len(tab.rows(table) or ()) == 2)
        tab.go("/runs?spec=x.ideas")
        await until(tab, lambda: tab.rows(table) == [team["run"]])
        assert tab.at("page.runs.filters.spec") == "x.ideas"
        tab.back()
        await until(tab, lambda: len(tab.rows(table)) == 2)


def ui_query(tab):
    return decode_query(tab.history[-1].partition("?")[2])


@BOTH
async def test_a_run_shows_all_that_is_known_of_it(cells, team):
    async with looking(cells.ctx, f"/runs/one?id={team['run']}") as tab:
        at = "page.run.run"
        await until(tab, lambda: tab.at(f"{at}.error.text"))
        await until(tab, lambda: tab.at(f"{at}.args.text"))
        assert tab.at(f"{at}.heading.name", "label") == "/team/ideas"
        assert tab.at(f"{at}.heading.state", "label") == "failed"
        assert tab.at(f"{at}.error.text") == "Traceback\nValueError: no"
        assert tab.at(f"{at}.facts.of.link", "href") == f"/cells?id={team['ideas']}"
        assert tab.at(f"{at}.facts.parent.link", "href") == f"/runs/one?id={team['top']}"
        assert [crumb["label"] for crumb in tab.at(f"{at}.trail", "items")] == [
            "Runs",
            "/team",
            team["run"],
        ]
        assert tab.sees(f"{at}.started.empty")
        tab.go(f"/runs/one?id={team['top']}")
        await until(tab, lambda: tab.rows(f"{at}.started.table") == [team["run"]])
        assert not tab.sees(f"{at}.error")


async def test_an_error_of_one_line_is_said_once(cells):
    run = cells.made(begin, ROOT)
    cells.run_sync(end(run, "failed", error="KeyError: 'x'"))
    async with looking(cells.ctx, f"/runs/one?id={run}") as tab:
        await until(tab, lambda: tab.at("page.run.run.why", "title") == "KeyError: 'x'")
        await until(tab, lambda: not tab.sees("page.run.run.error"))


async def test_a_long_text_is_cut_until_all_of_it_is_asked_for(cells):
    run, text = cells.made(begin, ROOT), "x" * 9000
    cells.run_sync(end(run, "failed", error=text))
    async with looking(cells.ctx, f"/runs/one?id={run}") as tab:
        at = "page.run.run.error"
        await until(tab, lambda: tab.at(f"{at}.text"))
        assert len(tab.at(f"{at}.text")) < 4100
        assert "5,000 characters left out" in tab.at(f"{at}.text")
        await until(tab, lambda: tab.sees(f"{at}.head.all"))
        assert tab.at(f"{at}.head.all", "label") == "Show all 9,000 characters"
        tab.fire(f"{at}.head.all", "click")
        await until(tab, lambda: tab.at(f"{at}.text") == text)


# --- live ---


@BOTH
async def test_what_is_shown_changes_in_place_and_new_runs_wait_to_be_asked_for(cells, team):
    async with looking(cells.ctx, "/runs") as tab:
        table, new = f"{RUNS}.table", "page.runs.filters.new"
        await until(tab, lambda: tab.rows(table) == [team["run"], team["top"]])
        states = lambda: [row["state"]["label"] for row in tab.at(table, "rows")]  # noqa: E731
        assert states() == ["failed", "going"]
        await cells.run(end(team["top"], "ok"))
        await until(tab, lambda: states() == ["failed", "ok"])
        assert not tab.sees(new)
        run = await made(cells, begin(ROOT, into=Held.id))
        await until(tab, lambda: tab.sees(new))
        assert tab.at(new, "label") == "1 new"
        assert tab.rows(table) == [team["run"], team["top"]]
        tab.fire(new, "click")
        await until(tab, lambda: tab.rows(table) == [run, team["top"], team["run"]])
        assert not tab.sees(new)


async def made(cells, term):
    await cells.run(term)
    return cells.held["id"]


@BOTH
async def test_a_change_of_a_cell_is_shown_as_it_happens(cells, team):
    async with looking(cells.ctx, f"/cells?id={team['team']}") as tab:
        await until(tab, lambda: tab.rows(f"{CELL}.inside.table"))
        cell = Cell.from_id(team["team"])
        await cells.run(cell.set_name("crew") >> cell.set_attribute("size", 4))
        await until(tab, lambda: tab.at(f"{CELL}.heading.name", "label") == "crew")
        await until(tab, lambda: tab.at(f"{CELL}.attributes.table", "rows")[1]["value"] == "4")
        await until(tab, lambda: "crew" in shown(tab)["/"])
        new = await made(cells, add(team["team"], "new", into=Held.id))
        await until(tab, lambda: new in tab.rows(f"{CELL}.inside.table"))
        tab.fire(TREE, "toggle", key=team["team"], open=True)
        await until(tab, lambda: shown(tab)["crew"] == ["ideas", "notes", "new"])
        await cells.run(Cell.from_id(new).detach())
        await until(tab, lambda: shown(tab)["crew"] == ["ideas", "notes"])


async def test_it_says_what_it_can_hear(cells):
    async with looking(cells.ctx) as tab:
        await until(tab, lambda: tab.at("page.bar.heard", "label"))
        assert tab.at("page.bar.heard", "label") == "Live in this process"
        assert "other processes" in tab.at("page.bar.heard.text")


async def test_nothing_is_drawn_again_while_nothing_changes(cells, team):
    async with looking(cells.ctx, f"/cells?id={team['ideas']}") as tab:
        await until(tab, lambda: tab.rows(f"{CELL}.runs.table"))
        await asyncio.sleep(1.5)
        before = tab.frames
        await cells.run(add(team["notes"], "far-away"))
        await asyncio.sleep(1.5)
        # The tree: ``notes`` has something in it now.
        assert tab.frames - before <= 1


# --- find ---


@BOTH
async def test_a_word_is_looked_up_everywhere(cells, team):
    async with looking(cells.ctx, "/find?q=x.ideas") as tab:
        await until(tab, lambda: tab.rows("page.find.spec.table") == [team["ideas"]])
        assert tab.sees("page.find.exact.runs")
        assert not tab.sees("page.find.exact.cell")
        assert not tab.sees("page.find.nothing")
        for word, part in (("ideas", "name"), ("web", "cls"), ("size", "attribute")):
            tab.fire("page.bar.box", "submit", value=word)
            await until(tab, lambda part=part: tab.rows(f"page.find.{part}.table"))
            assert tab.history[-1] == f"/find?q={word}"
        for word in (team["ideas"], "/team/ideas/"):
            tab.go("/find?" + encode_query(q=word))
            await until(tab, lambda: tab.sees("page.find.exact.cell"))
            assert tab.at("page.find.exact.cell", "title") == "/team/ideas"
        tab.go(f"/find?q={team['run']}")
        await until(tab, lambda: tab.sees("page.find.exact.run"))
        for word in ("nope", "/not//a path"):
            tab.fire("page.bar.box", "submit", value=word)
            await until(tab, lambda: tab.sees("page.find.nothing"))


async def test_an_id_or_a_path_in_the_box_leads_straight_there(cells, team):
    async with looking(cells.ctx, "/find") as tab:
        await until(tab, lambda: tab.rows("page.find.words.specs.table"))
        for word, uri in (
            ("/team/ideas", f"/cells?id={team['ideas']}"),
            (team["run"], f"/runs/one?id={team['run']}"),
            (team["notes"], f"/cells?id={team['notes']}"),
        ):
            tab.fire("page.bar.box", "submit", value=word)
            await until(tab, lambda uri=uri: tab.history[-1] == uri)


async def test_a_run_that_left_the_state_asked_for_is_told(cells, team):
    async with looking(cells.ctx, "/runs?state=going") as tab:
        table, new = f"{RUNS}.table", "page.runs.filters.new"
        await until(tab, lambda: tab.rows(table) == [team["top"]])
        await cells.run(end(team["top"], "ok"))
        await until(tab, lambda: tab.sees(new))
        assert tab.at(new, "label") == "1 ended"
        tab.fire(new, "click")
        await until(tab, lambda: tab.sees(f"{RUNS}.empty"))


async def test_with_no_word_it_shows_the_words_there_are(cells, team):
    async with looking(cells.ctx, "/find") as tab:
        await until(tab, lambda: tab.rows("page.find.words.specs.table"))
        assert tab.rows("page.find.words.classes.table") == ["board", "web"]
        assert tab.rows("page.find.words.attributes.table") == ["icon", "size"]
        assert tab.rows("page.find.words.specs.table") == ["x.ideas"]


# --- more ---


async def test_a_long_list_has_more(cells):
    cells.run_sync(kv.atomic(nu.ForRangeDo(0, 130, lambda _: begin(ROOT))))
    async with looking(cells.ctx, "/runs") as tab:
        table = f"{RUNS}.table"
        for size in (PAGE, 2 * PAGE, 130):
            await until(tab, lambda size=size: len(tab.rows(table) or ()) == size)
            assert len(set(tab.rows(table))) == size
            tab.fire(f"{RUNS}.foot.more", "click")
        await until(tab, lambda: not tab.sees(f"{RUNS}.foot"))
        # It is as long when one comes back to it.
        tab.fire(table, "row_click", key=tab.rows(table)[0])
        await until(tab, lambda: tab.sees("page.run.run") and not tab.sees(table))
        tab.back()
        await until(tab, lambda: tab.sees(table))
        await asyncio.sleep(0.3)
        assert len(tab.rows(table)) == 130


# --- how much is read ---


def fill(cells, size):
    """``/wide`` with ``size`` cells in it, each of the class ``web``, and as many runs of it."""
    wide = cells.made(add, ROOT, "wide")
    name = nu.Str("n")
    cells.run_sync(
        kv.atomic(nu.ForRangeDo(0, size, lambda i: add(wide, name + nu.str(i), cls=["web"])))
        >> kv.atomic(nu.ForRangeDo(0, size, lambda i: begin(wide, into=Held.id)))
        >> kv.atomic(nu.ForRangeDo(0, size, lambda i: make(cls=["top"])))
    )
    return wide


@pytest.fixture(scope="module")
def small_and_large(tmp_path_factory):
    """Two systems on sqlite, with 150 and with 1500 of everything."""
    small, large = (tmp_path_factory.mktemp(name) for name in ("small", "large"))
    with open_cells("sqlite", small) as few, open_cells("sqlite", large) as many:
        yield [(few, fill(few, 150)), (many, fill(many, 1500))]


VIEWS = {
    "cells": ("/cells?id={wide}", f"{CELL}.inside.table", 1700),
    "runs": ("/runs", f"{RUNS}.table", 3500),
    "runs of a cell": ("/runs?cell={wide}", f"{RUNS}.table", 3500),
    "find": ("/find?q=web", "page.find.cls.table", 1100),
    "words": ("/find", "page.find.words.classes.table", 100),
}


@pytest.mark.parametrize("view", VIEWS)
async def test_a_view_reads_the_same_in_a_large_system(small_and_large, view):
    """The keys it asks for or comes by until all is drawn. No clock, and no other tab."""
    uri, table, most = VIEWS[view]
    counts = []
    for cells, wide in small_and_large:
        cells.keys.clear()
        cells.scanned.clear()
        async with looking(cells.ctx, uri.format(wide=wide)) as tab:
            await until(tab, lambda tab=tab: tab.rows(table))
            if view == "cells":
                await until(tab, lambda tab=tab, wide=wide: tab.at(TREE, "selected") == wide)
            # What is drawn beside the table, but no second look, which is a second away.
            await asyncio.sleep(0.5)
        counts.append(len(cells.keys) + len(cells.scanned))
    small, large = counts
    assert small <= most
    assert large <= small * 1.1


# --- the store ---


def test_no_part_of_it_writes_to_a_store():
    assert not [
        ref for ref in nu.tree.writes(explorer()) if getattr(ref, "_root_shape", None) is Store
    ]


def test_a_term_that_writes_is_refused():
    with pytest.raises(TypeError, match="only reads"):
        _read_only(nu.IfDo(True, kv.atomic(Store.cells["x"].name.set("y"))))
