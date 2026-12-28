"""The shapes of a Run in the store."""

from __future__ import annotations

import nu
import nustd.kv as kv


__all__ = ["EXITS", "GOING", "RunChildren", "RunIds", "RunIndexes", "RunRecord"]


#: How a run can end.
EXITS = ("ok", "failed", "cancelled")

#: The state of a run until it ends, and from then on it is one of :data:`EXITS`.
GOING = "going"


class RunRecord(nu.Shape):
    """A run itself. Says nothing about the content it began with, or what started it."""

    #: The id of the cell.
    cell = kv.StrRef.slot()
    #: In seconds since the epoch.
    started_at = kv.FloatRef.slot()
    #: Absent while it runs, as ``exit``.
    ended_at = kv.FloatRef.slot()
    #: One of :data:`EXITS`.
    exit = kv.StrRef.slot()
    #: What went wrong. Only when it failed.
    error = kv.StrRef.slot()


class RunChildren(nu.Shape):
    """The runs that one run started."""

    #: By run id, in the order they began. Always ``True``.
    ids = kv.LogDictRef.slot(bool)


class RunIds(nu.Shape):
    """Some runs, in the order they were added here."""

    #: By run id. Always ``True``.
    ids = kv.LogDictRef.slot(bool)


class RunIndexes(nu.Shape):
    """What is found of runs without a scan. Written in the same commit as the fact."""

    #: By run id: the id of the run that started it. Absent for a top.
    parent = kv.DictRef.slot(str)
    #: By cell id: its runs. Absent for a cell that never ran.
    by_cell = kv.DictRef.slot(RunIds)
    #: By the id of a Spec: the runs that began with it.
    by_spec = kv.DictRef.slot(RunIds)
    #: By :data:`GOING` or one of :data:`EXITS`: the runs in that state now.
    by_state = kv.DictRef.slot(RunIds)
    #: By the id of a run that no run started, in the order they began. Always ``True``.
    tops = kv.LogDictRef.slot(bool)
