"""Assembly: a system put together by hand, block by block, and four cells that use it.

``assembly`` is all of it. Nothing else is set up anywhere: a block that isn't
there is simply not in the system.

    .venv/bin/python examples/assembly.py
"""

from __future__ import annotations

from tempfile import TemporaryDirectory

import nu
import nustd.blob
import nustd.kv as kv
import nustd.os
from nucell.cell import Cell, add
from nucell.run import Here, Runs, rules, run
from nucell.spec import Spec
from nucell.store import ROOT, Store, init_store
from nucell_std.blob import Blobs
from nucell_std.capture import Printed, capture, printed
from nucell_std.entity import Entity, item
from nucell_std.pool import mp, pool
from nucell_std.state import State, state


def assembly(folder: str, program: nu.Nu) -> nu.Nu:
    """``program``, with a system in ``folder`` around it."""
    shared = nu.With(
        # The cells and their runs. The one block that every system needs.
        kv.sqlite_navigator(f"{folder}/store.db", tags=(Store,)),
        # What cells keep between runs. Leave it out if yours keep nothing.
        kv.sqlite_navigator(f"{folder}/state.db", tags=(State,)),
        # What programs printed, for those that save it. Leave it out if none does.
        kv.sqlite_navigator(f"{folder}/printed.db", tags=(Printed,)),
        # Bytes too big for the stores above. Leave it out if you have none.
        nustd.blob.files(Blobs, f"{folder}/blobs"),
    )
    return nu.With(
        shared,
        # Your own: what goes around the program of a cell, for those a function says yes to.
        rules([(lambda cell: True, announced)]),
        # Processes to send work to, with the same stores open. Leave it out if
        # nothing is sent. The rules and ``Here`` don't travel to them yet.
        pool(shared, spares=1),
        body=program,
    )


def announced(program: nu.Nu) -> nu.Nu:
    """A rule: say which cell runs, then run it."""
    return nu.print("running", Here.path) >> program


# --- four Specs, each using one block ---


class Counter(nu.Shape):
    value = kv.IntRef.slot()


def counter() -> nu.Nu:
    """State: count one further than the last run did."""
    count = state(Counter).value
    return kv.atomic(count.set(count.fallback(0) + 1))


class Picture(Entity, name="examples.Picture"):
    title = kv.StrRef.slot()
    blob = kv.StrRef.slot()


def painter(title: nu.StrArg, svg: nu.BytesArg) -> nu.Nu:
    """Blobs: put the picture there, and keep an entity that points to it."""

    def keep(blob: nu.Ref) -> nu.Nu:
        return kv.atomic(item(Picture, "first").set(nu.Dict.of(title=title, blob=blob)))

    return nu.let(keep, blob=Blobs.put(svg, mime="image/svg+xml"))


class Work(nu.Shape):
    process = kv.IntRef.slot()


def sender() -> nu.Nu:
    """Pool: send work to another process, which writes to the same store."""

    def work(cell: nu.Ref) -> nu.Nu:
        return kv.atomic(state(Work, cell).process.set(nustd.os.getpid()))

    return mp.teleport(work, cell=Here.cell)


def talker() -> nu.Nu:
    """Capture: what it prints is saved, not shown."""
    talk = nu.print("nobody sees this") >> nu.print("until it is read back")
    return capture(talk)


SPECS = tuple(Spec(body.__name__, "0.1.0", body) for body in (counter, painter, sender, talker))


# --- add the cells, run them, and look at what is there afterwards ---

counting, painting, sending, talking = (
    Cell.from_path(path) for path in ("/counting", "/painting", "/sending", "/talking")
)
picture = item(Picture, "first", painting)
lines = kv.atomic(nu.list(printed(Runs.by_cell(talking).last())))
PAINTING = 'args = {"title": "a dot", "svg": b"<svg><circle r=\'9\'/></svg>"}'

program = (
    init_store()
    >> add(ROOT, "counting", spec="assembly.counter", version="0.1.0")
    >> add(ROOT, "painting", spec="assembly.painter", version="0.1.0", args=PAINTING)
    >> add(ROOT, "sending", spec="assembly.sender", version="0.1.0")
    >> add(ROOT, "talking", spec="assembly.talker", version="0.1.0")
    >> run(counting)
    >> run(counting)
    >> run(painting)
    >> run(sending)
    >> run(talking)
    >> nu.print("count:  ", kv.atomic(state(Counter, counting).value))
    >> nu.print("picture:", kv.atomic(picture.title), Blobs.get(kv.atomic(picture.blob)))
    >> nu.print("process:", nustd.os.getpid())
    >> nu.print("sent to:", kv.atomic(state(Work, sending).process))
    >> nu.ForEachDo(lines, lambda line: nu.print("printed:", line[2]))
)

if __name__ == "__main__":
    # A folder that goes away at the end. In one that stays, the system stays too.
    with TemporaryDirectory() as folder:
        nu.run_in_loop(assembly(folder, program))
