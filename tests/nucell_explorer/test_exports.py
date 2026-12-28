"""What ``nucell_explorer`` gives, and who may import whom."""

from __future__ import annotations

import ast
from pathlib import Path

import nucell
import nucell_explorer


HERE = Path(nucell_explorer.__file__).parent

#: What nucell exports, by where it is from.
PUBLIC = {"cell", "combiners", "errors", "run", "spec", "store"}


def imported(path):
    """The modules that the one at ``path`` imports from, without those beside it."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and not node.level:
            names.add(node.module)
    return names


def test_it_gives_the_program_and_nothing_else():
    assert nucell_explorer.__all__ == ["explorer"]
    assert callable(nucell_explorer.explorer)


def test_it_uses_only_what_nucell_exports():
    for path in HERE.glob("*.py"):
        ours = {name for name in imported(path) if name.split(".")[0] == "nucell"}
        assert ours <= {f"nucell.{area}" for area in PUBLIC}, path


def test_nucell_does_not_know_it():
    for path in Path(nucell.__file__).parent.rglob("*.py"):
        assert not [name for name in imported(path) if name.startswith("nucell_explorer")], path


def test_only_one_module_reads_the_rows_by_hand():
    """The others name rows only to say which ones a page is of."""
    for path in HERE.glob("*.py"):
        text = path.read_text()
        if path.name not in ("pages.py", "demo.py"):
            assert "Store.cells[" not in text, path
            assert "Store.runs[" not in text, path
            assert ".keys(" not in text, path
