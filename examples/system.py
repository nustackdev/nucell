"""Sys: the cells that keep a space going, and four cells they look after.

The script runs one cell, ``/sys/ctl``, and that runs all that is asked for.
``/service`` fails now and then and comes back, ``/job`` fails once and is done
the next time, ``/engine`` is stopped, and ``/index`` is woken by the clock and
by a change. It ends by itself after a few seconds, and tells every attempt.

It isn't called ``sys.py``, as Python has a module of that name.

    .venv/bin/python examples/system.py
"""

from __future__ import annotations

from tempfile import TemporaryDirectory

import nu
import nustd.kv as kv
import nustd.redis.server as redis
from nuspace.cell import Cell, add, set_attribute
from nuspace.run import Here, Run, rules, run, runs_of
from nuspace.spec import Spec
from nuspace.store import ROOT, Space, init_space
from nuspace_std.orchestration import keep
from nuspace_std.pool import pool
from nuspace_std.presets import presets
from nuspace_std.state import State
from nuspace_std.sys import init_sys, reactions
from nuspace_std.sys.cron import every
from nuspace_std.sys.ctl import CTL, attempts, start, status, stop


def assembly(folder: str, program: nu.Nu) -> nu.Nu:
    """``program``, with a space in ``folder`` around it."""
    # Tells every process what another one writes.
    told = redis.url_for(f"{folder}/redis")
    shared = nu.With(
        kv.sqlite_navigator_redis(f"{folder}/space.db", tags=(Space,), redis_url=told),
        # Where the tickets and the times are.
        kv.sqlite_navigator_redis(f"{folder}/state.db", tags=(State,), redis_url=told),
    )
    # ``cron`` and ``reactions`` have the class ``mp-proc``, so each gets a process.
    around = rules(presets), pool(shared, spares=2)
    return nu.With(redis.server(f"{folder}/redis"), shared, *around, body=program)


# --- the Specs: plain programs, which know nothing of who runs them ---


def service() -> nu.Nu:
    """Something that should always be there, but breaks after a second."""
    return nu.Delay(1) >> nu.raise_(ConnectionError, "lost")


def job() -> nu.Nu:
    """Something to do once, which goes wrong the first time."""
    first = runs_of(Here.cell).count() == 1
    return nu.IfDo(first, nu.raise_(RuntimeError, "not yet"))


def engine() -> nu.Nu:
    """Something that goes on until it is stopped."""
    return nu.Park()


def index() -> nu.Nu:
    """Something to do again and again."""
    return nu.Delay(0.1)


SPECS = tuple(Spec(body.__name__, "0.1.0", body) for body in (service, job, engine, index))


# --- the cells, and what is asked for ---

inbox, serving, working, engined, indexing = (
    Cell.from_path(path) for path in ("/inbox", "/service", "/job", "/engine", "/index")
)

cells = (
    init_space()
    >> init_sys()
    >> add(ROOT, "inbox")
    >> add(ROOT, "service", spec="system.service", version="0.1.0")
    >> add(ROOT, "job", spec="system.job", version="0.1.0")
    >> add(ROOT, "engine", spec="system.engine", version="0.1.0")
    >> add(ROOT, "index", spec="system.index", version="0.1.0")
)

CHANGE = """
from nuspace.cell import Cell

change = Cell.from_path("/inbox").on_change()
"""

# All of it is only written down, so it can be asked for before anything runs.
asked = (
    start(serving, again="always", by="me")
    >> start(working, by="me")
    >> start(engined, by="me")
    >> every(indexing, 2)
    >> reactions.add("mail", change=CHANGE, wake=indexing)
)

events = (
    nu.Delay(3)
    >> nu.print("mail comes in")
    >> set_attribute(inbox, "mails", 1)
    >> nu.print("stop the engine")
    >> stop(engined, by="me")
    >> nu.Delay(2)
)


def told(cell: Cell) -> nu.Nu:
    """How a cell stands, and every attempt at it."""

    def line(attempt: nu.Ref) -> nu.Nu:
        # Who asked is a cell by its id, or what was given as ``by``.
        by = Cell.from_id(attempt["by"]).path().fallback(attempt["by"])
        ended = Run.from_id(attempt["run"]).exit
        row = nu.Dict.of(why=attempt["why"], by=by, tries=attempt["tries"], ended=ended)
        return nu.print(nu.Str("  {why:<14} {by:<20} {tries:<4} {ended}").format_map(row))

    return nu.print(cell.path(), "is", status(cell)) >> nu.ForEachDo(attempts(cell), line)


program = (
    cells
    >> asked
    # The space never ends by itself, so it goes when the events are over.
    >> nu.Race(keep(run(CTL)), events)
    >> nu.print("\n  why            by                   try  ended")
    >> told(serving)
    >> told(working)
    >> told(engined)
    >> told(indexing)
)

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        nu.run_in_loop(assembly(folder, program))
