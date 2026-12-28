"""The pages: what they give, against plain data, at their edges, and how much they read."""

from __future__ import annotations

import pytest
from cell_model import Held, open_cells, seeded
from run_model import begin_and_end

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, make
from nucell.run import begin, end
from nucell.store import EXITS, GOING, ROOT, Store
from nucell_explorer import pages


pytestmark = pytest.mark.timeout(120)

BOTH = pytest.mark.parametrize("cells", ["memory", "sqlite"], indirect=True)


def read(cells, term):
    return cells.run_sync(kv.atomic(term))


def paged(cells, asked, limit):
    """All runs that fit, page by page."""
    shown, after, sizes = [], {}, []
    while True:
        page = read(cells, pages.runs(asked, limit, after=after, shown=shown))
        shown, after = shown + page["ids"], page["after"]
        sizes.append(len(page["ids"]))
        if not page["more"]:
            return shown, sizes


# --- the first of a row ---


@BOTH
def test_the_first_children_are_in_order_and_say_when_there_are_more(cells):
    ids = [cells.made(add, ROOT, f"n{n}") for n in range(5)]
    for limit in (1, 4, 5, 6):
        page = read(cells, pages.first(Store.cell_children, ROOT, limit))
        assert page == {"ids": ids[:limit], "more": limit < 5}


@BOTH
def test_a_word_that_nothing_has_gives_none(cells):
    none = {"ids": [], "more": False}
    for word in ("nope", ""):
        assert read(cells, pages.first(Store.indexes.cells.by_class, word, 5)) == none
    assert read(cells, pages.first(Store.cell_children, ROOT, 5)) == none


@BOTH
def test_the_tops_are_without_the_root(cells):
    assert read(cells, pages.tops(1)) == {"ids": [], "more": False}
    made = sorted(cells.made(make) for _ in range(3))
    assert read(cells, pages.tops(3)) == {"ids": made, "more": False}
    assert read(cells, pages.tops(2)) == {"ids": made[:2], "more": True}


@BOTH
def test_attributes_come_with_their_values(cells):
    cell = cells.made(add, ROOT, "a", attributes={"b": 2, "a": "x", "c": True})
    page = read(cells, pages.attributes(Cell.from_id(cell), 2))
    assert page == {"items": [["a", "x"], ["b", 2]], "more": True}
    assert read(cells, pages.words(Store.indexes.cells.by_attribute, 2))["ids"] == ["a", "b"]


def test_many_levels_at_once(cells):
    team = cells.made(add, ROOT, "team")
    ideas = [cells.made(add, team, name) for name in "abc"]
    alone = cells.made(make)
    found = read(cells, pages.levels({ROOT: 5, team: 2, "tops": 5, "gone": 5}, "tops"))
    assert found == {
        ROOT: {"ids": [team], "more": False},
        team: {"ids": ideas[:2], "more": True},
        "tops": {"ids": [alone], "more": False},
        "gone": {"ids": [], "more": False},
    }


# --- runs ---


@BOTH
@pytest.mark.parametrize("seed", range(3))
@pytest.mark.parametrize("limit", [1, 3, 100])
def test_the_pages_of_runs_are_all_that_fit_the_newest_first(cells, seed, limit):
    past = begin_and_end(cells, seeded(seed), size=40)
    cell = past.records[next(iter(past.records))][0]
    state_at = {run: record[2] for run, record in past.records.items()}
    spec_at = {run: content["spec"] for run, content in past.contents().items()}
    for state in ("", GOING, *EXITS):
        for spec in ("", "running.say", "running.nope"):
            for of in ("", cell):
                asked = {"state": state, "spec": spec, "cell": of}
                shown, sizes = paged(cells, asked, limit)
                fits = {
                    run
                    for run, record in past.records.items()
                    if (not state or state_at[run] == state)
                    and (not spec or spec_at.get(run) == spec)
                    and (not of or record[0] == of)
                }
                assert set(shown) == fits, asked
                assert len(shown) == len(fits), asked
                assert all(size == limit for size in sizes[:-1]), asked
                began = [run for run in past.records if run in fits]
                if of or (spec and state in ("", "ok")) or state == GOING:
                    assert shown == began[::-1], asked
                elif state:
                    assert shown == [run for run in past.ended if run in fits][::-1], asked


@BOTH
def test_all_runs_are_in_the_order_things_happened(cells):
    a, b, c, d = (cells.made(begin, ROOT) for _ in range(4))
    cells.run_sync(end(c, "failed"))
    cells.run_sync(end(a, "ok"))
    e = cells.made(begin, ROOT)
    assert paged(cells, {}, 2)[0] == [e, a, c, d, b]


@BOTH
def test_the_runs_one_started(cells):
    top = cells.made(begin, ROOT)
    started = [cells.made(begin, ROOT, parent=top) for _ in range(5)]
    assert paged(cells, {"parent": top}, 2)[0] == started[::-1]
    assert paged(cells, {"parent": started[0]}, 2) == ([], [0])


@BOTH
def test_a_page_goes_on_after_a_run_that_left_the_list(cells):
    """The last one shown ends, so it is no longer among those that are going."""
    runs = [cells.made(begin, ROOT) for _ in range(6)]
    asked = {"state": GOING}
    page = read(cells, pages.runs(asked, 2, after={}, shown=[]))
    assert page["ids"] == [runs[5], runs[4]]
    cells.run_sync(end(runs[4], "ok"))
    newer = cells.made(begin, ROOT)
    more = pages.runs(asked, 2, after=page["after"], shown=page["ids"])
    assert read(cells, more)["ids"] == [runs[3], runs[2]]
    assert newer not in read(cells, more)["ids"]


@BOTH
def test_a_run_is_never_on_two_pages(cells):
    """One that was shown while it was going ends, so it is among those that ended now."""
    runs = [cells.made(begin, ROOT) for _ in range(4)]
    page = read(cells, pages.runs({}, 2, after={}, shown=[]))
    cells.run_sync(end(runs[3], "ok") >> end(runs[0], "ok"))
    more = read(cells, pages.runs({}, 5, after=page["after"], shown=page["ids"]))
    assert more["ids"] == [runs[1]]
    # The one that ended meanwhile is new, not old.
    assert read(cells, pages.newer({}, more["after"], page["ids"] + more["ids"])) == 1


@BOTH
def test_newer_counts_what_came_since(cells):
    a = cells.made(begin, ROOT)
    page = read(cells, pages.runs({}, 5, after={}, shown=[]))
    assert read(cells, pages.newer({}, page["after"], page["ids"])) == 0
    cells.run_sync(end(a, "ok"))
    assert read(cells, pages.newer({}, page["after"], page["ids"])) == 0, "it is shown"
    b = cells.made(begin, ROOT)
    assert read(cells, pages.newer({}, page["after"], page["ids"])) == 1
    assert read(cells, pages.newer({"state": "failed"}, {}, [])) == 0
    cells.run_sync(end(b, "failed"))
    assert read(cells, pages.newer({"state": "failed"}, {}, [])) == 1


def test_a_page_looks_at_so_many_runs_and_no_more(cells, monkeypatch):
    monkeypatch.setattr(pages, "LOOK", 10)
    rare = cells.made(add, ROOT, "rare", spec="x.rare", version="1")
    first = cells.made(begin, rare)
    cells.run_sync(end(first, "failed"))
    for _ in range(25):
        cells.run_sync(end(cells.made(begin, ROOT), "failed"))
    asked = {"state": "failed", "spec": "x.rare"}
    page = read(cells, pages.runs(asked, 5, after={}, shown=[]))
    assert (page["ids"], page["more"], page["looked"]) == ([], True, 10)
    assert paged(cells, asked, 5) == ([first], [0, 0, 1])


# --- how much is read ---


def fill(cells, size):
    """``size`` children of root, tops, words and runs. One run is above all others."""

    def cell(n):
        name = nu.Str("n") + nu.str(n)
        added = add(ROOT, name, cls=nu.List.of("web", name), spec="x.spec", version="1")
        return added >> make(cls=["top"])

    cells.run_sync(kv.atomic(nu.ForRangeDo(0, size, cell)))
    cells.top = cells.made(begin, ROOT)

    def run(n):
        exit = nu.If(nu.Int(n) % 2 == 0, "ok", "failed")
        begun = begin(Cell.from_path("/n1"), parent=cells.top, into=Held.id)
        return begun >> nu.IfDo(nu.Int(n) % 3 != 0, end(Held.id, exit))

    cells.run_sync(kv.atomic(nu.ForRangeDo(0, size, run)))
    return cells


@pytest.fixture(scope="module")
def small_and_large(tmp_path_factory):
    """Two systems on sqlite, with 200 and with 1200 of everything."""
    small, large = (tmp_path_factory.mktemp(name) for name in ("small", "large"))
    with open_cells("sqlite", small) as few, open_cells("sqlite", large) as many:
        yield fill(few, 200), fill(many, 1200)


def keys_read(cells, term):
    """How many keys a term asked for or came by. Told by the codec of the store."""
    program = nu.compile(kv.atomic(term))
    cells.keys.clear()
    cells.scanned.clear()
    nu.eval(program, cells.ctx)
    return len(cells.keys) + len(cells.scanned)


BY = Store.indexes.cells
READS = {
    "children": lambda cells: pages.first(Store.cell_children, ROOT, 10),
    "class": lambda cells: pages.first(BY.by_class, "web", 10),
    "spec": lambda cells: pages.first(BY.by_spec, "x.spec", 10),
    "tops": lambda cells: pages.tops(10),
    "words": lambda cells: pages.words(BY.by_class, 10),
    "levels": lambda cells: pages.levels({ROOT: 10, "tops": 10}, "tops"),
    "all runs": lambda cells: pages.runs({}, 10, after={}, shown=[]),
    "failed runs": lambda cells: pages.runs({"state": "failed"}, 10, after={}, shown=[]),
    "runs of a cell": lambda cells: pages.runs(
        nu.Dict.of(cell=Cell.from_path("/n1")), 10, after={}, shown=[]
    ),
    "runs of a spec": lambda cells: pages.runs({"spec": "x.spec"}, 10, after={}, shown=[]),
    "runs one started": lambda cells: pages.runs({"parent": cells.top}, 10, after={}, shown=[]),
    "newer runs": lambda cells: pages.newer({}, {}, []),
}


@pytest.mark.parametrize("name", READS)
def test_a_page_reads_the_same_in_a_large_system(small_and_large, name):
    small, large = (keys_read(cells, READS[name](cells)) for cells in small_and_large)
    assert 0 < small <= 600
    assert large <= small * 1.1
