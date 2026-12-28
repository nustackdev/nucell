"""Rules: what goes around the program of a cell when it runs, chosen by what the cell is.

``/home`` runs its two cells in the same way, and both have the same Spec. Only
``bob`` is timed, because of its class. Then ``/home`` frames what it runs.

    .venv/bin/python examples/rules.py
"""

from __future__ import annotations

import nu
import nustd.kv as kv
import nustd.time
from nucell.cell import Cell, add
from nucell.run import Here, rules, run
from nucell.spec import Spec
from nucell.store import ROOT, Store, init_store


home, me = Cell.from_path("/home"), Cell.from_id(Here.cell)


# --- two transforms: a program in, a program out ---


def timed(program: nu.Nu) -> nu.Nu:
    """Print how long the program took."""

    def body(began: nu.Ref) -> nu.Nu:
        took = nu.Round(nustd.time.time() - began, 1)
        return nu.TryCatch(program, finally_=nu.print("  ", me.name, "took", took, "seconds"))

    return nu.let(body, began=nustd.time.time())


def framed(program: nu.Nu) -> nu.Nu:
    """Print a line above and below what the program prints."""
    return nu.print("  .-----") >> program >> nu.print("  '-----")


# --- two Specs, which know nothing of them ---


def greeter() -> nu.Nu:
    return nu.Delay(0.2) >> nu.print("   hello from", me.name)


def everyone() -> nu.Nu:
    """Run the cells in this one, then again with a rule of its own."""
    each = me.children().each(run)
    return (
        nu.print("run by home:")
        >> each
        >> nu.print("and framed by it:")
        >> rules([(lambda cell: True, framed)], body=each)
    )


SPECS = tuple(Spec(body.__name__, "0.1.0", body) for body in (greeter, everyone))


program = (
    init_store()
    >> add(ROOT, "home", spec="rules.everyone", version="0.1.0")
    >> add(home, "alice", spec="rules.greeter", version="0.1.0")
    >> add(home, "bob", spec="rules.greeter", version="0.1.0", cls=["timed"])
    >> run(home)
)

if __name__ == "__main__":
    around = rules([(lambda cell: cell.cls.contains("timed"), timed)])
    nu.run(nu.With(kv.memory_navigator(tags=(Store,)), around, body=program))
