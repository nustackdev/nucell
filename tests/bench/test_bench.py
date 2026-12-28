"""The benchmarks run, on a tiny tree, and each case leaves the tree as it was."""

from __future__ import annotations

import pytest
from model import LISTED, used

import nu
import nustd.kv as kv
from nu.lang import is_null
from nucell.store import Store

from .cases import CASES
from .tree import open_tree


STORED = nu.compile(
    kv.atomic(
        nu.List.of(
            nu.Dict.of(cells=Store.cells, content=Store.cell_content, indexes=Store.indexes),
            Store.cell_children,
        )
    )
)


@pytest.fixture(scope="module")
def trees():
    with open_tree("memory", "wide", 200) as wide, open_tree("memory", "deep", 200) as deep:
        yield {"wide": wide, "deep": deep}


@pytest.fixture(params=["wide", "deep"])
def tree(trees, request):
    return trees[request.param]


@pytest.mark.parametrize("case", CASES, ids=[case.name for case in CASES])
def test_a_case_runs_and_leaves_the_tree_as_it_was(tree, case):
    def stored():
        rest, children = nu.eval(STORED, tree.ctx)[0]
        cells = rest["indexes"]["cells"]
        # A word that a case used for the first time leaves an empty row.
        cells |= {by: used(cells[by]) for by in LISTED}
        return rest, {id: list(row["ids"]) for id, row in children.items()}

    before = stored()
    term = case.term(tree)
    if case.undo is None:
        tree.run(term.to_list() if isinstance(term, nu.Iterator) else term)
    else:
        undo = nu.compile(case.undo(tree))
        tree.run(term)
        # Every change does change something, or it would measure nothing.
        # In a board of one line there is nothing to reorder.
        alone = tree.run(tree.board.children().count()) == 1
        assert stored() != before or (case.name == "place reorder in board" and alone)
        nu.eval(undo, tree.ctx)
    assert stored() == before


READS = [case for case in CASES if case.undo is None]


@pytest.mark.parametrize("case", READS, ids=[case.name for case in READS])
def test_a_case_finds_something_on_one_of_the_trees(trees, case):
    def found(tree):
        term = case.term(tree)
        value = tree.run(term.to_list() if isinstance(term, nu.Iterator) else term)
        return bool(value) and not is_null(value)

    assert any(map(found, trees.values())) is not case.in_vain
