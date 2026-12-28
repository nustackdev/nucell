"""The cells of ``/sys`` together: added by one term, run by ``ctl``, in processes of their own."""

from __future__ import annotations

import os

import pytest
from run_model import content
from run_specs import GIVEN
from sys_model import Sys

import nu
import nustd.kv as kv
import nustd.os
from nucell.cell import Cell, add
from nucell.run import Runs, rules, run
from nucell.store import ROOT, Store, init_store
from nucell_std.pool import pool
from nucell_std.presets import presets
from nucell_std.state import State, state
from nucell_std.sys import init_sys
from nucell_std.sys.cron import CRON, every
from nucell_std.sys.ctl import CTL, stop, ticket
from nucell_std.sys.reactions import REACTIONS
from nucell_std.sys.reactions import add as react
from nustd.redis.server import server, url_for


pytestmark = pytest.mark.timeout(60)


@pytest.fixture
def system(parents):
    return Sys(parents, init_sys())


def test_one_term_adds_all_three_and_changes_nothing_after(system):
    def held():
        ids = system.read(Cell.from_path("/sys").children().to_list())
        tickets = system.read(kv.atomic(nu.Dict.of(c=ticket(CRON).extract())))
        return system.read(kv.atomic(Store.cells.extract())), ids, tickets

    before = held()
    system.read(init_sys() >> init_sys())
    assert held() == before
    cells = [
        (cell["name"], cell["cls"], system.read(Cell.from_id(id).spec))
        for id, cell in before[0].items()
        if id in before[1]
    ]
    assert sorted(cells) == [
        ("cron", ["mp-proc"], "nucell_std.sys.cron"),
        ("ctl", [], "nucell_std.sys.ctl"),
        ("reactions", ["mp-proc"], "nucell_std.supervise"),
    ]


async def test_ctl_keeps_the_other_two_running(system):
    cron, reactions = system.read(CRON), system.read(REACTIONS)
    assert system.parents.ids(cron) == system.parents.ids(reactions) == []
    for exits in ([None], ["cancelled", None]):
        with system.opens() as task:
            await system.went(cron, *exits)
            await system.went(reactions, *exits)
            await system.closes(task)
    assert system.read(kv.atomic(ticket(cron).again)) == "always"


async def test_one_that_was_stopped_stays_so_on_the_next_start(system):
    system.read(stop(CRON) >> init_sys())
    with system.opens():
        await system.went(system.read(REACTIONS), None)
        await system.caught_up()
        assert system.parents.ids(system.read(CRON)) == []


class Seen(nu.Shape):
    """What a cell notes when it runs."""

    pid = kv.IntRef.slot()


#: Notes in a file in which process it is built, and watches what ``/a`` notes.
CHANGE = """
import os
from pathlib import Path

from nucell.cell import Cell
from nucell_std.state import state
from tests.nucell_std.test_sys import Seen

Path({file!r}).write_text(str(os.getpid()))
change = state(Seen, Cell.from_path("/a")).pid.on_change()
"""


async def test_each_has_a_process_of_its_own_and_the_cells_they_ask_for_do_not(tmp_path):
    """``cron`` wakes ``/a``, and what that notes makes two reactions wake ``/b`` and ``/c``."""
    GIVEN["note"] = kv.atomic(state(Seen).pid.set(nustd.os.getpid()))
    redis = str(tmp_path / "redis")
    stores = nu.With(
        *(
            kv.sqlite_navigator_redis(
                str(tmp_path / f"{shape.__name__}.db"), tags=(shape,), redis_url=url_for(redis)
            )
            for shape in (Store, State)
        )
    )

    def noted(name):
        return state(Seen, Cell.from_path(f"/{name}")).pid

    def wakes(name):
        change = CHANGE.format(file=str(tmp_path / name))
        return react(f"for-{name}", change=change, wake=Cell.from_path(f"/{name}"))

    def waits(name):
        return nu.WaitUntil(kv.atomic(noted(name).on_change()), kv.atomic(noted(name).exists()))

    cells = nu.Sequential(
        *(add(ROOT, name, **content("given", "args = {'key': 'note'}")) for name in "abc")
    )
    made = init_store() >> init_sys() >> cells >> wakes("b") >> wakes("c")
    often = every(Cell.from_path("/a"), 0.1)
    program = made >> often >> nu.Race(run(CTL), waits("b") >> waits("c"))
    around = nu.With(server(redis), stores, rules(presets), pool(stores, spares=2))
    pids = nu.List.of(*(kv.atomic(noted(name)) for name in "abc"))
    ((ran, runs), _) = await nu.arun(
        nu.With(
            around, body=nu.let(lambda _: nu.Tuple.of(pids, Runs.by_cell(CRON).count()), _=program)
        )
    )
    assert (ran, runs) == ([os.getpid()] * 3, 1)
    built = {int((tmp_path / name).read_text()) for name in "bc"}
    assert len(built) == 1
    assert os.getpid() not in built
