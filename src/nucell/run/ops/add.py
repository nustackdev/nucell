"""``add``: write down that a run began."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu
import nustd.kv as kv
import nustd.time
from nu.lang import UNSET, Unset
from nucell.cell.reach import known as known_cell
from nucell.run.record import known_or_none
from nucell.store import GOING, Store, new_run_id


if TYPE_CHECKING:
    from nu.lang import NoneArg


__all__ = ["add"]


class _Args(nu.Shape):
    """What ``add`` was given, each read once, and the new id."""

    run = nu.StrRef.slot()
    cell = nu.StrRef.slot()
    #: ``None`` for a top.
    parent = nu.StrRef.slot()


def add(
    cell: nu.StrArg, *, parent: nu.StrArg | NoneArg = None, into: nu.Ref | Unset = UNSET
) -> nu.Nu:
    """Write down that a run of ``cell`` began. It has not ended until :func:`end` says so.

    Args:
        cell: The cell. Its content is copied, if it has any.
        parent: The run that started this one. ``None`` for a top.
        into: A ref set to the new id.

    Raises:
        Missing: No such cell or parent.
    """
    run, indexes = _Args.run, Store.indexes.runs
    record, held = Store.runs[run], Store.cell_content[_Args.cell]
    content = (
        record.spec.set(held.spec)
        >> record.version.set(held.version)
        >> record.args.set(held.args)
        >> indexes.by_spec[held.spec].ids.set_item(run, True)
    )
    siblings = Store.run_children[_Args.parent].ids
    below = siblings.set_item(run, True) >> indexes.parent.set_item(run, _Args.parent)
    added = (
        record.cell.set(_Args.cell)
        >> nu.IfDo(held.spec.exists(), content)
        >> record.started_at.set(nustd.time.time())
        >> Store.run_children[run].ids.set({})
        >> indexes.by_cell[_Args.cell].ids.set_item(run, True)
        >> indexes.by_state[GOING].ids.set_item(run, True)
        >> nu.IfDo(_Args.parent.is_(None), indexes.tops.set_item(run, True), below)
    )
    if into is not UNSET:
        added = added >> into.set(run)
    values = {"run": new_run_id(), "cell": known_cell(cell), "parent": known_or_none(parent)}
    return kv.atomic(nu.let(_Args, added, **values))
