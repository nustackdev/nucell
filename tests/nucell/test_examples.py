"""The examples whose cells wait for another cell: they go on waiting while it is gone."""

from __future__ import annotations

import asyncio
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

from nucell.cell import Cell, add
from nucell.run import run
from nucell.store import ROOT


pytestmark = pytest.mark.timeout(30)

EXAMPLES = Path(__file__).parents[2] / "examples"


def example(path):
    """The module of an example, without running it."""
    spec = spec_from_file_location(Path(path).stem, EXAMPLES / path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("path", "waits", "attribute"),
    [("hello.py", "listener", "says"), ("many/many.py", "light", "lit")],
)
async def test_one_that_waits_goes_on_when_nothing_is_at_the_path(runs, path, waits, attribute):
    alice = Cell.from_id(runs.cells.made(add, ROOT, "alice"))
    bob = runs.does("bob", getattr(example(path), waits)("../alice"))
    with runs.meanwhile(run(Cell.from_id(bob))) as waiting:
        await asyncio.sleep(0.1)
        for name in ("away", "alice"):
            await runs.cells.run(alice.set_name(name))
            runs.cells.settle()
            await asyncio.sleep(0.05)
            assert not waiting.done()
        await runs.cells.run(alice.set_attribute(attribute, "hi"))
        await waiting
