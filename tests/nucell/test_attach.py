"""Where a cell is: placing one or many, taking them out, and one parent around many."""

from __future__ import annotations

import pytest

import nu
import nustd.kv as kv
from nucell.cell import Cell, add, attach, detach, edit, make, ops
from nucell.errors import Exists, Missing, Refused
from nucell.store import ROOT, Store


@pytest.fixture
async def abc(system):
    """``a``, ``b`` and ``c`` under root, and ``x`` with one cell in it. By name."""
    ids = {name: await system.made(add, ROOT, name) for name in "abcx"}
    return ids | {"in-x": await system.made(add, ids["x"], "in-x")}


def told(ids, place):
    """``place`` with ids for names."""
    return {side: ids.get(cell, cell) for side, cell in place.items()}


# --- moving ---


async def test_attach_puts_a_detached_cell_under_a_parent(system, ids):
    stored, loose = await system.stored(), await system.made(make)
    await system.run(edit(loose, name="loose") >> attach(loose, ids["team"]))
    stored["cells"][loose] = {"name": "loose", "cls": [], "attributes": {}}
    stored["entries"][loose] = {"children": []}
    stored["entries"][ids["team"]]["children"].append(loose)
    stored["indexes"]["parents"][loose] = ids["team"]
    stored["indexes"]["by_name"][loose] = {"ids": {}}
    stored["indexes"]["by_name"][ids["team"]]["ids"]["loose"] = loose
    assert await system.stored() == stored


async def test_moving_a_cell_brings_its_subtree(system, ids):
    other = await system.made(add, ROOT, "other")
    await system.run(add(ids["ideas"], "deep") >> attach(ids["team"], other))
    assert await system.tree() == {"other": {"team": {"ideas": {"deep": {}}, "helper": {}}}}


async def test_moving_a_cell_changes_its_entry_and_not_the_cell(system, ids):
    stored, ideas = await system.stored(), ids["ideas"]
    await system.run(attach(ideas, ROOT))
    stored["entries"][ids["team"]]["children"].remove(ideas)
    del stored["indexes"]["by_name"][ids["team"]]["ids"]["ideas"]
    stored["entries"][ROOT]["children"].append(ideas)
    stored["indexes"]["by_name"][ROOT]["ids"]["ideas"] = ideas
    stored["indexes"]["parents"][ideas] = ROOT
    assert await system.stored() == stored


async def test_a_name_is_free_again_once_its_cell_has_moved_away(system, ids):
    await system.run(attach(ids["ideas"], ROOT) >> add(ids["team"], "ideas"))
    assert await system.tree() == {"team": {"helper": {}, "ideas": {}}, "ideas": {}}


# --- places ---


@pytest.mark.parametrize(
    ("cell", "place", "order"),
    [
        ("a", {}, "bcxa"),
        ("x", {}, "abcx"),
        ("c", {"first": True}, "cabx"),
        ("a", {"first": True}, "abcx"),
        ("a", {"first": False}, "bcxa"),
        ("c", {"before": "a"}, "cabx"),
        ("a", {"before": "c"}, "bacx"),
        ("a", {"before": "b"}, "abcx"),
        ("a", {"after": "x"}, "bcxa"),
        ("x", {"after": "a"}, "axbc"),
        ("b", {"after": "a"}, "abcx"),
        ("in-x", {}, ["a", "b", "c", "x", "in-x"]),
        ("in-x", {"first": True}, ["in-x", "a", "b", "c", "x"]),
        ("in-x", {"before": "b"}, ["a", "in-x", "b", "c", "x"]),
        ("in-x", {"after": "b"}, ["a", "b", "in-x", "c", "x"]),
    ],
)
async def test_attach_puts_the_cell_last_or_where_it_is_told(system, abc, cell, place, order):
    await system.run(attach(abc[cell], ROOT, **told(abc, place)))
    assert list(await system.tree()) == list(order)


async def test_first_works_under_a_parent_with_no_children(system, abc):
    await system.run(attach(abc["a"], abc["in-x"], first=True))
    assert await system.tree() == {"b": {}, "c": {}, "x": {"in-x": {"a": {}}}}


@pytest.mark.parametrize("op", [attach, add])
@pytest.mark.parametrize(
    "place",
    [
        {"first": True, "before": "c"},
        {"first": False, "after": "c"},
        {"before": "c", "after": "c"},
        {"first": True, "before": "c", "after": "c"},
    ],
)
def test_more_than_one_place_is_an_error_at_build(op, place):
    with pytest.raises(TypeError, match=f"^a cell has one place, not both {' and '.join(place)}$"):
        op("a", "b", **place)


@pytest.mark.parametrize("side", ["before", "after"])
@pytest.mark.parametrize("sibling", ["a", "in-x", ROOT, "loose"])
async def test_a_place_is_next_to_another_child_of_the_parent(system, abc, side, sibling):
    abc["loose"] = await system.made(make)
    at = abc.get(sibling, sibling)
    reason = f"^{at} is not another child of root$"
    await system.refused(attach(abc["a"], ROOT, **{side: at}), Refused, reason)


@pytest.mark.parametrize("side", ["before", "after"])
async def test_thousands_of_inserts_in_one_gap_stay_in_order(system, side):
    count = 2000
    left, right = [await system.made(add, ROOT, name) for name in ("left", "right")]
    place = {"before": right} if side == "before" else {"after": left}

    def insert(number):
        return add(ROOT, nu.Str("n") + nu.str(number), **place)

    await system.run(kv.atomic(nu.ForRangeDo(0, count, insert)))
    middle = [f"n{number}" for number in range(count)]
    if side == "after":
        middle.reverse()
    assert list(await system.tree()) == ["left", *middle, "right"]


async def test_two_cells_can_be_swapped_many_times(system, abc):
    a, b, c = abc["a"], abc["b"], abc["c"]
    swap = attach(b, ROOT, before=a) >> attach(a, ROOT, before=b)
    ends = attach(c, ROOT, first=True) >> attach(c, ROOT)
    await system.run(kv.atomic(nu.ForRangeDo(0, 300, lambda _: swap >> ends)))
    assert list(await system.tree()) == ["a", "b", "x", "c"]


# --- detaching ---


async def test_detach_takes_out_the_entry_and_leaves_the_cell(system, ids):
    stored, team = await system.stored(), ids["team"]
    await system.run(detach(team))
    stored["entries"][ROOT]["children"].remove(team)
    del stored["indexes"]["by_name"][ROOT]["ids"]["team"]
    del stored["indexes"]["parents"][team]
    stored["indexes"]["detached"][team] = True
    assert await system.stored() == stored
    assert await system.tree() == {}


async def test_detaching_a_detached_cell_changes_nothing(system, ids):
    await system.run(detach(ids["team"]))
    stored = await system.stored()
    await system.run(detach(ids["team"]))
    assert await system.stored() == stored


async def test_attaching_a_detached_cell_again_brings_back_the_subtree(system, ids):
    stored = await system.stored()
    await system.run(detach(ids["team"]) >> attach(ids["team"], ROOT))
    assert await system.stored() == stored


async def test_the_name_of_a_detached_cell_is_free(system, ids):
    await system.run(detach(ids["ideas"]) >> add(ids["team"], "ideas"))
    assert await system.tree() == {"team": {"helper": {}, "ideas": {}}}
    reason = f"^the name ideas is taken in {ids['team']}$"
    await system.refused(attach(ids["ideas"], ids["team"]), Exists, reason)


async def test_a_detached_subtree_is_changed_like_any_other(system, ids):
    team, ideas, helper = ids.values()
    await system.run(detach(team))
    await system.run(attach(helper, ideas) >> add(team, "new", first=True) >> edit(ideas, name="i"))
    await system.refused(attach(team, helper), Refused, "is inside")
    await system.refused(edit(ideas, name="new"), Exists, "is taken")
    assert await system.tree() == {}
    await system.run(attach(team, ROOT))
    assert await system.tree() == {"team": {"new": {}, "i": {"helper": {}}}}


async def test_a_cell_can_move_out_of_a_detached_subtree(system, ids):
    await system.run(detach(ids["team"]) >> attach(ids["ideas"], ROOT))
    assert await system.tree() == {"ideas": {}}
    assert set((await system.stored())["indexes"]["detached"]) == {ids["team"]}


# --- refusals ---


async def test_root_is_never_attached_or_detached(system, ids):
    await system.run(edit(ROOT, name="home"))
    await system.refused(attach(ROOT, ids["team"]), Refused, "^root can't be attached$")
    await system.refused(detach(ROOT), Refused, "^root can't be detached$")


async def test_a_cell_never_goes_inside_itself(system, ids):
    team, ideas = ids["team"], ids["ideas"]
    deep = await system.made(add, ideas, "deep")
    for parent in (team, ideas, deep):
        reason = f"^cell {parent} is inside {team}$"
        await system.refused(attach(team, parent), Refused, reason)


async def test_a_cycle_is_found_from_any_depth(system):
    def deeper(at):
        return nu.ForRangeDo(0, 100, lambda _: add(at, "in", into=at))

    await system.run(kv.atomic(nu.let(deeper, at=ROOT)))
    top, bottom = [await system.run(Cell.from_path("/in" * depth)) for depth in (1, 100)]
    await system.refused(attach(top, bottom), Refused, f"^cell {bottom} is inside {top}$")
    await system.run(detach(top))
    await system.refused(attach(top, bottom), Refused, f"^cell {bottom} is inside {top}$")


async def test_a_taken_name_is_refused_wherever_the_cell_comes_from(system, ids):
    team = ids["team"]
    loose, placed = await system.made(make), await system.made(add, ROOT, "ideas")
    await system.run(edit(loose, name="ideas"))
    for cell in (loose, placed):
        reason = f"^the name ideas is taken in {team}$"
        await system.refused(attach(cell, team), Exists, reason)
        await system.refused(attach(cell, team, before=ids["helper"]), Exists, reason)


async def test_a_detached_cell_that_lost_its_name_needs_one_to_come_back(system, ids):
    team = ids["team"]
    await system.run(detach(team) >> edit(team, name=None))
    await system.refused(attach(team, ROOT), Refused, f"^cell {team} has no name$")
    assert await system.run(Cell.from_id(team).children().count()) == 2
    assert await system.run(kv.atomic(Store.cells[team].name.exists())) is False


# --- many at once ---


@pytest.fixture
async def rows(system):
    """``a`` to ``d`` under root, ``x`` with ``p`` and ``q`` in it, and ``loose``, detached. By name."""
    ids = {name: await system.made(add, ROOT, name) for name in "abcdx"}
    ids |= {name: await system.made(add, ids["x"], name) for name in "pq"}
    return ids | {"loose": await system.made(make, "loose"), "root": ROOT}


def written(tree):
    """A tree in one line, as ``a b x(p q)``."""
    return " ".join(f"{name}({written(below)})" if below else name for name, below in tree.items())


@pytest.mark.parametrize(
    ("op", "at", "cells", "after"),
    [
        ("append", "root", "a loose p", "b c d x(q) a loose p"),
        ("append", "root", "c a", "b d x(p q) c a"),
        ("append", "root", "x", "a b c d x(p q)"),
        ("append", "root", "", "a b c d x(p q)"),
        ("append", "x", "d a", "b c x(p q d a)"),
        ("append", "a", "x p", "a(x(q) p) b c d"),
        ("append", "a", "p x", "a(p x(q)) b c d"),
        ("append", "loose", "a b", "c d x(p q)"),
        ("prepend", "root", "loose c", "loose c a b d x(p q)"),
        ("prepend", "root", "b a", "b a c d x(p q)"),
        ("prepend", "a", "q", "a(q) b c d x(p)"),
        ("before", "c", "d a", "b d a c x(p q)"),
        ("before", "c", "c", "a b c d x(p q)"),
        ("before", "c", "c a", "b c a d x(p q)"),
        ("before", "c", "b", "a b c d x(p q)"),
        ("before", "b", "a b d", "a b d c x(p q)"),
        ("before", "p", "x", None),
        ("before", "p", "a q", "b c d x(a q p)"),
        ("after", "b", "d a", "b d a c x(p q)"),
        ("after", "b", "b", "a b c d x(p q)"),
        ("after", "b", "c b", "a c b d x(p q)"),
        ("after", "b", "d b a c", "d b a c x(p q)"),
        ("after", "x", "p", "a b c d x(q) p"),
        ("replace_with", "b", "loose d", "a loose d c x(p q)"),
        ("replace_with", "b", "loose b", "a loose b c d x(p q)"),
        ("replace_with", "b", "b", "a b c d x(p q)"),
        ("replace_with", "b", "", "a c d x(p q)"),
        ("replace_with", "x", "q p", "a b c d q p"),
        ("replace_with", "p", "x", None),
        ("replace_children", "x", "a q", "b c d x(a q)"),
        ("replace_children", "x", "", "a b c d x"),
        ("replace_children", "root", "q a", "q a"),
        ("replace_children", "a", "x p", "a(x(q) p) b c d"),
    ],
)
async def test_many_go_in_side_by_side_in_the_order_given(system, rows, op, at, cells, after):
    term = getattr(Cell.from_id(rows[at]), op)(*(rows[cell] for cell in cells.split()))
    if after is None:
        await system.refused(term, Refused, "is inside")
    else:
        await system.run(term)
        assert written(await system.tree()) == after


async def test_what_is_replaced_is_detached_with_all_inside_it(system, rows):
    await system.run(Cell.from_id(rows["x"]).replace_with(rows["loose"]))
    assert set((await system.stored())["indexes"]["detached"]) == {rows["x"]}
    assert (await system.stored())["entries"][rows["x"]]["children"] == [rows["p"], rows["q"]]


async def test_cells_come_as_cells_ids_streams_and_lists(system, rows):
    x, loose = Cell.from_path("/x"), Cell.from_id(rows["loose"])
    await system.run(loose.append(x.children(), Cell.from_path("/b"), [rows["a"]], nu.List.of(x)))
    assert written(await system.tree()) == "c d"
    await system.run(Cell.from_id(ROOT).prepend(loose))
    assert written(await system.tree()) == "loose(p q b a x) c d"


async def test_a_cell_given_twice_goes_where_it_is_last(system, rows):
    await system.run(Cell.from_id(ROOT).append(rows["a"], rows["b"], [rows["a"]]))
    assert written(await system.tree()) == "c d x(p q) b a"


async def test_a_stream_is_read_to_its_end_before_anything_moves(system, rows):
    root = Cell.from_id(ROOT)
    await system.run(kv.atomic(Cell.from_id(rows["loose"]).append(root.children())))
    assert await system.tree() == {}
    assert len((await system.stored())["entries"][rows["loose"]]["children"]) == 5


async def test_names_are_checked_on_how_a_change_ends(system, rows):
    new = await system.made(make, "b")
    await system.run(Cell.from_id(rows["b"]).replace_with(new))
    assert written(await system.tree()) == "a b c d x(p q)"
    inner = await system.made(add, rows["x"], "x")
    await system.run(Cell.from_id(rows["x"]).replace_with(inner))
    await system.run(Cell.from_id(ROOT).replace_children(rows["b"], rows["x"]))
    assert written(await system.tree()) == "b x(p q)"
    for cells in ([new], [rows["a"], new]):
        await system.refused(Cell.from_id(ROOT).append(*cells), Exists, "^the name b is taken")
    two = [await system.made(make, "two") for _ in "ab"]
    await system.refused(Cell.from_id(ROOT).append(*two), Exists, "^the name two is taken in root$")


async def test_what_can_not_be_placed_is_refused(system, rows):
    a, nameless = Cell.from_id(rows["a"]), await system.made(make)
    loose = Cell.from_id(rows["loose"])
    await system.refused(loose.append(rows["b"], ROOT), Refused, "^root can't be attached$")
    await system.refused(a.append(rows["b"], nameless), Refused, f"^cell {nameless} has no name$")
    await system.refused(a.append(a), Refused, "is inside")
    await system.refused(a.append(rows["b"], None), Missing, "^no cell None$")
    await system.refused(a.append([rows["b"], "nope"]), Missing, "^no cell nope$")
    nowhere = Cell.from_path("/nope")
    await system.refused(a.append(rows["b"], nowhere), Missing, "at /nope: no nope in root$")
    for beside in (rows["loose"], ROOT):
        for op in ("before", "after", "replace_with"):
            for cells in ([rows["a"]], []):
                term = getattr(Cell.from_id(beside), op)(*cells)
                await system.refused(term, Refused, f"^cell {beside} has no parent, so nothing")


async def test_detach_takes_many(system, rows):
    await system.run(ops.detach(Cell.from_id(rows["x"]).children()))
    await system.run(ops.detach([rows["a"], rows["loose"], rows["x"]]))
    await system.run(ops.detach([]))
    assert written(await system.tree()) == "b c d"
    await system.refused(ops.detach([rows["b"], ROOT]), Refused, "^root can't be detached$")


# --- around many ---


@pytest.mark.parametrize(
    ("cells", "parent", "after"),
    [
        ("b d", "loose", "a loose(b d) c x(p q)"),
        ("d b", "loose", "a c loose(d b) x(p q)"),
        ("b c", "a", "a(b c) d x(p q)"),
        ("a", "x", "x(p q a) b c d"),
        ("b p a", "x", "x(q b p a) c d"),
        ("x", "p", "a b c d p(x(q))"),
        ("p q", "loose", "a b c d x(loose(p q))"),
        ("x p", "loose", "a b c d loose(x(q) p)"),
        ("", "loose", "a b c d x(p q)"),
        ("a b", "a", None),
        ("p", "x", None),
        ("p x", "loose", None),
        ("a", "root", None),
        ("loose", "a", None),
    ],
)
async def test_wrap_all_puts_one_parent_around_many(system, rows, cells, parent, after):
    term = ops.wrap_all([rows[cell] for cell in cells.split()], rows[parent])
    if after is None:
        await system.refused(term, Refused)
    else:
        await system.run(term)
        assert written(await system.tree()) == after


async def test_the_parent_around_a_cell_can_have_its_name(system, rows):
    box = await system.made(make, "b")
    await system.run(ops.wrap_all(rows["b"], box))
    assert written(await system.tree()) == "a b(b) c d x(p q)"
    await system.run(ops.unwrap(rows["b"]))
    assert written(await system.tree()) == "a b c d x(p q)"
    assert set((await system.stored())["indexes"]["detached"]) == {box, rows["loose"]}


async def test_unwrap_puts_all_children_where_the_parent_was(system, rows):
    after = add(ROOT, "last") >> add(rows["p"], "deep")
    await system.run(after >> ops.unwrap([rows["q"]]))
    assert written(await system.tree()) == "a b c d p(deep) q last"


async def test_unwrap_takes_many_parents_also_one_in_the_other(system, rows):
    deep = await system.made(add, rows["p"], "deep")
    other = await system.made(add, rows["a"], "x")
    for cells in ([deep, rows["q"], other], [other, rows["q"], deep]):
        with pytest.raises(ZeroDivisionError):
            await system.run(
                kv.atomic(ops.unwrap(cells) >> nu.Raise("no", exc_cls=ZeroDivisionError))
            )
    await system.run(ops.unwrap([deep, rows["q"], other]))
    # ``x`` of ``a`` has the name that another ``x`` gave up.
    assert written(await system.tree()) == "x b c d deep q"


async def test_unwrap_needs_a_place_for_the_children(system, rows):
    await system.run(attach(rows["a"], rows["loose"]))
    for cell, parent in ((rows["b"], ROOT), (rows["a"], rows["loose"])):
        await system.refused(ops.unwrap(cell), Refused, f"^cell {parent} has no parent, so nothing")
    before = await system.stored()
    await system.run(ops.unwrap([rows["loose"], ROOT]) >> ops.unwrap([]))
    assert await system.stored() == before
    await system.run(add(ROOT, "p"))
    await system.refused(ops.unwrap(rows["p"]), Exists, "^the name p is taken in root$")
