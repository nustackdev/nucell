"""Rules: what goes around the program of a cell when it runs, chosen by what the cell is.

``/home`` runs its two cells in the same way, and both have the same Spec. Only
``bob`` is timed, because of its class. Then ``/home`` frames what it runs.

    .venv/bin/python examples/rules.py
"""

from __future__ import annotations

import nu
import nustd.kv as kv
import nustd.time
from nuspace.cell import Cell, add
from nuspace.run import Here, rules, run
from nuspace.spec import Spec
from nuspace.store import ROOT, Space, init_space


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
    each = nu.ForEachDo(me.children().to_list(), run)
    return (
        nu.print("run by home:")
        >> each
        >> nu.print("and framed by it:")
        >> rules({"*": framed}, body=each)
    )


SPECS = tuple(Spec(body.__name__, "0.1.0", body) for body in (greeter, everyone))


program = (
    init_space()
    >> add(ROOT, "home", spec="rules.everyone", version="0.1.0")
    >> add(home, "alice", spec="rules.greeter", version="0.1.0")
    >> add(home, "bob", spec="rules.greeter", version="0.1.0", cls=["timed"])
    >> run(home)
)

if __name__ == "__main__":
    nu.run(nu.With(kv.memory_navigator(tags=(Space,)), rules({".timed": timed}), body=program))
