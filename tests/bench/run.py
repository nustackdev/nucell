"""What reading and changing a tree costs. See README.md.

Run: .venv/bin/python -m tests.bench.run --help
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import platform
import subprocess
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import product
from multiprocessing import get_context
from pathlib import Path
from statistics import median
from time import perf_counter

import nu
import nucell

from .cases import CASES
from .tree import open_tree


STORAGES, SHAPES, SIZES = ("memory", "sqlite"), ("wide", "deep"), (1_000, 10_000)
GROWN = "new the whole tree"
#: Calls for one number, at least and at most. A slow one, in seconds, is not made as often.
LEAST, MOST = 5, 1_000
SLOW, LEAST_SLOW = 0.1, 3
UNITS = {"s ": 1, "ms": 1e-3, "us": 1e-6, "ns": 1e-9}


def _term(case, tree):
    term = case.term(tree)
    return term.to_list() if isinstance(term, nu.Iterator) else term


def _times(call, seconds, after=lambda: None):
    """How long each of some calls took. ``after`` is done after each, off the clock.

    Goes on for ``seconds``, ``after`` included, and longer when that is too few calls.
    """

    def one():
        begin = perf_counter()
        call()
        took = perf_counter() - begin
        after()
        return took

    first = one()
    # A quick one was to warm up. For a slow one that is little, and costs a lot.
    slow = first > SLOW
    times, least = ([first], LEAST_SLOW) if slow else ([], LEAST)
    end = perf_counter() + seconds
    while len(times) < least or (perf_counter() < end and len(times) < MOST):
        times.append(one())
    return times


def _loop():
    """How long a plain Python loop takes at the moment."""

    def one():
        begin = perf_counter()
        held = {}
        for n in range(5_000):
            held[n % 100] = str(n)
        return perf_counter() - begin

    return min(one() for _ in range(5))


def _summary(times):
    """What is kept of ``times``. The ``loop`` tells how fast the machine was then, as it goes up and down."""
    return {"best": min(times), "median": median(times), "calls": len(times), "loop": _loop()}


def measure(storage, shape, *, sizes=SIZES, only="", seconds=0.05, cases=CASES):
    """The times in seconds: by the name of the case, then by where it ran."""
    cases = [case for case in cases if only in case.name]
    found = {}
    for size in sizes:
        with open_tree(storage, shape, size) as tree:
            where = f"{storage} {shape} {size}"
            found.setdefault(GROWN, {})[where] = _summary([tree.grown])
            for case in cases:
                times = found.setdefault(case.name, {})
                gc.collect()
                gc.disable()
                try:
                    if not times:
                        times |= _parts(case, tree, seconds)
                    times[where] = _summary(_run(case, tree, seconds)) | _found(case, tree)
                finally:
                    gc.enable()
            print(f"{where} done", flush=True)
    return found


def _parts(case, tree, seconds):
    """What it costs to build the term, to compile that, and to check the program."""
    term = _term(case, tree)
    program = nu.compile(term)
    calls = {
        "build": lambda: _term(case, tree),
        "compile": lambda: nu.compile(term),
        "check": lambda: nu.validate(program),
    }
    return {part: _summary(_times(call, seconds / 2)) for part, call in calls.items()}


def _run(case, tree, seconds):
    program = nu.compile(_term(case, tree))
    if case.undo is None:
        return _times(lambda: nu.eval(program, tree.ctx), seconds)
    undo = nu.compile(case.undo(tree))
    return _times(
        lambda: nu.eval(program, tree.ctx), seconds, after=lambda: nu.eval(undo, tree.ctx)
    )


def _found(case, tree):
    """How many cells a stream has, as ``found``: a search with hits is not one without."""
    if case.undo is None and isinstance(case.term(tree), nu.Iterator):
        return {"found": len(tree.run(_term(case, tree)))}
    return {}


# --- showing it ---


def _both(time):
    """The best and the median, as text."""
    unit, scale = next((u, s) for u, s in UNITS.items() if time["best"] >= s or u == "ns")
    best, middle = (time[key] / scale for key in ("best", "median"))
    digits = 0 if best >= 100 else 1 if best >= 10 else 2
    found = f" ({time['found']})" if "found" in time else ""
    return f"{best:.{digits}f} / {middle:.{digits}f} {unit}{found}"


def _row(name, cells):
    print(f"{name:<40}" + "".join(f"{cell:>27}" for cell in cells))


def show(times):
    """Print one table of the parts before a run, and one for each storage."""
    columns = {}
    for ran in times.values():
        for where in ran:
            storage, _, tree = where.partition(" ")
            columns.setdefault(storage if tree else "", {})[where] = tree or where
    for storage, trees in columns.items():
        print()
        _row(f"{storage or 'before it runs'}: best / median (found)", trees.values())
        for name, ran in times.items():
            if any(where in ran for where in trees):
                cells = [ran.get(where) for where in trees]
                _row(name, [_both(time) if time else "" for time in cells])


def compare(before, after):
    """Print how many times as long ``after`` takes, by the best times. Below 1 it is faster.

    When the machine was slower for one of the two, by its ``loop``, that is taken out.
    """

    def cost(time):
        return time["best"] / time["loop"]

    ratios = {}
    for name, ran in before["times"].items():
        now = after["times"].get(name, {})
        ratios[name] = {where: cost(now[where]) / cost(ran[where]) for where in ran if where in now}
    ratios = {name: ran for name, ran in ratios.items() if ran}
    wheres = list(dict.fromkeys(where for ran in ratios.values() for where in ran))
    print(f"from {before['info']['commit']} to {after['info']['commit']}: times as long\n")
    for line in range(3):
        words = [[*where.split(), "", ""][line] for where in wheres]
        print(" " * 36 + "".join(f"{word:>9}" for word in words))
    for name, ran in ratios.items():
        cells = [f"{ran[where]:9.2f}" if where in ran else " " * 9 for where in wheres]
        print(f"{name:<36}" + "".join(cells))


def info():
    """What was measured, and on what."""
    commit = subprocess.run(
        ["git", "describe", "--always", "--dirty", "--exclude=*"],  # noqa: S607
        cwd=Path(nucell.__file__).parent,
        capture_output=True,
        text=True,
        check=False,
    )
    return {
        "commit": commit.stdout.strip(),
        "python": platform.python_version(),
        "machine": platform.node(),
        "load": round(os.getloadavg()[0], 1),
    }


def _options():
    options = argparse.ArgumentParser(description="What reading and changing a tree costs.")
    options.add_argument(
        "--only", default="", help="a part of the names to run, as 'select' or 'new add'"
    )
    options.add_argument("--storage", choices=STORAGES)
    options.add_argument("--shape", choices=SHAPES)
    options.add_argument("--size", type=int, help="cells in the tree, instead of 1000 and 10000")
    options.add_argument("--seconds", type=float, default=0.05, help="spent on each number")
    options.add_argument("--json", type=Path, help="also write the numbers to this file")
    options.add_argument("--compare", type=Path, nargs=2, metavar=("BEFORE", "AFTER"))
    return options.parse_args()


def main():
    given = _options()
    if given.compare:
        compare(*(json.loads(path.read_text()) for path in given.compare))
        return
    if not any(given.only in case.name for case in CASES):
        raise SystemExit(f"no case has {given.only!r} in its name")
    kinds = product(
        [given.storage] if given.storage else STORAGES, [given.shape] if given.shape else SHAPES
    )
    sizes = [given.size] if given.size else SIZES
    part = partial(measure, sizes=sizes, only=given.only, seconds=given.seconds)
    # A process for each kind of tree: less to wait for, and none has the garbage of another.
    times = {}
    with ProcessPoolExecutor(mp_context=get_context("spawn")) as pool:
        for found in pool.map(part, *zip(*kinds, strict=True)):
            for name, ran in found.items():
                times.setdefault(name, {}).update(ran)
    show(times)
    if given.json:
        given.json.parent.mkdir(parents=True, exist_ok=True)
        given.json.write_text(json.dumps({"info": info(), "times": times}, indent=1) + "\n")


if __name__ == "__main__":
    main()
