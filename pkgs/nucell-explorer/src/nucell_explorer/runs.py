"""The runs: the list of them with its filters, and one run."""

from __future__ import annotations

import nu
import nustd.itertools as it
import nustd.kv as kv
from nucell.run import Run
from nucell.store import EXITS, GOING, Store
from nustd import ui

from . import pages
from .hearing import Hearing
from .listing import PAGE, Listing, keep_right, newest
from .parts import Fact, Long, fact, fact_link, follow, long
from .rows import RUN_COLUMNS, LastLine, Moment, Took, called, link, title, tone


__all__ = ["Kept", "OneRun", "RunsPage", "run_view", "runs_view"]


#: How many Specs the filter knows to suggest.
SUGGESTED = 200

#: How many of the runs above one are shown.
ABOVE = 12


# --- the list ---


class Filters(ui.Row):
    """What is asked for. All of it is in the address."""

    state = ui.SegmentedControlRef.slot(
        options=[
            {"value": "", "label": "All"},
            *({"value": state, "label": state.capitalize()} for state in (GOING, *EXITS)),
        ],
        size="sm",
    )
    cell = ui.InputRef.slot(placeholder="Cell, a path or an id", type="search", size="sm")
    spec = ui.AutocompleteRef.slot(placeholder="Spec, as demo.fetch", size="sm")
    new = ui.ButtonRef.slot(size="sm", variant="secondary", icon="arrow-up")
    drop = ui.ButtonRef.slot(label="Clear all", variant="ghost", size="sm", icon="x")


class AllRuns(Listing):
    """The runs that fit."""

    table = ui.DataTableRef.slot(
        columns=RUN_COLUMNS,
        clickable_rows=True,
        label="Runs",
        row_key="id",
        density="compact",
        variant="default",
    )
    empty = ui.EmptyStateRef.slot(
        label="No runs", description="None fits what is asked for above.", icon="circle-play"
    )


class RunsPage(ui.Column):
    """The filters and the list."""

    filters = Filters.slot(gap=3, wrap=True, grow={"cell": 1, "spec": 1})
    runs = AllRuns.slot(gap=2, scroll="y")


class Kept(nu.Shape):
    """What the list was when the page was left, so that it is as long when one comes back."""

    #: The filters.
    query = nu.ObjectRef.slot()
    #: How many runs were shown.
    size = nu.IntRef.slot()


#: What the order goes by when the index of a state is read.
_ORDERS = {"": "by when they ended, or began if they are going", GOING: "by when they began"}


def _asked(query: nu.Dict) -> nu.Dict:
    """The filters of an address, with the id of the cell in place of its path."""
    given = nu.Str(query.get_item("cell", "")).strip()
    return nu.Dict.of(
        state=query.get_item("state", ""),
        spec=query.get_item("spec", ""),
        # What is no cell has no runs, and neither has "?".
        cell=nu.If(given == "", "", nu.Fallback(called(given), "?")),
    )


_NONE = "None fits. A cell has its own runs here, without those of the cells inside it."


@nu.host
def _With(query: dict, what: str, value: str) -> str:  # noqa: N802
    """The address with one filter changed."""
    asked = {key: word for key, word in {**query, what: value}.items() if word}
    return "/runs?" + ui.encode_query(**asked) if asked else "/runs"


def runs_view(at: RunsPage, history: ui.HistoryRef, again: nu.Nu) -> nu.Nu:
    """Keep ``at`` showing the runs that the address asks for. Never ends."""
    filters = at.filters

    def listed(query: nu.Dict) -> nu.Nu:
        by_begin = nu.Or(query.get_item("cell", "") != "", _by_spec(query))
        by = nu.Switch(query.get_item("state", ""), _ORDERS, "by when they ended")
        note = nu.If(by_begin, "by when they began", by)
        shown = (
            filters.state.set(query.get_item("state", ""))
            >> filters.cell.set(query.get_item("cell", ""))
            >> filters.spec.set(query.get_item("spec", ""))
            >> at.runs.head.title.set_subtitle(nu.Str("Newest first, ") + note)
        )

        def runs(asked: nu.Ref) -> nu.Nu:
            asked = nu.Dict(asked)
            said = nu.IfDo(
                asked["cell"] == "?",
                at.runs.empty.set(
                    "No such cell", "Give its whole path, as /team/ideas, or its id."
                ),
                at.runs.empty.set("No runs", _NONE),
            )
            return said >> newest(
                at.runs,
                asked,
                lambda id: history.push(nu.Str("/runs/one?id=") + id),
                size=Kept.size,
                new=filters.new,
                grown=Kept.size.set,
            )

        kept = nu.IfDo(Kept.query != query, Kept.query.set(query) >> Kept.size.set(PAGE))
        return shown >> kept >> nu.let(runs, asked=kv.atomic(_asked(query)))

    def asks(what: str, input: ui.InputRef) -> nu.Nu:
        def ask(ev: nu.Ref) -> nu.Nu:
            return history.push(_With(history.query(), what, ev["value"]))

        return nu.ReactEvery(input.on_change(), ask)

    specs = nu.Dict(kv.atomic(pages.words(Store.indexes.runs.by_spec, SUGGESTED)))
    return (
        at.runs.head.title.set("Runs")
        >> at.runs.head.new.hide()
        >> filters.spec.set_options(specs["ids"])
        >> nu.ParallelAsync(
            follow(history, "/runs", again, listed),
            asks("state", filters.state),
            asks("cell", filters.cell),
            asks("spec", filters.spec),
            nu.ReactEvery(filters.drop.on_click(), history.push("/runs")),
        )
    )


def _by_spec(query: nu.Dict) -> nu.Bool:
    """Whether the index of the Specs is the one that is read. See ``pages.runs``."""
    state = nu.List(["", "ok"]).contains(query.get_item("state", ""))
    return nu.And(query.get_item("spec", "") != "", state)


# --- one run ---


class RunHeading(ui.Row):
    """What ran, and how that went."""

    state = ui.StatusPillRef.slot()
    name = ui.HeadingRef.slot(level=1, size="xl")


class Going(ui.Column):
    """How long it goes on already. The page counts by itself."""

    label = ui.TextRef.slot(value="Going for", size="xs", tone="muted")
    since = ui.RelativeTimeRef.slot(mode="duration")


class RunFacts(ui.Grid):
    """What it is, at a glance."""

    of = Fact.slot(gap=0)
    spec = Fact.slot(gap=0)
    version = Fact.slot(gap=0)
    began = Fact.slot(gap=0)
    ended = Fact.slot(gap=0)
    took = Fact.slot(gap=0)
    going = Going.slot(gap=0)
    parent = Fact.slot(gap=0)
    id = Fact.slot(gap=0)


class Started(Listing):
    """The runs it started."""

    table = ui.DataTableRef.slot(
        columns=RUN_COLUMNS,
        clickable_rows=True,
        label="Runs",
        row_key="id",
        density="compact",
        variant="default",
    )
    empty = ui.TextRef.slot(value="It started no other run", size="sm", tone="muted")


class OneRun(ui.Column):
    """One run."""

    trail = ui.BreadcrumbRef.slot()
    heading = RunHeading.slot(gap=3)
    facts = RunFacts.slot(gap=3, min_cell_width=170)
    why = ui.AlertRef.slot(variant="danger")
    error = Long.slot(gap=2)
    args = Long.slot(gap=2)
    started = Started.slot(gap=2)


@nu.host
def _Trail(line: list, id: str) -> list:  # noqa: N802
    """The runs above one as links, from the ``[id, title]`` of each, the nearest first."""
    crumbs = [{"label": label, "href": f"/runs/one?id={id}"} for id, label in line[:ABOVE]]
    return [
        {"label": "Runs", "href": "/runs"},
        *([{"label": "…"}] if len(line) > ABOVE else []),
        *reversed(crumbs),
        {"label": id},
    ]


def _known(run: Run) -> nu.Nu:
    """All that is told of the run itself, in one read."""
    above = nu.List(it.islice(run.ancestors(), ABOVE + 1).to_list()).iter()
    line = above.map(lambda id: nu.List.of(id, title(Run.from_id(id).cell).fallback(id)))
    ended, parent, spec = run.ended_at.fallback(None), run.parent(), run.spec.fallback("")
    return kv.atomic(
        nu.Dict.of(
            id=run.id,
            trail=line.to_list(),
            title=title(run.cell).fallback(""),
            cell=link("/cells", "id", run.cell.fallback(""), title(run.cell).fallback("")),
            state=run.state,
            spec=link("/runs", "spec", spec),
            version=run.version.fallback(""),
            began=Moment(run.started_at),
            ended=Moment(ended),
            since=run.started_at * 1000,
            error=LastLine(run.error.fallback("")),
            took=Took(run.started_at, ended),
            parent=link("/runs/one", "id", parent.fallback("")),
        )
    )


def _draw(at: OneRun, known: nu.Ref) -> nu.Nu:
    facts, why = at.facts, known["error"]
    going = facts.going.since.set(known["since"]) >> facts.going.display()
    return (
        at.trail.set(_Trail(known["trail"], known["id"]))
        >> at.heading.name.set(known["title"])
        >> at.heading.state.set(known["state"], tone=tone(known["state"]))
        >> fact_link(facts.of, "Cell", known["cell"])
        >> fact_link(facts.spec, "Spec", known["spec"])
        >> fact(facts.version, "Version", known["version"])
        >> fact(facts.began, "Began", known["began"])
        >> fact(facts.ended, "Ended", known["ended"])
        >> fact(facts.took, "Took", known["took"])
        >> nu.IfDo(known["state"] == GOING, going, facts.going.hide())
        >> nu.IfDo(why == "", at.why.hide(), at.why.set(why) >> at.why.display())
        >> fact_link(facts.parent, "Started by", known["parent"])
        >> fact(facts.id, "Id", known["id"])
    )


def run_view(at: OneRun, run: Run, history: ui.HistoryRef) -> nu.Nu:
    """Keep ``at`` showing ``run``, one that is there. Never ends."""

    def facts(held: nu.Ref) -> nu.Nu:
        def drawn(known: nu.Ref) -> nu.Nu:
            return nu.IfDo(known != held, held.set(known) >> _draw(at, known))

        return keep_right(run.on_change(), nu.let(drawn, known=_known(run)))

    titles = (
        at.error.head.title.set("Error")
        >> at.args.head.title.set("Args")
        >> at.started.head.title.set("Runs it started")
    )
    whole, args = run.error.fallback(""), run.args.fallback("")
    # One line is said above already.
    error = nu.If(nu.Str(LastLine(whole)) == whole, "", whole)
    return titles >> nu.ParallelAsync(
        nu.let(facts, held=None),
        long(at.error, error, run.on_change(), every=Hearing.every),
        long(at.args, args, run.on_change(), every=None),
        newest(
            at.started,
            nu.Dict.of(parent=run.id),
            lambda id: history.push(nu.Str("/runs/one?id=") + id),
        ),
    )
