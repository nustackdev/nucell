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
from nuspace.cell import Cell, add
from nuspace.run import rules, run, runs_of
from nuspace.store import ROOT, Space, init_space
from nuspace_std.pool import pool
from nuspace_std.presets import presets
from nuspace_std.state import State, state
from nuspace_std.sys import init_sys
from nuspace_std.sys.cron import CRON, every
from nuspace_std.sys.ctl import CTL, stop, ticket
from nuspace_std.sys.reactions import REACTIONS
from nuspace_std.sys.reactions import add as react
from nustd.redis.server import server, url_for


pytestmark = pytest.mark.timeout(60)


@pytest.fixture
def system(planes):
    return Sys(planes, init_sys())


def test_one_term_adds_all_three_and_changes_nothing_after(system):
    def held():
        ids = system.read(Cell.from_path("/sys").children().to_list())
        tickets = system.read(kv.atomic(nu.Dict.of(c=ticket(CRON).extract())))
        return system.read(kv.atomic(Space.nodes.extract())), ids, tickets

    before = held()
    system.read(init_sys() >> init_sys())
    assert held() == before
    cells = [
        (cell["name"], cell["cls"], system.read(Cell.from_id(id).spec))
        for id, cell in before[0].items()
        if id in before[1]
    ]
    assert sorted(cells) == [
        ("cron", ["mp-proc"], "nuspace_std.sys.cron"),
        ("ctl", [], "nuspace_std.sys.ctl"),
        ("reactions", ["mp-proc"], "nuspace_std.supervise"),
    ]


async def test_ctl_keeps_the_other_two_running(system):
    cron, reactions = system.read(CRON), system.read(REACTIONS)
    assert system.planes.ids(cron) == system.planes.ids(reactions) == []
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
        assert system.planes.ids(system.read(CRON)) == []


class Seen(nu.Shape):
    """What a cell notes when it runs."""

    pid = kv.IntRef.slot()


#: Notes in a file in which process it is built, and watches what ``/a`` notes.
CHANGE = """
import os
from pathlib import Path

from nuspace.cell import Cell
from nuspace_std.state import state
from tests.nuspace_std.test_sys import Seen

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
            for shape in (Space, State)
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
    made = init_space() >> init_sys() >> cells >> wakes("b") >> wakes("c")
    often = every(Cell.from_path("/a"), 0.1)
    program = made >> often >> nu.Race(run(CTL), waits("b") >> waits("c"))
    around = nu.With(server(redis), stores, rules(presets), pool(stores, spares=2))
    pids = nu.List.of(*(kv.atomic(noted(name)) for name in "abc"))
    ((ran, runs), _) = await nu.arun(
        nu.With(around, body=nu.let(lambda _: nu.Tuple.of(pids, runs_of(CRON).count()), _=program))
    )
    assert (ran, runs) == ([os.getpid()] * 3, 1)
    built = {int((tmp_path / name).read_text()) for name in "bc"}
    assert len(built) == 1
    assert os.getpid() not in built
