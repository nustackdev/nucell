"""A long list: a page of it, more when asked, and kept right in place while it is looked at.

There are two kinds. :func:`few` shows the first of a row and reads them again when something
changed. :func:`newest` shows runs, the newest first. There a new one would push all others
down, so it holds the ones it shows, and only says how many came since.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
from nucell.run import Runs
from nustd import ui

from . import pages
from .hearing import Hearing
from .rows import run_row


if TYPE_CHECKING:
    from collections.abc import Callable


__all__ = ["MOST", "PAGE", "Listing", "few", "keep_right", "newest", "show"]


#: How many more a list shows each time.
PAGE = 50

#: No list grows longer than this in the browser.
MOST = 1000


class Head(ui.Row):
    """What the list is of, and what came since it was drawn."""

    title = ui.HeadingRef.slot(level=2, size="lg")
    new = ui.ButtonRef.slot(size="sm", variant="secondary", icon="arrow-up")


class Foot(ui.Row):
    """The way to more of it."""

    more = ui.ButtonRef.slot(label="More", size="sm", variant="secondary", icon="chevron-down")
    note = ui.TextRef.slot(size="sm", tone="muted")


class Listing(ui.Column):
    """A list as it looks. Subclass it to say the columns, as ``table``, and what ``empty`` says."""

    head = Head.slot(gap=3)
    table = ui.DataTableRef.slot()
    empty = ui.TextRef.slot(size="sm", tone="muted")
    foot = Foot.slot(gap=3)


class Held(nu.Shape):
    """What a list on screen holds."""

    #: The rows as they were drawn. None before the first time.
    rows = nu.ObjectRef.slot()
    #: Of :func:`few`: how many it shows at most.
    limit = nu.IntRef.slot()
    # Of :func:`newest`: the runs it shows, and where the next page starts.
    ids = nu.ObjectRef.slot()
    after = nu.ObjectRef.slot()


def keep_right(change: nu.Nu, look: nu.Nu) -> nu.Nu:
    """Do ``look`` now, on every ``change``, and now and then. At most once a second. Never ends."""
    return nu.Reconcile(change, look >> nu.Delay(1), every=Hearing.every)


def show(at: Listing, rows: nu.Nu, *, whole: bool = False) -> nu.Nu:
    """Draw ``rows``, unless they are what is there. ``whole``: with none, hide the list as well."""
    none = at.hide() if whole else at.table.hide() >> at.empty.display()
    some = at.display() >> at.empty.hide() >> at.table.display()

    def draw(rows: nu.Ref) -> nu.Nu:
        drawn = at.table.set_rows(rows) >> nu.IfDo(nu.List(rows).len() == 0, none, some)
        return nu.IfDo(rows != Held.rows, Held.rows.set(rows) >> drawn)

    return nu.let(draw, rows=rows)


def _foot(at: Listing, more: nu.BoolArg, shown: nu.IntArg) -> nu.Nu:
    """Offer more when there is more, as long as the list may grow."""
    full = at.foot.more.hide() >> at.foot.note.set(
        f"{MOST:,} shown. A list ends here, find others."
    )
    return nu.IfDo(
        more,
        at.foot.display() >> nu.IfDo(nu.Int(shown) >= MOST, full, at.foot.more.display()),
        at.foot.hide(),
    )


def few(
    at: Listing,
    read: Callable[[nu.Ref], nu.Nu],
    change: nu.Nu,
    *,
    size: int = PAGE,
    whole: bool = False,
) -> nu.Nu:
    """Keep ``at`` showing the first of something. Never ends.

    Args:
        at: Where.
        read: Given how many, a term for ``{"rows", "more"}``.
        change: The watch that says it may be others now.
        size: How many at first.
        whole: Take the whole list off the screen while it has none.
    """
    look = nu.let(
        lambda page: show(at, page["rows"], whole=whole) >> _foot(at, page["more"], Held.limit),
        page=read(Held.limit),
    )
    more = Held.limit.set(nu.If(Held.limit < PAGE, PAGE, Held.limit + PAGE)) >> look
    body = at.head.new.hide() >> nu.ParallelAsync(
        keep_right(change, look), nu.ReactEvery(at.foot.more.on_click(), more)
    )
    return nu.let(Held, body, limit=size, rows=None)


def newest(at: Listing, asked: nu.DictArg[str, str], *, size: int = PAGE) -> nu.Nu:
    """Keep ``at`` showing runs, the newest first. Never ends.

    The runs that are shown stay where they are. What changes of them is drawn in place.

    Args:
        at: Where.
        asked: Which, as :func:`~nucell_explorer.pages.runs` takes it.
        size: How many at first.
    """

    def rows(ids: nu.Ref) -> nu.Nu:
        return kv.atomic(Runs.of(nu.List(ids)).map(run_row).to_list())

    def foot(page: nu.Ref) -> nu.Nu:
        few = nu.And(
            page["more"], nu.List(page["ids"]).len() < PAGE, nu.Object(page["looked"]) >= pages.LOOK
        )
        note = nu.If(few, f"Looked through {pages.LOOK:,} runs", "")
        return at.foot.note.set(note) >> _foot(at, page["more"], nu.List(Held.ids).len())

    def page(limit: int, after: nu.Nu, shown: nu.Nu) -> nu.Nu:
        return kv.atomic(pages.runs(asked, limit, after=after, shown=shown))

    def begin(page: nu.Ref) -> nu.Nu:
        held = Held.ids.set(page["ids"]) >> Held.after.set(page["after"])
        return held >> show(at, rows(Held.ids)) >> foot(page)

    def go_on(page: nu.Ref) -> nu.Nu:
        ids = nu.List(Held.ids) + nu.List(page["ids"])
        held = Held.ids.set(ids) >> Held.after.set(page["after"])
        return held >> show(at, rows(Held.ids)) >> foot(page)

    start = at.head.new.hide() >> nu.let(begin, page=page(size, {}, []))
    more = nu.let(go_on, page=page(PAGE, Held.after, Held.ids))

    def news(count: nu.Ref) -> nu.Nu:
        label = nu.If(count == pages.NEWER, f"{pages.NEWER}+ new", nu.str(count) + " new")
        told = at.head.new.set_label(label) >> at.head.new.display()
        return nu.IfDo(
            count == 0, at.head.new.hide(), nu.IfDo(nu.List(Held.ids).len() == 0, start, told)
        )

    count = kv.atomic(pages.newer(asked, Held.after, Held.ids))
    look = show(at, rows(Held.ids)) >> nu.let(news, count=count)
    # Whatever begins or ends goes by here.
    change = Runs.on_by_state_change("going")
    body = start >> nu.ParallelAsync(
        keep_right(change, look),
        nu.ReactEvery(at.foot.more.on_click(), more),
        nu.ReactEvery(at.head.new.on_click(), start),
    )
    return nu.let(Held, body, rows=None, ids=[], after={})
