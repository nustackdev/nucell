"""A demo store to look into: many cells and runs, failures among them, and some that go on.

::

    python -m nucell_explorer.demo

fills a store in a new folder, opens the explorer on it, and keeps the system in it busy. With
a path it keeps the store there, and the next time it is opened as it is.
Everything is written with the public ops of nucell. Only when a run was is set by hand, as
they all would have been just now.
"""

from __future__ import annotations

import argparse
import random
import tempfile
from pathlib import Path
from time import time
from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, make
from nucell.run import begin, end
from nucell.store import Store, init_store

from .serving import run, serve


if TYPE_CHECKING:
    from collections.abc import Iterator


__all__ = ["alive", "fill", "main"]


TEAMS = ("research", "growth", "support", "finance", "platform", "design", "legal", "field")
ROLES = ("inbox", "planner", "writer", "reviewer", "memory")
JOBS = ("fetch-prices", "sync-orders", "clean-up", "send-digest", "backup", "rank-pages")
ERRORS = (
    "TimeoutError: no answer from https://api.example.com/v2/prices in 30 s",
    "KeyError: 'price'",
    "ValueError: expected 12 columns, got 11, in line 48210 of orders-2026-12.csv",
    "ConnectionRefusedError: [Errno 111] Connection refused",
    "Unbuildable: demo.rank is not installed here",
)
ARGS = """from datetime import timedelta

SITES = ["example.com", "example.org"]

args = {
    "sites": SITES,
    "every": timedelta(minutes=15).total_seconds(),
    "limit": %d,
}"""

#: So many rows go into one commit.
BATCH = 500


class Demo(nu.Shape):
    """What is held while the store is filled, and while it is kept alive."""

    id = nu.StrRef.slot()
    #: By the number of a run in the plan: its id.
    runs = nu.DictRef.slot(str)


# --- the plan, plain data ---


def _cell(parent: str, name: str, cls: str, spec: str = "", args: str = "", **has: object) -> dict:
    return {
        "parent": parent,
        "name": name,
        "class": cls.split(),
        "spec": spec,
        "args": args,
        "attributes": has,
    }


def _cells(count: int, chance: random.Random) -> list[dict]:
    """``count`` cells, or a few more. Most are the pages of one crawl, as in a store that grew."""
    cells = [
        _cell("/", "sys", "system", icon="lucide:settings"),
        _cell("/sys", "cron", "system", "nucell_std.cron", icon="lucide:clock"),
        _cell("/sys", "ctl", "system", "nucell_std.ctl", icon="lucide:joystick"),
        _cell("/", "jobs", "group", icon="lucide:briefcase", title="Jobs"),
        *(
            _cell("/jobs", job, "job", f"demo.{job.split('-')[0]}", ARGS % n, retries=n % 3)
            for n, job in enumerate(JOBS, 10)
        ),
        _cell("/", "teams", "group", icon="lucide:users"),
    ]
    for team in TEAMS:
        at = f"/teams/{team}"
        cells.append(_cell("/teams", team, "team", title=f"Team {team}", budget=1200.5, open=True))
        for role in ROLES:
            args = ARGS % chance.randint(1, 90)
            cells.append(_cell(at, role, "agent web", "demo.agent", args, model="small"))
        cells += [_cell(f"{at}/memory", f"note-{n:02}", "note", kind="fact") for n in range(12)]
    deep = "/jobs/backup"
    for n in range(14):
        cells.append(_cell(deep, f"level-{n}", "folder"))
        deep += f"/level-{n}"
    cells.append(_cell("/", "crawl", "crawler", "demo.crawl", ARGS % 100, icon="lucide:globe"))
    cells += [
        _cell(
            "/crawl",
            f"page-{n:05}",
            "page web" if n % 7 else "page web stale",
            "demo.fetch",
            f'args = {{"url": "https://example.com/{n}"}}',
            size=chance.randint(800, 90_000),
            url=f"https://example.com/{n}",
        )
        for n in range(max(0, count - len(cells)))
    ]
    return cells


def _events(count: int, cells: list[dict], now: float, chance: random.Random) -> Iterator[dict]:
    """The begins and ends of ``count`` runs in the days before ``now``, in the order they came."""
    paths = [f"{cell['parent'].rstrip('/')}/{cell['name']}" for cell in cells if cell["spec"]]
    main, pages = [p for p in paths if "/page-" not in p], [p for p in paths if "/page-" in p]
    start = now - 6 * 86_400
    events = [{"run": "0", "at": start, "cell": "/sys/cron", "parent": None}]
    for n in range(1, count):
        at = start + 60 + (now - start - 90) * (n / count) ** 0.7
        within = n % 4 and n > 4
        cell = chance.choice(pages if within and pages else main)
        parent = str(n - n % 4) if within else (None if chance.random() < 0.3 else "0")
        events.append({"run": str(n), "at": at, "cell": cell, "parent": parent})
        if n > count - 8 or chance.random() < 0.004:
            continue
        exit = chance.choices(("ok", "failed", "cancelled"), (90, 7, 3))[0]
        error = chance.choice(ERRORS) if exit == "failed" else None
        if error and chance.random() < 0.1:
            lines = (f'  File "demo/step_{i}.py", line {i * 7}, in step_{i}' for i in range(300))
            error = "\n".join(["Traceback (most recent call last):", *lines, error])
        took = min(chance.lognormvariate(1, 1.8), now - at - 1)
        events.append({"run": str(n), "at": at + took, "exit": exit, "error": error})
    return iter(sorted(events, key=lambda event: event["at"]))


# --- the programs ---


def _add(cell: nu.Dict) -> nu.Nu:
    name, attributes = cell["name"], cell["attributes"]
    parent = Cell.from_path(cell["parent"])
    given = {"cls": cell["class"], "attributes": attributes}
    content = {"spec": cell["spec"], "version": "0.3.1", "args": cell["args"]}
    return nu.IfDo(
        nu.Str(cell["spec"]) == "",
        add(parent, name, **given),
        add(parent, name, **given, **content),
    )


def _happen(event: nu.Dict) -> nu.Nu:
    run = Demo.runs[event["run"]]
    parent = nu.If(event["parent"].is_(None), None, Demo.runs[event["parent"]])
    began = begin(Cell.from_path(event["cell"]), parent=parent, into=Demo.id)
    ended = end(run, event["exit"], error=event["error"])
    return nu.IfDo(
        event.contains("cell"),
        began >> run.set(Demo.id) >> Store.runs[Demo.id].started_at.set(event["at"]),
        ended >> Store.runs[run].ended_at.set(event["at"]),
    )


def _batches(rows: list, what: str) -> nu.Nu:
    """The rows, some at a time, saying how far it is."""
    parts = [
        {"rows": rows[at : at + BATCH], "done": min(at + BATCH, len(rows))}
        for at in range(0, len(rows), BATCH)
    ]
    each = _add if what == "cells" else _happen

    def batch(part: nu.Ref) -> nu.Nu:
        done = nu.print(what, part["done"], "of", len(rows), end="\r")
        return kv.atomic(nu.ForEachDo(part["rows"], lambda row: each(nu.Dict(row)))) >> done

    return nu.ForEachDo(parts, batch) >> nu.print()


def fill(cells: int, runs: int, seed: int = 1) -> nu.Nu:
    """A term that fills an empty store: ``cells`` cells, ``runs`` runs, and a few tops beside root."""
    chance = random.Random(seed)  # noqa: S311
    plan = _cells(cells, chance)
    events = list(_events(runs, plan, time(), chance))
    tops = nu.ForRangeDo(
        0, 70, lambda n: make(name=nu.Str("draft-") + nu.str(n), cls=["draft"], into=Demo.id)
    )
    clone = Cell.from_path("/teams/research").clone(
        subtree=True, name="research-copy", into=Demo.id
    )
    body = (
        init_store()
        >> _batches(plan, "cells")
        >> kv.atomic(tops)
        >> clone
        >> make(into=Demo.id)
        >> _batches(events, "begins and ends")
    )
    return nu.let(Demo, body, runs={})


@nu.host
def _Chance(kind: str) -> object:  # noqa: N802
    """What happens next. Read when the program runs, so it is another thing each time."""
    chance = random.Random()  # noqa: S311
    if kind == "cell":
        team, role = chance.choice(TEAMS), chance.choice(ROLES)
        return chance.choice((f"/teams/{team}/{role}", f"/jobs/{chance.choice(JOBS)}"))
    if kind == "exit":
        return chance.choices(("ok", "failed", "cancelled"), (8, 2, 1))[0]
    if kind == "error":
        return chance.choice(ERRORS)
    return chance.uniform(0.5, 6)


def alive() -> nu.Nu:
    """A term that keeps the system busy: runs begin and end, and a cell comes now and then."""

    def one(run: nu.Ref, cell: nu.Ref, exit: nu.Ref) -> nu.Nu:
        error = nu.If(exit == "failed", _Chance("error"), None)
        return (
            begin(Cell.from_path(cell), into=run)
            >> Cell.from_path(cell).set_attribute("asked", time())
            >> nu.Delay(_Chance("wait"))
            >> end(run, exit, error=error)
        )

    def runs() -> nu.Nu:
        again = nu.let(one, run="", cell=_Chance("cell"), exit=_Chance("exit"))
        return nu.ForeverDo(again >> nu.Delay(_Chance("wait")))

    def cells(n: nu.Ref) -> nu.Nu:
        added = add(Cell.from_path("/jobs"), nu.Str("extra-") + nu.str(n), cls=["job"])
        return nu.ForeverDo(nu.Delay(20) >> n.set(nu.Int(n) + 1) >> added)

    return nu.ParallelAsync(runs(), runs(), runs(), nu.let(cells, n=int(time())))


def main() -> None:
    """Fill a store, if there is none, and open it."""
    parser = argparse.ArgumentParser(prog="python -m nucell_explorer.demo", description=__doc__)
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.add_argument("path", nargs="?", type=Path, help="where to keep it, a new file")
    parser.add_argument("--cells", type=int, default=12_000, help="how many cells it has")
    parser.add_argument("--runs", type=int, default=12_000, help="how many runs it has")
    parser.add_argument("--still", action="store_true", help="let nothing happen in it")
    parser.add_argument("--port", type=int, help="else the first free one from 8080")
    parser.add_argument("--no-browser", action="store_true", help="open no tab")
    given = parser.parse_args()
    path = given.path or Path(tempfile.mkdtemp(prefix="nucell-demo-")) / "demo.db"
    store = kv.sqlite_navigator(str(path), tags=(Store,))
    if path.exists():
        print(f"opening {path} as it is")  # noqa: T201
    else:
        print(f"filling {path}")  # noqa: T201
        nu.run(nu.With(store, body=fill(given.cells, given.runs)))
    explorer = serve(port=given.port, open_browser=not given.no_browser)
    body = explorer if given.still else nu.ParallelAsync(explorer, alive())
    run(nu.With(store, body=body))


if __name__ == "__main__":
    main()
