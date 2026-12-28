"""The demo store is one that nucell could have made."""

from __future__ import annotations

import pytest
from model import check_store
from run_model import check_indexes

import nu
import nustd.kv as kv
from nucell.run import Runs
from nucell.store import EXITS, GOING, Store
from nucell_explorer.demo import alive, fill


pytestmark = pytest.mark.timeout(120)


def test_it_has_all_that_there_is_to_look_at(cells):
    cells.run_sync(fill(200, 300))
    by = Store.indexes
    stored = nu.Dict.of(
        cells=Store.cells,
        cell_children=Store.cell_children,
        cell_content=Store.cell_content,
        indexes=by.cells,
    )
    check_store(cells.run_sync(kv.atomic(stored)))
    runs = kv.atomic(nu.Tuple.of(Store.runs, Store.run_content, by.runs))
    records, contents, indexes = cells.run_sync(runs)
    check_indexes(records, contents, indexes)
    assert len(records) == 300
    for state in (GOING, *EXITS):
        assert cells.run_sync(Runs.by_state(state).exists()), state
    for record in records.values():
        assert record["started_at"] <= record.get("ended_at", record["started_at"])


async def test_it_stays_busy(cells):
    await cells.run(fill(200, 20))
    going = nu.ReactOnce(Runs.on_by_state_change(GOING), nu.Noop())
    await cells.run(nu.Race(alive(), going))
