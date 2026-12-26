"""State: a cell keeps a value between its runs, and another cell watches it live.

``alice`` counts one further each time it runs. ``bob`` runs once, all the
while, and prints the count whenever it changes.

    .venv/bin/python examples/state.py
"""

from __future__ import annotations

import nu
import nustd.kv as kv
from nuspace.cell import Cell, add
from nuspace.run import Here, run
from nuspace.spec import Spec
from nuspace.store import ROOT, Space, init_space
from nuspace_std.state import State, state


alice, bob, me = Cell.from_path("/alice"), Cell.from_path("/bob"), Cell.from_id(Here.cell)


class Counter(nu.Shape):
    """What a counter keeps. An ordinary shape."""

    value = kv.IntRef.slot()


# --- two Specs ---


def counter() -> nu.Nu:
    """Count one further than the last run did."""
    count = state(Counter).value
    return kv.atomic(count.set(count.fallback(0) + 1))


def watcher(of: nu.StrArg) -> nu.Nu:
    """Print the count of another cell, now and on every change."""
    other = me.at(of)
    count = state(Counter, other).value
    line = nu.print(me.name, "sees", other.name, "at", count.fallback(0))
    return kv.atomic_steps(nu.Reconcile(count.on_change(), line))


SPECS = tuple(Spec(body.__name__, "0.1.0", body) for body in (counter, watcher))


# --- alice runs three times while bob watches ---

three_times = nu.ForRangeDo(0, 3, lambda _: nu.Delay(0.2) >> run(alice)) >> nu.Delay(0.2)

program = (
    init_space()
    >> add(ROOT, "alice", spec="state.counter", version="0.1.0")
    >> add(ROOT, "bob", spec="state.watcher", version="0.1.0", args='args = {"of": "../alice"}')
    >> nu.Race(three_times, run(bob))
    >> nu.print("alice keeps", kv.atomic(state(Counter, alice).extract()))
)

if __name__ == "__main__":
    stores = kv.memory_navigator(tags=(Space,)), kv.memory_navigator(tags=(State,))
    nu.run_in_loop(nu.With(*stores, body=program))
