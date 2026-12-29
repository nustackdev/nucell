"""Small pieces that more than one view is made of."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
from nustd import ui

from .rows import Cut


if TYPE_CHECKING:
    from collections.abc import Callable

    from nu.lang import Nu


__all__ = ["CUT", "Fact", "Long", "cut_note", "fact", "fact_link", "follow", "long"]


#: A long text is shown up to here at first.
CUT = 4000


def follow(history: ui.HistoryRef, path: str, again: Nu, show: Callable[[nu.Dict], Nu]) -> Nu:
    """Run ``show`` for the query of the address, and start over when it moves or on ``again``.

    Only while the page is at ``path``. A move away is told here before the page is gone.
    """
    here = nu.Str(history.path()).rstrip("/") == path
    shown = nu.let(lambda query: show(nu.Dict(query)), query=history.query())
    return nu.ReactLatest(nu.OnAny(history.on_change(), again), nu.IfDo(here, shown), initial=True)


class Fact(ui.Column):
    """One thing that is known, with what it is called above it."""

    label = ui.TextRef.slot(size="xs", tone="muted")
    value = ui.TextRef.slot(size="sm")
    link = ui.LinkRef.slot()


def fact(at: Fact, label: str, value: nu.StrArg) -> Nu:
    """Say it as a text. ``""`` takes it off the screen."""
    said = at.label.set(label) >> at.link.hide() >> at.value.set(value) >> at.display()
    return nu.IfDo(nu.Str(value) == "", at.hide(), said)


def fact_link(at: Fact, label: str, to: nu.Nu) -> Nu:
    """Say it as a link, ``{"href", "label"}``. One with no label takes it off the screen."""
    to = nu.Dict(to)
    said = at.label.set(label) >> at.value.hide() >> at.link.set(to["href"], to["label"])
    return nu.IfDo(nu.Str(to["label"]) == "", at.hide(), said >> at.display())


class LongHead(ui.Row):
    """What the text is, and the way to all of it."""

    title = ui.HeadingRef.slot(level=2, size="lg")
    all = ui.ButtonRef.slot(size="sm", variant="secondary")


class Long(ui.Column):
    """A text that can be very long."""

    head = LongHead.slot(gap=3)
    text = ui.CodeRef.slot(language="python", max_height=420)


@nu.host
def cut_note(text: str) -> str:
    """What the way to all of a text says."""
    return f"Show all {len(text):,} characters"


def long(at: Long, text: nu.StrArg, change: Nu, *, every: nu.Nu) -> Nu:
    """Keep ``at`` showing ``text``, cut at :data:`CUT` until all of it is asked for. Never ends.

    With no text all of it is off the screen.
    """

    def draw(new: nu.Ref) -> Nu:
        new = nu.Str(new)
        some = (
            at.display()
            >> at.text.set(Cut(new, CUT))
            >> nu.IfDo(
                new.len() > CUT,
                at.head.all.set_label(cut_note(new)) >> at.head.all.display(),
                at.head.all.hide(),
            )
        )
        return nu.IfDo(new == "", at.hide(), some)

    def body(held: nu.Ref) -> Nu:
        look = nu.let(lambda new: nu.IfDo(new != held, held.set(new) >> draw(new)), new=text)
        return nu.ParallelAsync(
            nu.Reconcile(change, look >> nu.Delay(1), every=every),
            nu.ReactEvery(at.head.all.on_click(), at.text.set(held) >> at.head.all.hide()),
        )

    return nu.let(body, held=None)
