"""Runs: every run of a cell is written down, with what it started and how it ended.

``/report`` runs ``/report/fetch`` twice and ``/report/send``, which fails.
Afterwards the tree of runs is printed.

    .venv/bin/python examples/runs.py
"""

from __future__ import annotations

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.run import Here, Run, Runs, run
from nucell.spec import Spec
from nucell.store import Store, init_store


root, report, me = Cell.from_path("/"), Cell.from_path("/report"), Cell.from_id(Here.cell)


# --- the Specs ---


def everything() -> nu.Nu:
    """Fetch twice, then send, and go on when that fails."""
    fetch, send = run(me / "fetch"), run(me / "send")
    return fetch >> fetch >> nu.TryCatch(send, catch=lambda error: nu.print("not sent:", error))


def fetch() -> nu.Nu:
    return nu.print("fetching, as the run", Here.run)


def send(to: nu.StrArg) -> nu.Nu:
    return nu.Raise(nu.Str("nobody is called ") + to)


SPECS = tuple(Spec(body.__name__, "0.1.0", body) for body in (everything, fetch, send))


# --- the tree of runs ---


def line(run: Run, indent: str = "") -> nu.Nu:
    """One run: its cell, how it ended and why."""
    return nu.print(indent + run.cell.name, run.exit, run.error.fallback(""))


def with_children(run: Run) -> nu.Nu:
    """One run, and below it the ones its program started."""
    return line(run) >> run.children().each(lambda child: line(child, indent="    "))


program = (
    init_store()
    >> add(root, "report", spec="reports.everything", version="0.1.0")
    >> add(report, "fetch", spec="reports.fetch", version="0.1.0")
    >> add(report, "send", spec="reports.send", version="0.1.0", args='args = {"to": "bob"}')
    >> run(report)
    >> Runs.by_cell(report).each(with_children)
)

if __name__ == "__main__":
    nu.run(nu.With(kv.memory_navigator(tags=(Store,)), body=program))
