"""``/sys/reactions``: a change wakes a cell."""

from __future__ import annotations

import pytest
from sys_model import Sys, gated

import nu
import nustd.kv as kv
from nuspace.cell import Cell, attach, detach, edit, set_attribute
from nuspace.errors import Exists, Missing, Refused
from nuspace.run import Run, runs_of
from nuspace.spec import find_spec
from nuspace_std.state import state
from nuspace_std.sys import init_sys
from nuspace_std.sys.ctl import start
from nuspace_std.sys.reactions import REACTIONS, add, reaction, remove


pytestmark = pytest.mark.timeout(60)


class Inbox(nu.Shape):
    """What a test changes, in the State of a cell."""

    count = kv.IntRef.slot()


#: A change in the State of ``/chat``, as somebody would write it.
CHAT = """
import nu
import nustd.kv as kv
from nuspace.cell import Cell
from nuspace_std.state import state


class Inbox(nu.Shape):
    count = kv.IntRef.slot()


change = state(Inbox, Cell.from_path("/chat")).count.on_change()
"""


def watch(what):
    """A watch of the cell ``/chat``, as source."""
    return f"from nuspace.cell import Cell\nchange = Cell.from_path('/chat').{what}()"


class Reactions(Sys):
    """A space with ``/chat``, which changes, and ``/indexer``, which is woken."""

    def __init__(self, planes):
        super().__init__(planes, init_sys())
        self.chat = self.does("chat", nu.Noop())
        self.indexer = self.does("indexer", nu.Noop())

    def child(self, name):
        return self.read(REACTIONS.at(name))

    async def watches(self, name):
        """Wait until the reaction ``name`` watches."""
        cell = self.child(name)
        await self.until(lambda: self.planes.exits(cell)[-1:] == [None])
        # Its Run begins a moment before its program does. What is asked for later runs later.
        await self.caught_up()
        return cell

    async def changes(self, times=1):
        count = state(Inbox, self.chat).count
        for _ in range(times):
            await self.do(kv.atomic(count.set(count.fallback(0) + 1)))


@pytest.fixture
def space(planes):
    return Reactions(planes)


async def test_a_change_wakes_the_cell_each_time(space):
    space.read(add("mail", change=CHAT, wake=space.indexer))
    with space.opens():
        mail = await space.watches("mail")
        for n in (1, 2, 3):
            await space.changes()
            await space.asked(space.indexer, n)
            await space.went(space.indexer, *["ok"] * n)
        assert space.tried(space.indexer, "by") == [mail] * 3
        # ``ctl`` runs the cell, and not the reaction.
        parents = {space.read(Run.from_id(id).parent()) for id in space.planes.ids(space.indexer)}
        assert parents.isdisjoint(space.planes.ids(mail))


async def test_it_is_a_child_with_the_spec_and_starts_when_it_is_added(space):
    with space.opens():
        await space.went(space.read(REACTIONS), None)
        await space.do(add("mail", change=CHAT, wake=space.indexer))
        mail = await space.watches("mail")
        await space.changes()
        await space.asked(space.indexer, 1)
    assert space.read(Cell.from_id(mail).spec) == "nuspace_std.reaction"
    assert space.read(REACTIONS.children().to_list()) == [mail]
    assert find_spec("nuspace_std.reaction").body is reaction
    # Its Run is a child of the one of ``/sys/reactions``.
    (id,) = space.planes.ids(mail)
    assert space.read(Run.from_id(id).parent().cell) == space.read(REACTIONS)


CHANGES = {
    "on_change": lambda chat: set_attribute(chat, "n", 1),
    "on_children_change": lambda chat: attach(Cell.from_path("/new"), chat),
    "on_entry_change": lambda chat: attach(chat, Cell.from_path("/new")),
}


@pytest.mark.parametrize("what", CHANGES)
async def test_a_cell_and_its_children_can_be_watched_too(space, what):
    space.does("new", nu.Noop())
    space.read(add("mail", change=watch(what), wake=space.indexer))
    with space.opens():
        await space.watches("mail")
        await space.do(CHANGES[what](space.chat))
        await space.went(space.indexer, "ok")


async def test_a_burst_while_the_cell_runs_gives_one_more_run(space):
    slow = space.does("slow", gated())
    space.read(add("mail", change=CHAT, wake=slow))
    with space.opens():
        await space.watches("mail")
        await space.changes()
        await space.went(slow, None)
        await space.changes(5)
        await space.asked(slow, 6)
        await space.open(slow)
        await space.went(slow, "ok", None)
        await space.open(slow)
        await space.is_(slow, "done")
        assert space.planes.exits(slow) == ["ok", "ok"]


async def test_a_change_while_the_space_is_off_starts_nothing(space):
    space.read(add("mail", change=CHAT, wake=space.indexer))
    await space.changes()
    for n in range(2):
        with space.opens() as task:
            await space.watches("mail")
            assert space.asks(space.indexer) == n
            await space.changes()
            await space.asked(space.indexer, n + 1)
            await space.closes(task)
        await space.changes()


async def test_one_that_is_removed_ends_and_leaves_its_name(space):
    space.read(
        add("mail", change=CHAT, wake=space.indexer) >> add("other", change=CHAT, wake=space.chat)
    )
    with space.opens():
        mail, other = await space.watches("mail"), await space.watches("other")
        await space.do(remove("mail"))
        await space.went(mail, "cancelled")
        await space.changes()
        await space.asked(space.chat, 1)
        assert space.asks(space.indexer) == 0
        assert space.planes.exits(other) == [None]
        # The cell is still there, but nowhere.
        assert space.read(Cell.from_id(mail).exists())
        assert space.read(Cell.from_id(mail).path().fallback(None)) is None
        await space.do(add("mail", change=CHAT, wake=space.indexer))
        await space.watches("mail")
        await space.changes()
        await space.asked(space.indexer, 1)


async def test_a_mistake_shows_in_its_run_and_the_others_go_on(space):
    bad = {"text": "change = nope", "place": CHAT.replace("/chat", "/nowhere")}
    for name, change in bad.items():
        space.read(add(name, change=change, wake=space.indexer))
    space.read(add("mail", change=CHAT, wake=space.indexer))
    with space.opens():
        await space.watches("mail")
        await space.changes()
        await space.asked(space.indexer, 1)
        for name, why in {"text": "nope", "place": "nowhere"}.items():
            failed = runs_of(space.child(name)).first()
            await space.until(lambda run=failed: space.read(Run.from_id(run).error.fallback(None)))
            assert why in space.read(Run.from_id(failed).error)


def test_what_cannot_be_added_or_removed_is_refused(space):
    space.read(add("mail", change=CHAT, wake=space.indexer))
    with pytest.raises(Exists):
        space.read(add("mail", change=CHAT, wake=space.indexer))
    with pytest.raises(Refused):
        space.read(add("no slug", change=CHAT, wake=space.indexer))
    with pytest.raises(Missing):
        space.read(remove("nope"))
    with pytest.raises(Missing, match="nope"):
        space.read(add("other", change=CHAT, wake=Cell.from_path("/nope")))
    space.read(detach(REACTIONS))
    with pytest.raises(Missing):
        space.read(add("other", change=CHAT, wake=space.indexer))


async def test_what_is_given_may_be_a_term(space):
    class Given(nu.Shape):
        name = nu.StrRef.slot()
        change = nu.StrRef.slot()
        wake = nu.StrRef.slot()

    given = {"name": "mail", "change": CHAT, "wake": Cell.from_path("/indexer")}
    added = add(Given.name, change=Given.change, wake=Given.wake)
    space.read(nu.let(Given, added, **given))
    with space.opens():
        await space.watches("mail")
        await space.changes()
        await space.asked(space.indexer, 1)


def test_a_script_can_add_it_on_every_start(space):
    mail = REACTIONS.at("mail")
    added = nu.IfDo(mail.exists().not_(), add("mail", change=CHAT, wake=space.indexer))
    space.read(added >> added)
    assert space.read(REACTIONS.children().count()) == 1


async def test_the_cell_may_move_after_it_was_added(space):
    space.read(add("mail", change=CHAT, wake=Cell.from_path("/indexer")))
    space.read(attach(space.indexer, space.chat) >> edit(space.indexer, name="other"))
    with space.opens():
        await space.watches("mail")
        await space.changes()
        await space.asked(space.indexer, 1)


async def test_the_spec_works_anywhere(space):
    change = state(Inbox, space.chat).count.on_change()
    here = space.does("here", reaction(change, Cell.from_path("/indexer")))
    with space.opens():
        await space.do(start(here))
        await space.went(here, None)
        await space.caught_up()
        await space.changes()
        await space.asked(space.indexer, 1)


async def test_one_that_is_woken_can_be_started_too(space):
    space.read(add("mail", change=CHAT, wake=space.indexer) >> start(space.indexer))
    with space.opens():
        await space.went(space.indexer, "ok")
        await space.watches("mail")
        await space.changes()
        await space.went(space.indexer, "ok", "ok")
