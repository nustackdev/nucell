"""A space for the tests of ``nuspace_std``, as the core has it."""

from __future__ import annotations

import pytest
from cell_model import open_cells
from run_model import Runs


@pytest.fixture
def cells(tmp_path):
    """An empty space, in memory."""
    with open_cells("memory", tmp_path) as cells:
        yield cells


@pytest.fixture
def runs(cells):
    """``cells``, to run some of them."""
    cells.held["log"] = []
    return Runs(cells)
