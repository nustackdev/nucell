"""Pages of ids, straight from the rows of the store. The only module that reads them by hand.

The walks and lookups of nucell give all there is, in order, as a stream. An explorer needs
a part, the next part, and the newest first. What nucell has no way to ask for is here:

- :func:`first`, :func:`tops`, :func:`words`, :func:`attributes`: the first so many of a row.
- :func:`runs`: a page of runs, newest first, by any mix of state, Spec and cell. Also of all
  runs, which no index lists.
- :func:`newer`: how many runs came after a page was read.
- :func:`icon`: one attribute, without reading the others.
- :func:`on_cells`: a watch on all cells at once.
- :func:`format_of`: which format the store has, asked before anything is made in it.

None opens a snapshot of its own: put ``kv.atomic`` around it. Nothing here writes.
"""

from __future__ import annotations

from heapq import merge
from itertools import takewhile
from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nucell.store import EXITS, GOING, ROOT, Store


if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping


__all__ = [
    "LOOK",
    "NEWER",
    "attributes",
    "first",
    "format_of",
    "icon",
    "levels",
    "newer",
    "on_cells",
    "runs",
    "tops",
    "words",
]


#: The most runs one page looks at, when some of the index it reads don't fit.
LOOK = 1000

#: :func:`newer` counts no further.
NEWER = 50


# --- the first of a row ---


def _keys(ids: Mapping | None, limit: int, *, without: str = "") -> dict:
    """The first ``limit`` of ``ids``, and whether there are more. Reads two past that at most."""
    if ids is None:
        return {"ids": [], "more": False}
    found = [id for id in ids.keys(limit=limit + 1 + bool(without)) if id != without]
    return {"ids": found[:limit], "more": len(found) > limit}


def _ids(by: Mapping, word: str) -> Mapping | None:
    """The ``ids`` that ``by`` has under ``word``. None for a word it never had."""
    row = by.get(word) if word else None
    return None if row is None else row["ids"]


@nu.host
def _First(by: Mapping, word: str, limit: int) -> dict:  # noqa: N802
    return _keys(_ids(by, word), limit)


@nu.host
def _Keys(ids: Mapping, limit: int, without: str) -> dict:  # noqa: N802
    return _keys(ids, limit, without=without)


@nu.host
def _Items(items: Mapping, limit: int) -> dict:  # noqa: N802
    page = _keys(items, limit)
    return {"items": [[name, items[name]] for name in page["ids"]], "more": page["more"]}


@nu.host
def _Levels(limits: dict, children: Mapping, tops: Mapping, others: str) -> dict:  # noqa: N802
    return {
        parent: _keys(tops, limit, without=ROOT)
        if parent == others
        else _keys(_ids(children, parent), limit)
        for parent, limit in limits.items()
    }


def first(by: nu.DictRef, word: nu.StrArg, limit: nu.IntArg) -> nu.Dict:
    """The first ``limit`` ids that ``by`` has under ``word``: ``{"ids", "more"}``.

    ``by`` is a row of ``ids`` for each word: the children of the cells, or an index.
    """
    return nu.Dict(_First(by, word, limit))


def tops(limit: nu.IntArg) -> nu.Dict:
    """The first ``limit`` cells that are a top but not root, as :func:`first` gives them."""
    return nu.Dict(_Keys(Store.indexes.cells.tops, limit, ROOT))


def words(by: nu.DictRef, limit: nu.IntArg) -> nu.Dict:
    """The first ``limit`` words of an index, by the alphabet. Some may have no cell any more."""
    return nu.Dict(_Keys(by, limit, ""))


def attributes(cell: nu.StrArg, limit: nu.IntArg) -> nu.Dict:
    """The first ``limit`` attributes of a cell that is there: ``{"items", "more"}``."""
    return nu.Dict(_Items(Store.cells[cell].attributes, limit))


def levels(limits: nu.DictArg[str, int], others: str) -> nu.Dict:
    """The first children of many cells at once, by cell. Under ``others``: the tops."""
    children, tops = Store.cell_children, Store.indexes.cells.tops
    return nu.Dict(_Levels(limits, children, tops, others))


def icon(cell: nu.StrArg) -> nu.Nu:
    """The attribute ``icon`` of a cell, ``""`` when it has none."""
    return Store.cells[cell].attributes["icon"].fallback("")


# --- runs, newest first ---


class _Runs:
    """The rows of the runs, and which of them a question is about.

    ``asked`` may have a ``parent``, alone, or any of ``cell``, ``state`` and ``spec``. One index
    is read, the one that is likely the shortest, and the rest is looked up run by run. With
    nothing asked there is no such index: the four states are read side by side then.
    """

    def __init__(
        self,
        asked: dict,
        runs: Mapping,
        contents: Mapping,
        children: Mapping,
        by_cell: Mapping,
        by_spec: Mapping,
        by_state: Mapping,
    ) -> None:
        self.runs, self.contents = runs, contents
        self.asked = {what: word for what, word in asked.items() if word}
        state = self.asked.get("state", "")
        if parent := self.asked.pop("parent", None):
            self.lists = {parent: _ids(children, parent)}
        elif cell := self.asked.pop("cell", None):
            self.lists = {cell: _ids(by_cell, cell)}
        elif spec := (state in ("", "ok") and self.asked.pop("spec", None)):
            self.lists = {spec: _ids(by_spec, spec)}
        else:
            self.asked.pop("state", None)
            self.lists = {word: _ids(by_state, word) for word in ([state] if state else _STATES)}
        #: A state lists a run when it gets there, the others when it begins.
        self.by_state = self.lists.keys() <= set(_STATES)

    def when(self, run: str) -> float:
        """The time that the order of the lists goes by."""
        held = self.runs[run]
        ended = held.get("ended_at") if self.by_state else None
        return ended or held["started_at"]

    def fits(self, run: str) -> bool:
        """Whether it is what was asked for, as far as the index doesn't say it."""
        state, spec = self.asked.get("state"), self.asked.get("spec")
        if state and (self.runs[run].get("exit") or GOING) != state:
            return False
        return not spec or (self.contents.get(run) or {}).get("spec") == spec

    def _one(self, name: str, last: str | None, size: int) -> Iterator[tuple[float, str, str]]:
        ids = self.lists[name]
        if ids is None:
            return
        # What is going may have left the list since. Then it starts over, and what is too
        # new is passed over by ``older``.
        at = last if last is not None and last in ids else None
        while True:
            page = list(ids.reversed_keys(limit=size, **({} if at is None else {"before": at})))
            for run in page:
                yield self.when(run), run, name
            if len(page) < size:
                return
            at = page[-1]

    def newest(self, after: dict, size: int) -> Iterator[tuple[float, str, str]]:
        """``(when, run, list)`` from the newest on, or from where a page ended."""
        lists = [self._one(name, after.get("lists", {}).get(name), size) for name in self.lists]
        return merge(*lists, key=lambda found: -found[0])


_STATES = (GOING, *EXITS)


@nu.host
def _Page(asked: dict, after: dict, shown: list, limit: int, *rows: Mapping) -> dict:  # noqa: N802
    of = _Runs(asked, *rows)
    ids: list[str] = []
    lists, when, looked, more = dict(after.get("lists", {})), after.get("when"), 0, False
    since = after.get("since")
    for at, run, name in of.newest(after, limit + 1):
        if len(ids) == limit or looked == LOOK:
            more = True
            break
        looked += 1
        if after and at > after["when"]:
            continue
        lists[name], when, since = run, at, at if since is None else since
        if run not in shown and of.fits(run):
            ids.append(run)
    ended = {"lists": lists, "when": when, "since": since or 0.0} if lists else {}
    return {"ids": ids, "more": more, "looked": looked, "after": ended}


@nu.host
def _Newer(asked: dict, after: dict, shown: list, *rows: Mapping) -> int:  # noqa: N802
    of, since = _Runs(asked, *rows), after.get("since", 0.0)
    count = 0
    fresh = takewhile(lambda found: found[0] > since, of.newest({}, NEWER))
    for looked, (_, run, _) in enumerate(fresh):
        if count == NEWER or looked == LOOK:
            break
        count += run not in shown and of.fits(run)
    return count


def _rows() -> tuple[nu.Nu, ...]:
    by = Store.indexes.runs
    return (
        Store.runs,
        Store.run_content,
        Store.run_children,
        by.by_cell,
        by.by_spec,
        by.by_state,
    )


def runs(
    asked: nu.DictArg[str, str],
    limit: nu.IntArg,
    *,
    after: nu.DictArg[str, object],
    shown: nu.ListArg[str],
) -> nu.Dict:
    """A page of runs, the newest first: ``{"ids", "more", "looked", "after"}``.

    By when they began. Asked for by state, or for all, by when they got into their state:
    a run that ended is as new as its end.

    ``ids`` may be fewer than ``limit`` with ``more`` to come: after :data:`LOOK` runs a page is
    done, whatever it found. ``looked`` says how many it was.

    Args:
        asked: ``{"state", "spec", "cell"}`` or ``{"parent"}``. What is ``""`` or left out is
            not asked for.
        limit: The most to give.
        after: What the page before gave as ``after``, or ``{}`` for the first one.
        shown: The runs on the pages before. None of them is given again.
    """
    return nu.Dict(_Page(asked, after, shown, limit, *_rows()))


def newer(
    asked: nu.DictArg[str, str],
    after: nu.DictArg[str, object],
    shown: nu.ListArg[str],
) -> nu.Int:
    """How many runs that fit came since the first page, without the ``shown``. To :data:`NEWER`.

    ``after`` is what any page after that one gave.
    """
    return nu.Int(_Newer(asked, after, shown, *_rows()))


# --- the whole store ---


def on_cells() -> nu.Nu[object]:
    """Told when any cell is placed, moved, detached or renamed."""
    indexes = Store.indexes.cells
    return kv.atomic(
        nu.OnAny(
            indexes.parent.on_children_change(),
            indexes.tops.on_children_change(),
            Store.cells.on_descendants_change("*", "name"),
        )
    )


def format_of() -> nu.Int:
    """The format of the store. 0 when it is no store of nucell, or not made yet."""
    return nu.Int(kv.atomic(Store.info.format.fallback(0)))
