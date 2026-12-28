"""Hello world: two cells that run at the same time, and one hears the other.

Run it::

    .venv/bin/python examples/hello.py
"""

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.run import Here, run
from nucell.spec import Spec
from nucell.store import ROOT, Store, init_store


me = Cell.from_id(Here.cell)


# Two Specs: functions that give a program.


def speaker(text: nu.StrArg) -> nu.Nu:
    return nu.Delay(0.5) >> me.set_attribute("says", text)


def listener(to: nu.StrArg) -> nu.Nu:
    other = me / to
    heard = nu.WaitUntil(other.on_change(), other.attributes.fallback({}).contains("says"))
    return heard >> nu.print(me.name, "hears", other.name, "say:", other.attributes["says"])


SPECS = (Spec("speaker", "0.1.0", speaker), Spec("listener", "0.1.0", listener))


# Two cells in a system, run in parallel.

ALICE = 'args = {"text": "hello world"}'
BOB = 'args = {"to": "../alice"}'

program = (
    init_store()
    >> add(ROOT, "alice", spec="hello.speaker", version="0.1.0", args=ALICE)
    >> add(ROOT, "bob", spec="hello.listener", version="0.1.0", args=BOB)
    >> nu.ParallelAsync(run(Cell.from_path("/alice")), run(Cell.from_path("/bob")))
)

if __name__ == "__main__":
    nu.run_in_loop(nu.With(kv.memory_navigator(tags=(Store,)), body=program))
