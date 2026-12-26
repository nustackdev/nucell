"""Orchestration: a cell that keeps its children running, and one that runs them once.

``/plane`` supervises three children. ``flaky`` fails once and comes back,
``sign`` is edited while it runs, and ``engine``, which has a process of its
own by its class, is stopped and restarted. Then ``/job`` runs its two
children until both are done. It ends by itself after a few seconds.

    .venv/bin/python examples/orchestration.py
"""

from __future__ import annotations

from tempfile import TemporaryDirectory

import nu
import nustd.kv as kv
import nustd.os
from nuspace.cell import Cell, add, set_content
from nuspace.run import Here, Run, rules, run, runs_of
from nuspace.spec import Spec
from nuspace.store import ROOT, Space, init_space
from nuspace_std.orchestration import restart, stop
from nuspace_std.pool import pool
from nuspace_std.presets import presets
from nuspace_std.state import State


def assembly(folder: str, program: nu.Nu) -> nu.Nu:
    """``program``, with a space in ``folder`` around it."""
    shared = nu.With(
        kv.sqlite_navigator(f"{folder}/space.db", tags=(Space,)),
        # Where ``stop`` and ``restart`` are written down.
        kv.sqlite_navigator(f"{folder}/state.db", tags=(State,)),
    )
    # A cell of the class ``mp-proc`` runs in a process of the pool.
    return nu.With(shared, rules(presets), pool(shared, spares=1), body=program)


# --- the Specs. The parents need none of their own ---


def sign(text: nu.StrArg) -> nu.Nu:
    """Say something, and stay."""
    return nu.print(" ", Here.path, "says", text) >> nu.Park()


def flaky() -> nu.Nu:
    """Fail in the first run, and stay in the next."""
    first = runs_of(Here.cell).count() == 1
    return nu.IfDo(first, nu.raise_(RuntimeError, "not yet")) >> sign("better now")


def engine() -> nu.Nu:
    """Say in which process it is, and stay."""
    return sign(nu.Str("process ") + nu.str(nustd.os.getpid()))


def task() -> nu.Nu:
    """Something that ends."""
    return nu.Delay(0.2) >> nu.print(" ", Here.path, "is done")


SPECS = tuple(Spec(body.__name__, "0.1.0", body) for body in (sign, flaky, engine, task))


# --- the cells, and what happens to them ---

plane, job, signed, engined = (
    Cell.from_path(path) for path in ("/plane", "/job", "/plane/sign", "/plane/engine")
)

cells = (
    init_space()
    >> add(ROOT, "plane", spec="nuspace_std.supervise", version="0.1.0")
    >> add(plane, "flaky", spec="orchestration.flaky", version="0.1.0")
    >> add(plane, "sign", spec="orchestration.sign", version="0.1.0", args='args = {"text": "hi"}')
    >> add(plane, "engine", spec="orchestration.engine", version="0.1.0", cls=["mp-proc"])
    >> add(ROOT, "job", spec="nuspace_std.run_all", version="0.1.0")
    >> add(job, "one", spec="orchestration.task", version="0.1.0")
    >> add(job, "two", spec="orchestration.task", version="0.1.0")
)


def then(what: str, change: nu.Nu) -> nu.Nu:
    """Say what comes, do it, and leave it a second."""
    return nu.print(what) >> change >> nu.Delay(1)


last = runs_of(engined).last()
events = (
    then("begin", nu.print("  this is process", nustd.os.getpid()))
    >> then(
        "edit sign", set_content(signed, "orchestration.sign", "0.1.0", 'args = {"text": "ho"}')
    )
    >> then("stop engine", stop(last))
    >> then("restart engine", restart(last))
)


def runs(id: nu.Ref) -> nu.Nu:
    """How each run of a cell ended."""
    return nu.print(
        Cell.from_id(id).path(), runs_of(id).map(lambda run: Run.from_id(run).exit).to_list()
    )


program = (
    cells
    # The plane never ends by itself, so it goes when the events are over.
    >> nu.Race(run(plane), events)
    >> nu.print("run the job")
    >> run(job)
    >> nu.ForEachDo(Cell.from_id(ROOT).descendants().to_list(), runs)
)

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        nu.run_in_loop(assembly(folder, program))
