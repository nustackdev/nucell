"""``/sys/reactions``: a change wakes a cell."""

from __future__ import annotations

import pytest
from sys_model import Sys, gated

import nu
import nustd.kv as kv
from nucell.cell import Cell
from nucell.errors import Exists, Missing, Refused
from nucell.run import Run, runs_of
from nucell.spec import find_spec
from nucell_std.state import state
from nucell_std.sys import init_sys
from nucell_std.sys.ctl import start
from nucell_std.sys.reactions import REACTIONS, add, reaction, remove


pytestmark = pytest.mark.timeout(60)


class Inbox(nu.Shape):
    """What a test changes, in the State of a cell."""

    count = kv.IntRef.slot()


#: A change in the State of ``/chat``, as somebody would write it.
CHAT = """
import nu
import nustd.kv as kv
from nucell.cell import Cell
from nucell_std.state import state


class Inbox(nu.Shape):
    count = kv.IntRef.slot()


change = state(Inbox, Cell.from_path("/chat")).count.on_change()
"""


def watch(what):
    """A watch of the cell ``/chat``, as source."""
    return f"from nucell.cell import Cell\nchange = Cell.from_path('/chat').{what}()"


class Reactions(Sys):
    """A system with ``/chat``, which changes, and ``/indexer``, which is woken."""

    def __init__(self, parents):
        super().__init__(parents, init_sys())
        self.chat = self.does("chat", nu.Noop())
        self.indexer = self.does("indexer", nu.Noop())

    def child(self, name):
        return self.read(REACTIONS / name)

    async def watches(self, name):
        """Wait until the reaction ``name`` watches."""
        cell = self.child(name)
        await self.until(lambda: self.parents.exits(cell)[-1:] == [None])
        # Its Run begins a moment before its program does. What is asked for later runs later.
        await self.caught_up()
        return cell

    async def changes(self, times=1):
        count = state(Inbox, self.chat).count
        for _ in range(times):
            await self.do(kv.atomic(count.set(count.fallback(0) + 1)))


@pytest.fixture
def system(parents):
    return Reactions(parents)


async def test_a_change_wakes_the_cell_each_time(system):
    system.read(add("mail", change=CHAT, wake=system.indexer))
    with system.opens():
        mail = await system.watches("mail")
        for n in (1, 2, 3):
            await system.changes()
            await system.asked(system.indexer, n)
            await system.went(system.indexer, *["ok"] * n)
        assert system.tried(system.indexer, "by") == [mail] * 3
        # ``ctl`` runs the cell, and not the reaction.
        parents = {
            system.read(Run.from_id(id).parent()) for id in system.parents.ids(system.indexer)
        }
        assert parents.isdisjoint(system.parents.ids(mail))


async def test_it_is_a_child_with_the_spec_and_starts_when_it_is_added(system):
    with system.opens():
        await system.went(system.read(REACTIONS), None)
        await system.do(add("mail", change=CHAT, wake=system.indexer))
        mail = await system.watches("mail")
        await system.changes()
        await system.asked(system.indexer, 1)
    assert system.read(Cell.from_id(mail).spec) == "nucell_std.reaction"
    assert system.read(REACTIONS.children().to_list()) == [mail]
    assert find_spec("nucell_std.reaction").body is reaction
    # Its Run is a child of the one of ``/sys/reactions``.
    (id,) = system.parents.ids(mail)
    assert system.read(Run.from_id(id).parent().cell) == system.read(REACTIONS)


CHANGES = {
    "on_change": lambda chat: chat.set_attribute("n", 1),
    "on_children_change": lambda chat: chat.append(Cell.from_path("/new")),
    "on_entry_change": lambda chat: Cell.from_path("/new").append(chat),
}


@pytest.mark.parametrize("what", CHANGES)
async def test_a_cell_and_its_children_can_be_watched_too(system, what):
    system.does("new", nu.Noop())
    system.read(add("mail", change=watch(what), wake=system.indexer))
    with system.opens():
        await system.watches("mail")
        await system.do(CHANGES[what](Cell.from_id(system.chat)))
        await system.went(system.indexer, "ok")


async def test_a_burst_while_the_cell_runs_gives_one_more_run(system):
    slow = system.does("slow", gated())
    system.read(add("mail", change=CHAT, wake=slow))
    with system.opens():
        await system.watches("mail")
        await system.changes()
        await system.went(slow, None)
        await system.changes(5)
        await system.asked(slow, 6)
        await system.open(slow)
        await system.went(slow, "ok", None)
        await system.open(slow)
        await system.is_(slow, "done")
        assert system.parents.exits(slow) == ["ok", "ok"]


async def test_a_change_while_the_system_is_off_starts_nothing(system):
    system.read(add("mail", change=CHAT, wake=system.indexer))
    await system.changes()
    for n in range(2):
        with system.opens() as task:
            await system.watches("mail")
            assert system.asks(system.indexer) == n
            await system.changes()
            await system.asked(system.indexer, n + 1)
            await system.closes(task)
        await system.changes()


async def test_one_that_is_removed_ends_and_leaves_its_name(system):
    system.read(
        add("mail", change=CHAT, wake=system.indexer) >> add("other", change=CHAT, wake=system.chat)
    )
    with system.opens():
        mail, other = await system.watches("mail"), await system.watches("other")
        await system.do(remove("mail"))
        await system.went(mail, "cancelled")
        await system.changes()
        await system.asked(system.chat, 1)
        assert system.asks(system.indexer) == 0
        assert system.parents.exits(other) == [None]
        # The cell is still there, but nowhere.
        assert system.read(Cell.from_id(mail).exists())
        assert system.read(Cell.from_id(mail).path().fallback(None)) is None
        await system.do(add("mail", change=CHAT, wake=system.indexer))
        await system.watches("mail")
        await system.changes()
        await system.asked(system.indexer, 1)


async def test_a_mistake_shows_in_its_run_and_the_others_go_on(system):
    bad = {"text": "change = nope", "place": CHAT.replace("/chat", "/nowhere")}
    for name, change in bad.items():
        system.read(add(name, change=change, wake=system.indexer))
    system.read(add("mail", change=CHAT, wake=system.indexer))
    with system.opens():
        await system.watches("mail")
        await system.changes()
        await system.asked(system.indexer, 1)
        for name, why in {"text": "nope", "place": "nowhere"}.items():
            failed = runs_of(system.child(name)).first()
            await system.until(
                lambda run=failed: system.read(Run.from_id(run).error.fallback(None))
            )
            assert why in system.read(Run.from_id(failed).error)


def test_what_cannot_be_added_or_removed_is_refused(system):
    system.read(add("mail", change=CHAT, wake=system.indexer))
    with pytest.raises(Exists):
        system.read(add("mail", change=CHAT, wake=system.indexer))
    with pytest.raises(Refused):
        system.read(add("no slug", change=CHAT, wake=system.indexer))
    with pytest.raises(Missing):
        system.read(remove("nope"))
    with pytest.raises(Missing, match="nope"):
        system.read(add("other", change=CHAT, wake=Cell.from_path("/nope")))
    system.read(REACTIONS.detach())
    with pytest.raises(Missing):
        system.read(add("other", change=CHAT, wake=system.indexer))


async def test_what_is_given_may_be_a_term(system):
    class Given(nu.Shape):
        name = nu.StrRef.slot()
        change = nu.StrRef.slot()
        wake = nu.StrRef.slot()

    given = {"name": "mail", "change": CHAT, "wake": Cell.from_path("/indexer")}
    added = add(Given.name, change=Given.change, wake=Given.wake)
    system.read(nu.let(Given, added, **given))
    with system.opens():
        await system.watches("mail")
        await system.changes()
        await system.asked(system.indexer, 1)


def test_a_script_can_add_it_on_every_start(system):
    mail = REACTIONS / "mail"
    added = nu.IfDo(mail.exists().not_(), add("mail", change=CHAT, wake=system.indexer))
    system.read(added >> added)
    assert system.read(REACTIONS.children().count()) == 1


async def test_the_cell_may_move_after_it_was_added(system):
    system.read(add("mail", change=CHAT, wake=Cell.from_path("/indexer")))
    system.read(
        Cell.from_id(system.chat).append(system.indexer)
        >> Cell.from_id(system.indexer).set_name("other")
    )
    with system.opens():
        await system.watches("mail")
        await system.changes()
        await system.asked(system.indexer, 1)


async def test_the_spec_works_anywhere(system):
    change = state(Inbox, system.chat).count.on_change()
    here = system.does("here", reaction(change, Cell.from_path("/indexer")))
    with system.opens():
        await system.do(start(here))
        await system.went(here, None)
        await system.caught_up()
        await system.changes()
        await system.asked(system.indexer, 1)


async def test_one_that_is_woken_can_be_started_too(system):
    system.read(add("mail", change=CHAT, wake=system.indexer) >> start(system.indexer))
    with system.opens():
        await system.went(system.indexer, "ok")
        await system.watches("mail")
        await system.changes()
        await system.went(system.indexer, "ok", "ok")
