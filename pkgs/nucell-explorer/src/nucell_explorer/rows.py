"""What is shown of one cell and of one run, wherever they are listed.

Each takes a ``Cell`` or a ``Run`` and gives a dict for a row of a table. All of it is read
through the public api of nucell. Long texts are cut in here.
"""

from __future__ import annotations

from time import localtime, strftime
from typing import TYPE_CHECKING

import nu
from nucell.cell import Cell
from nucell.run import Runs
from nustd import ui


if TYPE_CHECKING:
    from nu.lang import Null
    from nucell.run import Run


__all__ = [
    "CELL_COLUMNS",
    "RUN_COLUMNS",
    "STATES",
    "Attribute",
    "Cut",
    "LastLine",
    "Moment",
    "Took",
    "called",
    "cell_row",
    "columns",
    "link",
    "pill",
    "run_row",
    "title",
    "tone",
    "tree_row",
]


#: The states of a run, with the tone each is shown in.
STATES = {"going": "info", "ok": "ok", "failed": "danger", "cancelled": "warn"}


# --- texts ---


@nu.host
def Cut(text: str, limit: int) -> str:  # noqa: N802
    """``text`` with about ``limit`` of it, its start and its end, and what is left out said."""
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n… {len(text) - 2 * half:,} characters left out …\n{text[-half:]}"


@nu.host
def LastLine(text: str | None) -> str:  # noqa: N802
    """The line of an error that says what it is: the last one that has something."""
    lines = (text or "").strip().rsplit("\n", 1)
    return lines[-1].strip()[:200]


@nu.host
def Took(began: float, ended: float | None) -> str:  # noqa: N802
    """How long a run was, in one or two units. ``""`` while it goes."""
    if ended is None:
        return ""
    seconds = max(0.0, ended - began)
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, seconds = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days} d {hours} h"
    return f"{hours} h {minutes} min" if hours else f"{minutes} min {seconds} s"


@nu.host
def Moment(at: float | None) -> str:  # noqa: N802
    """A time in full, by the clock of the machine the explorer runs on."""
    return "" if at is None else strftime("%Y-%m-%d %H:%M:%S", localtime(at))


@nu.host
def Attribute(item: list) -> dict:  # noqa: N802
    """One ``[name, value]`` as a row."""
    name, value = item
    text = value if isinstance(value, str) else repr(value)
    return {
        "id": name,
        "name": {"label": name, "href": _href("/find", q=name)},
        "value": text if len(text) <= 300 else text[:299] + "…",
        "type": type(value).__name__,
    }


# --- links ---


def _href(path: str, **query: object) -> str:
    return path + "?" + ui.encode_query(**query)


@nu.host
def _Link(path: str, key: str, value: str | Null, label: str) -> dict:  # noqa: N802
    return {"href": _href(path, **{key: str(value)}), "label": str(label)}


def link(path: str, key: str, value: nu.StrArg, label: nu.StrArg | None = None) -> nu.Dict:
    """What a cell of a table draws as a link to ``path?key=value``."""
    return nu.Dict(_Link(path, key, value, value if label is None else label))


def title(cell: Cell) -> nu.Str:
    """What a cell is called: its path, else its name, else its id.

    One that is not under root has no path. When it is no top either, that shows: ``…/name``.
    """
    name = cell.name.fallback(cell)
    alone = nu.If(cell.is_top(), name, nu.Str("…/") + name)
    return nu.Str(nu.If(cell.exists(), cell.path().fallback(alone), nu.NullForm()))


def called(word: nu.StrArg) -> Cell:
    """The cell that a person means: by its path when it starts with ``/``, else by its id.

    None when there is none, and when it is no path at all.
    """
    word = nu.Str(word).strip()
    word = nu.Str(nu.If(word == "/", word, word.rstrip("/")))
    by_path = nu.TryCatch(Cell.from_path(word), errors=ValueError, catch=nu.NullForm())
    return Cell(nu.If(word.startswith("/"), by_path, Cell.from_id(word)))


def tone(state: nu.StrArg) -> nu.Nu:
    """The tone a state is shown in."""
    return nu.Switch(state, STATES, "neutral")


def pill(state: nu.StrArg) -> nu.Dict:
    """A state, for a column of pills."""
    return nu.Dict.of(label=state, tone=tone(state))


# --- rows ---

_MONO = ui.TextRef.slot(mono=True, size="sm")
_SMALL = ui.TextRef.slot(size="sm", tone="secondary")


def columns(*given: dict) -> list[dict]:
    """Columns of a table that is in the order of the store, so none of them sorts."""
    return [{"sortable": False, **column} for column in given]


#: Where there is no room for the link to the run, a click on its row leads there as well.
RUN_COLUMNS = columns(
    {"key": "state", "label": "State", "cell": ui.StatusPillRef, "width": 110},
    {"key": "run", "label": "Run", "cell": ui.LinkRef, "wrap": "nowrap", "hide_below": 560},
    {"key": "cell", "label": "Cell", "cell": ui.LinkRef, "min_width": 130},
    {"key": "spec", "label": "Spec", "cell": _MONO, "wrap": "truncate", "hide_below": 1000},
    {"key": "began", "label": "Began", "cell": ui.RelativeTimeRef, "wrap": "nowrap"},
    {"key": "ended", "label": "Ended", "cell": ui.RelativeTimeRef, "hide_below": 1100},
    {"key": "took", "label": "Took", "wrap": "nowrap", "align": "end", "hide_below": 560},
    {"key": "error", "label": "Error", "cell": _SMALL, "wrap": "truncate", "hide_below": 640},
)


def run_row(run: Run) -> nu.Dict:
    """One run, for :data:`RUN_COLUMNS`."""
    return nu.Dict.of(
        id=run.id,
        state=pill(run.state),
        run=link("/runs/one", "id", run.id),
        cell=link("/cells", "id", run.cell.fallback(""), title(run.cell)),
        spec=run.spec.fallback(""),
        began=run.started_at * 1000,
        ended=nu.If(run.ended_at.is_null(), None, run.ended_at.fallback(0.0) * 1000),
        took=Took(run.started_at, run.ended_at.fallback(None)),
        error=LastLine(run.error.fallback("")),
    )


CELL_COLUMNS = columns(
    {"key": "cell", "label": "Name", "cell": ui.LinkRef, "min_width": 160},
    {"key": "class", "label": "Class", "cell": _SMALL, "wrap": "truncate", "hide_below": 480},
    {"key": "spec", "label": "Spec", "cell": _MONO, "wrap": "truncate", "hide_below": 600},
    {"key": "last", "label": "Last run", "cell": ui.StatusPillRef, "width": 120},
    {"key": "began", "label": "Began", "cell": ui.RelativeTimeRef, "hide_below": 720},
)


def cell_row(cell: Cell, label: nu.StrArg) -> nu.Dict:
    """One cell, for :data:`CELL_COLUMNS`. ``label`` is what it is called there."""
    last = Runs.by_cell(cell).last()
    state = last.state
    return nu.Dict.of(
        id=cell.id,
        cell=link("/cells", "id", cell.id, label),
        spec=cell.spec.fallback(""),
        last=nu.If(last.exists(), pill(state.fallback("")), None),
        began=nu.If(last.exists(), last.started_at.fallback(0.0) * 1000, None),
        **{"class": nu.Str(" ").join(cell.cls.fallback([]))},
    )


def tree_row(cell: Cell) -> nu.Dict:
    """One cell, for the tree: what it is called, and whether there is something in it.

    Its icon is left out. A ``TreeRef`` draws it in place of the sign that a node opens.
    """
    state = Runs.by_cell(cell).last().state.fallback("")
    return nu.Dict.of(
        key=cell.id,
        label=cell.name.fallback(cell),
        inside=cell.first_child().exists(),
        badge=nu.If(nu.List(["going", "failed"]).contains(state), state, ""),
    )
