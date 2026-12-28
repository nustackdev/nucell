"""Entities: cells keep collections of typed items, and one search goes over all of them.

``home`` and ``work`` run the same Spec, which keeps notes. Then the notes of
both are searched, also when one of the cells is out of the tree.

    .venv/bin/python examples/entities.py
"""

from __future__ import annotations

import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.run import run
from nucell.spec import Spec
from nucell.store import ROOT, Store, init_store
from nucell_std.entity import Entity, collection, item, search
from nucell_std.state import State, clear


home, work = Cell.from_path("/home"), Cell.from_path("/work")


class Note(Entity, name="examples.Note"):
    """A kind of item. ``match`` is what a search asks of each."""

    text = kv.StrRef.slot()
    stars = kv.IntRef.slot()

    @classmethod
    def match(cls, item: Note, *, text: nu.StrArg = "", stars: nu.IntArg = 0) -> nu.Bool:
        return nu.And(item.text.fallback("").contains(text), item.stars.fallback(0) >= stars)


# --- a Spec that keeps notes ---


def notebook(notes: dict[str, str]) -> nu.Nu:
    """Keep ``notes``, by key, with a star for each exclamation mark."""

    def keep(key: nu.Ref) -> nu.Nu:
        text = nu.Str(nu.Dict(notes)[key])
        return collection(Note).set_item(
            key, nu.Dict.of(text=text, stars=text.count_substring("!"))
        )

    return kv.atomic(nu.ForEachDo(notes, keep))


SPECS = (Spec("notebook", "0.1.0", notebook),)

HOME = 'args = {"notes": {"plants": "water the basil!!", "shop": "buy basil"}}'
WORK = 'args = {"notes": {"mail": "answer Ana!", "lunch": "basil soup!"}}'


# --- looking at them ---


def found(title: str, **question: nu.StrArg | nu.IntArg) -> nu.Nu:
    """Print what a search finds."""
    page = nu.Dict(kv.atomic(search(Note, **question)))

    def line(hit: nu.Ref) -> nu.Nu:
        cell = Cell.from_id(hit["cell"])
        note = item(Note, hit["key"], cell)
        return nu.print("  ", cell.name, hit["key"], "-", kv.atomic(note.text))

    return nu.print(title) >> nu.ForEachDo(page["hits"], line)


program = (
    init_store()
    >> add(ROOT, "home", spec="entities.notebook", version="0.1.0", args=HOME)
    >> add(ROOT, "work", spec="entities.notebook", version="0.1.0", args=WORK)
    >> run(home)
    >> run(work)
    >> nu.print("home keeps", kv.atomic(nu.list(collection(Note, home).keys())))
    >> found("basil:", text="basil")
    >> found("basil, starred:", text="basil", stars=1)
    >> clear(home)
    >> work.detach()
    >> found("basil, with home cleared and work out of the tree:", text="basil")
)

if __name__ == "__main__":
    stores = kv.memory_navigator(tags=(Store,)), kv.memory_navigator(tags=(State,))
    nu.run(nu.With(*stores, body=program))
