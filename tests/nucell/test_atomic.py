"""All or nothing: one op, several in one ``atomic``, and what a failure takes with it."""

from __future__ import annotations

import pytest
from model import Labels

import nu
import nustd.kv as kv
from nucell.cell import Cell, Cells, add, make
from nucell.errors import Exists, Missing, NucellError, Refused
from nucell.store import ROOT, Store, init_store


TEAM, IDEAS, HELPER = (Cell.from_path(p) for p in ("/team", "/team/ideas", "/team/helper"))

#: An op of each kind that goes through on ``/team`` with ``ideas`` and ``helper``.
GOOD = {
    "make": make(),
    "add": add(TEAM, "new", cls=["web"], attributes={"size": 1}, first=True),
    "before": TEAM.before(IDEAS),
    "detach": IDEAS.detach(),
    "set_name": IDEAS.set_name("new"),
    "set_class": IDEAS.set_class(["web"]),
    "set_attributes": IDEAS.set_attributes({"size": 1}),
    "set_attribute": IDEAS.set_attribute("size", 1),
    "remove_attribute": HELPER.remove_attribute("icon"),
    "add with a spec": add(TEAM, "new", spec="x.spec", version="1", args="{}"),
    "set_content": IDEAS.set_content("x.spec", "1", "{}"),
    "make with a spec": make("new", cls=["web"], spec="x.spec", version="1"),
    "clone": TEAM.clone(into=Labels.ids["copy"], subtree=True),
    "append": Cell.from_id(ROOT).append(IDEAS, TEAM),
    "after": IDEAS.after(HELPER, IDEAS),
    "replace_with": IDEAS.replace_with(HELPER),
    "replace_children": TEAM.replace_children(HELPER),
    "add_class": TEAM.children().add_class("web"),
    "wrap_all": Cells.of(IDEAS).wrap_all(HELPER),
    "unwrap": kv.atomic(add(IDEAS, "deep") >> Cells.of(IDEAS / "deep").unwrap()),
}

#: Refusals that leave the names in ``GOOD`` alone, some of them after the op has begun to write.
BAD = {
    "missing": (Cell.from_id("nope").detach(), Missing),
    "exists": (add(ROOT, "team"), Exists),
    "refused": (HELPER.set_attributes({"fine": 1, "id": 1}), Refused),
    "refused among many": (Cell.from_id(ROOT).append(TEAM, ROOT), Refused),
    "refused content": (add(TEAM, "fine", spec="x.spec", version="1", args=5), Refused),
}


@pytest.fixture(autouse=True)
async def icon(system, ids):
    await system.run(Cell.from_id(ids["helper"]).set_attribute("icon", "bot"))


SEVERAL = kv.atomic(add(TEAM, "new") >> IDEAS.detach() >> HELPER.set_name("ideas"))


@pytest.mark.parametrize("op", [*GOOD.values(), SEVERAL], ids=[*GOOD, "several"])
async def test_an_op_that_breaks_anywhere_writes_nothing(traced, op):
    """The store breaks at the first call of the op, then at the second, and so on to the last."""
    helper = add(TEAM, "helper", attributes={"icon": "bot"})
    traced.trace(add(ROOT, "team") >> add(TEAM, "ideas") >> helper)
    before = await traced.stored()
    for call in range(1, 1000):
        try:
            traced.trace(op, break_at=call)
            break
        except Exception:
            assert not traced.written
        if call % 10 == 0:
            assert await traced.stored() == before
    assert call > 5
    assert await traced.stored() != before


@pytest.mark.parametrize("bad", BAD)
@pytest.mark.parametrize("good", GOOD)
async def test_a_refused_op_takes_those_beside_it_along(system, good, bad):
    good, (bad, error) = GOOD[good], BAD[bad]
    for together in (good >> bad, bad >> good, kv.atomic(good) >> kv.atomic(kv.atomic(bad))):
        await system.refused(kv.atomic(together), error)


async def test_ops_in_one_atomic_all_land(system):
    await system.run(kv.atomic(add(TEAM, "new") >> (TEAM / "new").append(IDEAS) >> HELPER.detach()))
    assert await system.tree() == {"team": {"new": {"ideas": {}}}}


async def test_ops_on_their_own_land_one_by_one(system):
    with pytest.raises(Exists):
        await system.run(add(ROOT, "a") >> add(ROOT, "team") >> add(ROOT, "b"))
    assert list(await system.tree()) == ["team", "a"]


async def test_an_op_sees_what_was_written_before_it_in_the_same_atomic(system):
    count = nu.Str("n") + nu.str(Store.cells.len())
    await system.run(kv.atomic(add(ROOT, count) >> add(ROOT, count) >> TEAM.set_name("old")))
    assert list(await system.tree()) == ["old", "n4", "n5"]


async def test_a_name_can_be_passed_on_in_one_atomic(system):
    swap = IDEAS.set_name("tmp") >> HELPER.set_name("ideas")
    await system.run(kv.atomic(swap >> (TEAM / "tmp").set_name("helper")))
    assert await system.tree() == {"team": {"helper": {}, "ideas": {}}}


# --- caught errors ---


async def test_an_error_caught_around_the_atomic_lets_the_program_go_on(system):
    failing = kv.atomic(add(ROOT, "lost") >> Cell.from_id("nope").detach())
    await system.run(nu.TryCatch(failing, catch=add(ROOT, "after")))
    assert list(await system.tree()) == ["team", "after"]


@pytest.mark.parametrize("bad", BAD)
async def test_an_error_caught_inside_still_loses_the_whole_atomic(system, bad):
    caught = nu.TryCatch(BAD[bad][0], catch=nu.Noop())
    before = await system.stored()
    with pytest.raises(Exception, match="nothing of it is kept") as raised:
        await system.run(kv.atomic(add(ROOT, "lost") >> caught >> add(ROOT, "lost-too")))
    assert isinstance(raised.value.__cause__, BAD[bad][1])
    assert await system.stored() == before


async def test_one_except_catches_every_refusal(system):
    for op, _ in BAD.values():
        with pytest.raises(NucellError):
            await system.run(op)


async def test_an_error_that_is_not_ours_loses_the_atomic_too(system):
    for good in GOOD.values():
        stop = nu.Raise("stop", exc_cls=ZeroDivisionError)
        await system.refused(kv.atomic(good >> stop), ZeroDivisionError, "stop")


async def test_init_store_can_be_part_of_an_atomic(open_store):
    with open_store("memory") as system:
        with pytest.raises(Missing):
            await system.run(
                kv.atomic(init_store() >> add(ROOT, "a") >> Cell.from_id("nope").detach())
            )
        assert not await system.run(kv.atomic(Store.cells.exists()))
        await system.run(kv.atomic(init_store() >> add(ROOT, "a")))
        assert await system.tree() == {"a": {}}


# --- loops and let ---


async def test_ops_run_in_a_loop(system):
    await system.run(nu.ForRangeDo(0, 5, lambda n: add(TEAM, nu.Str("n") + nu.str(n), first=True)))
    names = ["n4", "n3", "n2", "n1", "n0", "ideas", "helper"]
    assert list((await system.tree())["team"]) == names


async def test_a_loop_in_an_atomic_is_all_or_nothing(system):
    out = TEAM.children().each(lambda c: Cell.from_id(ROOT).append(c))
    await system.refused(kv.atomic(out >> Cell.from_id("nope").detach()), Missing)
    taken = TEAM.children().each(lambda c: c.set_name("same"))
    await system.refused(kv.atomic(taken), Exists, "the name same is taken")
    await system.run(kv.atomic(out))
    assert await system.tree() == {"team": {}, "ideas": {}, "helper": {}}


async def test_ops_take_what_a_let_holds(system, ids):
    def body(cell, name):
        inner = nu.let(lambda cell: Cell.from_id(cell).set_class(["inner"]), cell=ids["helper"])
        return Cell.from_id(cell).set_name(name) >> inner >> Cell.from_id(ROOT).prepend(cell)

    await system.run(kv.atomic(nu.let(body, cell=IDEAS, name=nu.Str("moved"))))
    assert await system.tree() == {"moved": {}, "team": {"helper": {}}}
    assert await system.run(HELPER.cls) == ["inner"]


async def test_nested_lets_do_not_mix_up_the_arguments_of_ops(system):
    """Every op holds its arguments under the same names, so one inside another must not see them."""

    def twice(cell, parent):
        return (
            add(parent, "x", attributes=nu.Dict.of(at=Cell.from_id(cell).name))
            >> Cell.from_id(cell).detach()
        )

    await system.run(nu.let(twice, cell=IDEAS, parent=HELPER))
    assert await system.tree() == {"team": {"helper": {"x": {}}}}
    assert await system.run((HELPER / "x").attributes) == {"at": "ideas"}
