"""The tree of the spec in plain Python, and what it takes to hold a real system against it.

- :class:`Model`: the structure and the changes, as the spec says them. Slow and simple.
- :func:`check_store`: the rules a store obeys whatever was done to it.
- :class:`Change` and :func:`random_steps`: changes as data, so a run can be played again.
- :func:`play`: the same steps on a real system and on the model, compared after each one.
- :func:`outcomes`: what a run gets to see, by the model alone.
- :func:`shortest`: a failing run, cut down to the steps it needs to fail.
- :func:`run_terms` and :func:`hang`: for tests with several processes. They live
  here because a new process has to import them.
"""

from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field
from importlib.util import find_spec
from pathlib import Path

import cloudpickle
from virtuals import Navigator

import nu
import nustd.kv as kv
from nucell.cell import Cell, ops
from nucell.errors import Exists, Missing, Refused
from nucell.lang import is_attribute_name, is_slug
from nucell.store import ROOT, Store, init_store
from nustd.kv import presets


#: The stores a system is tried on: those that are installed.
STORES = ["memory", "sqlite", *(["lmdb"] if find_spec("lmdb") else [])]


# --- the spec ---


class No(Exception):  # noqa: N818
    """The model refuses. The spec doesn't order its rules, so this holds every one that applies."""

    def __init__(self, *reasons):
        super().__init__(*reasons)
        self.reasons = set(reasons)


class Model:
    """Cells, and the ids under each one in order. A change checks everything, then writes."""

    def __init__(self):
        self.cells, self.children, self.content = {}, {}, {}
        self._new(ROOT)

    def _new(self, id):
        self.cells[id] = {"cls": [], "attributes": {}}
        self.children[id] = []

    def parent(self, cell):
        return next((id for id, below in self.children.items() if cell in below), None)

    def upwards(self, cell):
        """``cell``, its parent, and so on up."""
        return [] if cell is None else [cell, *self.upwards(self.parent(cell))]

    def path(self, cell):
        """The path to ``cell``, ``None`` when it is detached."""
        *line, top = self.upwards(cell)
        names = [self.cells[id]["name"] for id in reversed(line)]
        return "/" + "/".join(names) if top == ROOT else None

    def _need(self, *cells):
        if any(cell not in self.cells for cell in cells):
            raise No(Missing)

    def _taken(self, cell, name, parent):
        """Whether another child of ``parent`` has ``name``."""
        others = (self.cells[id] for id in self.children[parent] if id != cell)
        return any(other["name"] == name for other in others)

    def init_store(self):
        """Nothing: the system is there."""

    def make(self, new, **slots):
        content = {what: slots.pop(what) for what in ("spec", "version", "args") if what in slots}
        self._new(new)
        self._all(
            lambda: self.edit(new, **slots), lambda: content and self.set_content(new, **content)
        )

    def add(self, new, parent, name, first=False, before=None, after=None, **slots):
        place = {side: at for side, at in (("before", before), ("after", after)) if at is not None}
        self._need(parent, *place.values())
        self._all(
            lambda: self.make(new, name=name, **slots),
            lambda: self.attach(new, parent, first, **place),
        )

    @staticmethod
    def _all(*changes):
        """Do them all. Refused with the reasons of every one that is."""
        reasons = set()
        for change in changes:
            try:
                change()
            except No as no:
                reasons |= no.reasons
        if reasons:
            raise No(*reasons)

    def clone(self, new, cell, subtree=False, name=None):
        self._need(cell)
        if name is not None and not is_slug(name):
            raise No(Refused)
        copies = {cell: new}
        if subtree:
            copies |= {id: f"{new}.{n}" for n, id in enumerate(self.below(cell))}
        for id, copy_ in copies.items():
            self.cells[copy_] = copy.deepcopy(self.cells[id])
            self.children[copy_] = [copies[c] for c in self.children[id]] if subtree else []
            if id in self.content:
                self.content[copy_] = dict(self.content[id])
        if name is not None:
            self.cells[new]["name"] = name

    def below(self, cell):
        """All inside ``cell``, each before what is inside it."""
        return [id for child in self.children[cell] for id in (child, *self.below(child))]

    # --- placing: what a row of children is after it ---

    def append(self, parent, cells):
        self._need(parent, *cells)
        self._put(cells, parent, self.children[parent], [])

    def prepend(self, parent, cells):
        self._need(parent, *cells)
        self._put(cells, parent, [], self.children[parent])

    def replace_children(self, parent, cells):
        self._need(parent, *cells)
        self._put(cells, parent, [], [])

    def before(self, cell, cells):
        self._put(cells, *self._around(cell, cells, 0, 0))

    def after(self, cell, cells):
        self._put(cells, *self._around(cell, cells, 1, 1))

    def replace_with(self, cell, cells):
        self._put(cells, *self._around(cell, cells, 0, 1))

    def _around(self, cell, cells, left, right):
        """The parent of ``cell`` and the children on both sides of it, from it on by these numbers."""
        self._need(cell, *cells)
        parent = self.parent(cell)
        if parent is None:
            raise No(Refused)
        row = self.children[parent]
        at = row.index(cell)
        return parent, row[: at + left], row[at + right :]

    def _put(self, cells, parent, left, right):
        """Make the children of ``parent`` these on the left, ``cells``, and these on the right."""
        cells = _once(cells)
        reasons = self._misfits(cells, parent)
        row = [*_less(left, cells), *cells, *_less(right, cells)]
        rows = {id: _less(below, cells) for id, below in self.children.items()} | {parent: row}
        self._set_rows(rows, reasons)

    def _misfits(self, cells, parent):
        """``Refused`` when one of ``cells`` can't go under ``parent``, whoever is there."""
        above = self.upwards(parent)
        bad = any(c == ROOT or "name" not in self.cells[c] or c in above for c in cells)
        return {Refused} if bad else set()

    def _set_rows(self, rows, reasons=frozenset()):
        """Set who is under whom, if no two siblings share a name then."""
        for row in rows.values():
            names = [self.cells[id]["name"] for id in row if "name" in self.cells[id]]
            if len(set(names)) < len(names):
                reasons = {*reasons, Exists}
        if reasons:
            raise No(*reasons)
        self.children = rows

    def wrap_all(self, many, parent):
        self._need(parent, *many)
        cells = _once(many)
        if not cells:
            return
        outer = self.parent(cells[0])
        if outer is None:
            raise No(Refused)
        reasons = self._misfits([parent, *cells], outer) | ({Refused} if parent in cells else set())
        row, moved = self.children[outer], [parent, *cells]
        at = row.index(cells[0])
        rows = {id: _less(below, moved) for id, below in self.children.items()}
        rows[outer] = [*_less(row[:at], moved), parent, *_less(row[at:], moved)]
        rows[parent] = [*rows[parent], *cells]
        self._set_rows(rows, reasons)

    def unwrap(self, many):
        self._need(*many)
        boxes = {self.parent(cell) for cell in many} - {None}
        if any(self.parent(box) is None for box in boxes):
            raise No(Refused)

        def open_up(row):
            return [id for c in row for id in (open_up(self.children[c]) if c in boxes else [c])]

        self._set_rows(
            {id: [] if id in boxes else open_up(row) for id, row in self.children.items()}
        )

    def attach(self, cell, parent, first=False, **place):
        sibling = _sibling(place)
        self._need(cell, parent, *sibling)
        name, others = self.cells[cell].get("name"), [c for c in self.children[parent] if c != cell]
        reasons = set()
        if cell == ROOT or name is None or cell in self.upwards(parent):
            reasons.add(Refused)
        if any(id not in others for id in sibling):
            reasons.add(Refused)
        if name is not None and self._taken(cell, name, parent):
            reasons.add(Exists)
        if reasons:
            raise No(*reasons)
        self.detach([cell])
        if first:
            others.insert(0, cell)
        elif sibling:
            others.insert(others.index(*sibling) + ("after" in place), cell)
        else:
            others.append(cell)
        self.children[parent] = others

    def detach(self, many):
        self._need(*many)
        if ROOT in many:
            raise No(Refused)
        self.children = {id: _less(below, many) for id, below in self.children.items()}

    def edit(self, cell, **slots):
        self._need(cell)
        parent, reasons = self.parent(cell), set()
        if "name" in slots:
            name = slots["name"]
            if not (is_slug(name) or (name is None and parent is None)):
                reasons.add(Refused)
            elif parent is not None and self._taken(cell, name, parent):
                reasons.add(Exists)
        if not all(map(is_slug, slots.get("cls", ()))):
            reasons.add(Refused)
        attributes = slots.get("attributes", {})
        if not all(is_attribute_name(n) and _is_value(v) for n, v in attributes.items()):
            reasons.add(Refused)
        if reasons:
            raise No(*reasons)
        self.cells[cell] |= copy.deepcopy(slots)
        if slots.get("name", "") is None:
            del self.cells[cell]["name"]

    def set_name(self, cell, name):
        self.edit(cell, name=name)

    def set_class(self, cell, names):
        self.edit(cell, cls=names)

    def set_attributes(self, cell, attributes):
        self.edit(cell, attributes=attributes)

    def set_attribute(self, many, name, value):
        self._need(*many)
        if many and not (is_attribute_name(name) and _is_value(value)):
            raise No(Refused)
        for cell in many:
            self.cells[cell]["attributes"][name] = value

    def remove_attribute(self, many, name):
        self._need(*many)
        if many and not is_attribute_name(name):
            raise No(Refused)
        for cell in many:
            self.cells[cell]["attributes"].pop(name, None)

    def del_attribute(self, cell, name):
        self.remove_attribute([cell], name)

    def _reclass(self, many, names, change):
        """Set the class of each to ``change`` of the one it has."""
        self._need(*many)
        if many and not all(map(is_slug, names)):
            raise No(Refused)
        for cell in _once(many):
            self.cells[cell]["cls"] = change(self.cells[cell]["cls"])

    def add_class(self, many, names):
        self._reclass(
            many, names, lambda cls: cls + [n for n in dict.fromkeys(names) if n not in cls]
        )

    def remove_class(self, many, names):
        self._reclass(many, names, lambda cls: _less(cls, names))

    def toggle_class(self, many, name, on=None):
        def toggled(cls):
            if name in cls:
                return cls if on else _less(cls, [name])
            return cls if on is False else [*cls, name]

        self._reclass(many, [name], toggled)

    def set_content(self, cell, spec, version, args=""):
        self._need(cell)
        if (spec, version, args) in NO_CONTENTS:
            raise No(Refused)
        self.content[cell] = {"spec": spec, "version": version, "args": args}


def _less(row, cells):
    return [id for id in row if id not in cells]


def _once(cells):
    """Each once, where it is last."""
    return [id for n, id in enumerate(cells) if id not in cells[n + 1 :]]


def _sibling(place):
    return [place[side] for side in ("before", "after") if side in place]


def _is_value(value):
    return type(value) in (str, int, float, bool)


# --- the rules of a store ---


def check_store(stored):
    """That cells, entries and indexes agree and form one tree, detached ones beside it."""
    cells, indexes = stored["cells"], stored["indexes"]
    children = {id: list(entry["children"]) for id, entry in stored["entries"].items()}
    placed = [(child, parent) for parent, below in children.items() for child in below]
    parents = dict(placed)
    assert ROOT in cells
    assert set(children) == set(cells), "a row of children for each cell, and no other"
    assert all(
        is_in is True for e in stored["entries"].values() for is_in in e["children"].values()
    )
    assert len(parents) == len(placed), "a cell has one entry at most"
    assert set(parents) <= set(cells), "an entry is for a cell that is there"
    assert ROOT not in parents, "root has no entry"
    assert indexes["parents"] == parents
    assert set(indexes["detached"]) == set(cells) - set(parents) - {ROOT}
    names = {id: [cells[child]["name"] for child in below] for id, below in children.items()}
    for below in names.values():
        assert len(set(below)) == len(below), "siblings never share a name"
    assert indexes["by_name"] == {
        id: {"ids": dict(zip(names[id], children[id], strict=True))} for id in cells
    }
    contents = stored["content"]
    assert set(contents) <= set(cells), "a content is for a cell that is there"
    listed = {(spec, id) for spec, row in indexes["by_spec"].items() for id in row["ids"]}
    assert listed == {(content["spec"], id) for id, content in contents.items()}
    reached, tops = set(), [ROOT, *indexes["detached"]]
    while tops:
        reached.add(id := tops.pop())
        tops += children[id]
    assert reached == set(cells), "no cell is its own ancestor"


# --- changes as data ---


#: The arguments that are cells. In a :class:`Change` they are labels: ``root``, ``c1``, ``c2``.
CELLS = ("cell", "parent", "before", "after")
#: The ones that are any number of cells: taken one by one, or as one argument.
MANY = ("cells", "many")


@dataclass(frozen=True)
class Change:
    """One op and its arguments. ``way`` is how it is told about cells: see :func:`_given`."""

    op: str
    args: dict = field(default_factory=dict)
    way: str = "id"

    def on_model(self, model):
        getattr(model, self.op)(**self.args)

    def term(self, model, ids):
        """The op. ``model`` is what the system is like when it runs, ``ids`` what is known now."""
        if self.op == "init_store":
            return init_store()
        args = dict(self.args)
        for name in CELLS:
            if name in args:
                args[name] = _given(args[name], self.way, model, ids)
        for name in MANY:
            if name in args:
                args[name] = [_given(cell, self.way, model, ids) for cell in args[name]]
        if "new" in args:
            args["into"] = Labels.ids[args.pop("new")]
        # The first one is by position, as is what comes in any number.
        first = []
        if "many" in args:
            many = args.pop("many")
            first = many if len(many) == 1 else [_as_one(many, self.way)]
        elif self.op != "make":
            first = [args.pop("cell" if "cell" in args else "parent")]
        cells = args.pop("cells", [])
        if "cells" in self.args and self.way in ("term", "path"):
            cells = [_as_one(cells, self.way)]
        elif "cells" in self.args and self.way == "step":
            cells = [*cells[:1], _as_one(cells[1:], self.way)]
        names = args.pop("names", ()) if self.op != "set_class" else ()
        if first and isinstance(first[0], Cell) and hasattr(Cell, self.op):
            op, first = getattr(first[0], self.op), []
        else:
            op = getattr(ops, self.op)
        return op(*first, *cells, *names, **args)

    def __repr__(self):
        args = ", ".join(f"{name}={value!r}" for name, value in self.args.items())
        return f"{self.op}({args})"


def _as_one(cells, way):
    """``cells`` as one argument: a stream of ids or a list of them."""
    if all(isinstance(cell, str) for cell in cells):
        return list(cells)
    many = nu.List.of(*cells)
    return many.iter() if way in ("path", "step") else many


class Labels(nu.Shape):
    """The ids the system gave out, by label."""

    ids = nu.DictRef.slot(str)


def _given(cell, way, model, ids):
    """The cell with the label ``cell``: as a plain id, a ``Cell`` or a term that reads the id."""
    known = Labels.ids[cell]
    if way == "path" and cell in model.cells and (path := model.path(cell)):
        return Cell.from_path(path)
    if way == "step" and (parent := model.parent(cell)):
        return Cell.from_id(Labels.ids[parent]).at(model.cells[cell]["name"])
    if way == "cell":
        return Cell.from_id(known)
    return ids.get(cell, known) if way == "id" else known


NAMES = ("a", "b", "c", "d", "A", "0", "-", "__order__")
CLASSES = ("web", "board", "W", "1")
ATTRIBUTES = ("icon", "size", "Id", "_")
VALUES = ("bot", "", "Notes v1.2", "3", 3, 3.0, -0.0, 10**30, True, False)
NO_NAMES = ("", "a b", "a.b", "..", "a\n", "\u00e9", 5)
NO_VALUES = (None, [1], {"w": 1}, (1,), b"x")
NO_ATTRIBUTES = ("class", "id", "name", "a b", 3)
#: A spec, a version and args.
CONTENTS = (("x.a", "1", ""), ("x.a", "2", "{}"), ("x.b.c", "1", "not looked at"), ("y.a", "1", ""))
NO_CONTENTS = (("x", "1", ""), ("x.", "1", ""), (None, "1", ""), ("x.a", "", ""), ("x.a", "1", 5))


class _Dice:
    """Draws changes that fit a model, with a wrong argument now and then."""

    def __init__(self, random):
        self.random = random
        self.made = 0

    def _one(self, good, bad=()):
        return self.random.choice(bad if bad and self.random.random() < 0.08 else good)

    def _some(self, good, bad):
        return [self._one(good, bad) for _ in range(self.random.randrange(4))]

    def _new(self):
        self.made += 1
        return f"c{self.made}"

    def _place(self, siblings, cells):
        kind = self.random.choice(["last", "last", "first", "before", "after"])
        if kind == "last":
            return {}
        if kind == "first":
            return {"first": self.random.random() < 0.8}
        return {kind: self._one(siblings or cells, cells)}

    def _marks(self):
        marks = {}
        if self.random.random() < 0.5:
            marks["cls"] = self._some(CLASSES, NO_NAMES)
        if self.random.random() < 0.5:
            names = self._some(ATTRIBUTES, NO_ATTRIBUTES)
            marks["attributes"] = {name: self._one(VALUES, NO_VALUES) for name in names}
        return marks

    def _content(self):
        spec, version, args = self._one(CONTENTS, NO_CONTENTS)
        return {"spec": spec, "version": version, "args": args}

    def _cells(self, cells):
        """Up to four of ``cells``, now and then with one that is not there or one twice."""
        count = self.random.choice([0, 1, 1, 1, 2, 2, 3, 4])
        some = self.random.sample(cells, min(count, len(cells)))
        if some and self.random.random() < 0.2:
            some.append(self.random.choice([*some, "nowhere"]))
        return some

    def change(self, model):
        """One change of a system that is like ``model``."""
        cells = list(model.cells)
        op = self.random.choices(list(WEIGHTS), list(WEIGHTS.values()))[0]
        return Change(
            op,
            self._arguments(op, model, cells),
            self.random.choice(["id", "term", "cell", "path", "step"]),
        )

    def _arguments(self, op, model, cells):
        cell, parent = self._one(cells, ["nowhere"]), self._one(cells, ["nowhere"])
        placed = [id for below in model.children.values() for id in below]
        # Most cells that go somewhere can: they have a name and are not root.
        named = [id for id in cells if id != ROOT and "name" in model.cells[id]] or cells
        if op in ("add", "attach"):
            place = self._place(model.children.get(parent), cells)
            if op == "attach":
                return {"cell": cell, "parent": parent, **place}
            name = {"name": self._one(NAMES, NO_NAMES)}
            content = self._content() if self.random.random() < 0.2 else {}
            return {
                "new": self._new(),
                "parent": parent,
                **name,
                **self._marks(),
                **content,
                **place,
            }
        if op == "make":
            name = self.random.choice([{}, {"name": self._one(NAMES, NO_NAMES)}])
            content = self._content() if self.random.random() < 0.2 else {}
            return {"new": self._new(), **name, **self._marks(), **content}
        if op == "clone":
            name = self.random.choice([{}, {"name": self._one(NAMES, NO_NAMES)}])
            small = [id for id in cells if len(model.below(id)) < 6]
            cell = self._one(small, ["nowhere"])
            return {"new": self._new(), "cell": cell, "subtree": self._one([True, False]), **name}
        if op in ("append", "prepend", "replace_children"):
            return {"parent": parent, "cells": self._cells(self._one([named], [cells]))}
        if op in ("before", "after", "replace_with"):
            beside = self._one(placed or cells, cells)
            siblings = model.children.get(model.parent(beside), cells)
            among = self.random.choice([named, siblings])
            return {"cell": beside, "cells": self._cells(self._one([among], [cells]))}
        if op == "wrap_all":
            return {"many": self._cells(self._one([placed or cells], [cells])), "parent": parent}
        if op in ("unwrap", "detach"):
            return {"many": self._cells(self._one([placed or cells], [cells]))}
        if op == "edit":
            name = {"name": self._one((*NAMES, None), NO_NAMES)}
            return {"cell": cell, **self.random.choice([{}, name]), **self._marks()}
        if op == "set_name":
            return {"cell": cell, "name": self._one((*NAMES, None), NO_NAMES)}
        if op == "set_class":
            return {"cell": cell, "names": self._some(CLASSES, NO_NAMES)}
        if op == "set_attributes":
            names = self._some(ATTRIBUTES, NO_ATTRIBUTES)
            return {"cell": cell, "attributes": {n: self._one(VALUES, NO_VALUES) for n in names}}
        if op == "set_content":
            return {"cell": cell, **self._content()}
        if op == "del_attribute":
            return {"cell": cell, "name": self._one(ATTRIBUTES, NO_ATTRIBUTES)}
        many = {"many": self._cells(cells)}
        if op in ("add_class", "remove_class"):
            return {**many, "names": self._some(CLASSES, NO_NAMES)}
        if op == "toggle_class":
            on = self.random.choice([{}, {"on": True}, {"on": False}])
            return {**many, "name": self._one(CLASSES, NO_NAMES), **on}
        name = {"name": self._one(ATTRIBUTES, NO_ATTRIBUTES)}
        if op == "remove_attribute":
            return {**many, **name}
        return {**many, **name, "value": self._one(VALUES, NO_VALUES)}


#: How often each change is drawn.
WEIGHTS = {
    "make": 6,
    "add": 40,
    "clone": 8,
    "append": 14,
    "prepend": 10,
    "before": 14,
    "after": 14,
    "replace_with": 8,
    "replace_children": 5,
    "detach": 6,
    "wrap_all": 10,
    "unwrap": 9,
    "set_name": 10,
    "set_attribute": 6,
    "remove_attribute": 6,
    "set_attributes": 4,
    "add_class": 5,
    "remove_class": 5,
    "toggle_class": 5,
    "set_class": 4,
    "set_content": 8,
    "attach": 14,
    "edit": 12,
    "del_attribute": 7,
}


def random_steps(random, count):
    """``count`` steps: a list of changes each, made as one. Most hold one change, some hold more."""
    model, dice, steps = Model(), _Dice(random), []
    for _ in range(count):
        trial, step = copy.deepcopy(model), []
        for _ in range(random.choice([1, 1, 1, 1, 1, 1, 2, 3, 5])):
            step.append(dice.change(trial))
            if _refusal(step[-1], trial):
                break
            if step[-1].op == "clone":
                # The ids of the copies inside it are known once the step is done.
                model = trial
                break
        else:
            model = trial
        steps.append(step)
        if random.random() < 0.02:
            steps.append([Change("init_store")])
    return steps


def outcomes(steps):
    """What the model says of each change that is reached: pairs of an op and a reason, or ``None``."""
    model, seen = Model(), set()
    for step in steps:
        trial = copy.deepcopy(model)
        for change in step:
            reasons = _refusal(change, trial)
            seen |= {(change.op, reason) for reason in reasons or {None}}
            if reasons:
                break
        else:
            model = trial
    return seen


def _refusal(change, model):
    """Do ``change`` on ``model``. The reasons when it is refused."""
    try:
        change.on_model(model)
    except No as no:
        return no.reasons
    return None


# --- playing them ---


async def play(steps, system):
    """Do ``steps`` on a new system and on the model. Raise ``AssertionError`` where they differ.

    Args:
        steps: Lists of changes. A list is one ``atomic``.
        system: An ``OpenStore`` on an empty store.
    """
    model, labels = Model(), system.memory
    await system.run(init_store())
    await system.run(Labels.ids.set({ROOT: ROOT}))
    for step in steps:
        trial, terms, reasons = copy.deepcopy(model), [], None
        for change in step:
            terms.append(change.term(trial, labels["ids"]))
            if reasons := _refusal(change, trial):
                break
        try:
            await system.run(terms[0] if len(terms) == 1 else kv.atomic(nu.Sequential(*terms)))
            outcome = None
        except Exception as error:
            outcome = type(error)
            assert reasons, f"{step} raised {error!r}, the model allows it"
        assert outcome in (reasons or {None}), f"{step} gave {outcome}, the model says {reasons}"
        if not reasons:
            model = trial
        stored = await system.stored()
        if not reasons and step[-1].op == "clone":
            _learn(step[-1].args["new"], model, stored, labels["ids"])
        _compare(model, stored, labels["ids"], step)


def _learn(copy, model, stored, ids):
    """Give the cells inside ``copy`` the ids of those at the same places in the system."""
    for label, id in zip(
        model.children[copy], stored["entries"][ids[copy]]["children"], strict=True
    ):
        ids[label] = id
        _learn(label, model, stored, ids)


def _compare(model, stored, ids, step):
    cells = {ids[label]: cell for label, cell in model.cells.items()}
    children = {ids[label]: [ids[c] for c in below] for label, below in model.children.items()}
    # Written out, 3, 3.0 and True differ.
    differ = {
        id for id in cells | stored["cells"] if _text(id, cells) != _text(id, stored["cells"])
    }
    assert not differ, f"after {step}: the cells {differ} differ"
    assert {id: entry["children"] for id, entry in stored["entries"].items()} == children, step
    assert stored["content"] == {ids[label]: c for label, c in model.content.items()}, step


def _text(id, cells):
    cell = cells.get(id)
    return cell and repr([cell.get("name"), cell["cls"], sorted(cell["attributes"].items())])


async def shortest(steps, fails):
    """The steps of ``steps`` that are still needed for ``await fails(steps)`` to be true."""
    # What comes after the first failure goes first. Then ever smaller pieces of the rest.
    passing, failing = 0, len(steps)
    while failing - passing > 1:
        middle = (passing + failing) // 2
        if await fails(steps[:middle]):
            failing = middle
        else:
            passing = middle
    steps = steps[:failing]
    size = len(steps)
    while size:
        start = 0
        while start < len(steps):
            fewer = steps[:start] + steps[start + size :]
            if await fails(fewer):
                steps = fewer
            else:
                start += size
        size //= 2
    for at, step in enumerate(steps):
        for change in step:
            less = [other for other in steps[at] if other is not change]
            if less and await fails([*steps[:at], less, *steps[at + 1 :]]):
                steps = [*steps[:at], less, *steps[at + 1 :]]
    return steps


# --- other processes ---


def run_terms(path, terms, together, results):
    """In a process of its own: run each term on the store at ``path``, in step with the others.

    ``terms`` is a list of them, dumped by cloudpickle: pickle can't take an op. Puts a
    list of what each one raised, or ``None``, on ``results``.
    """
    raised = []
    with presets.sqlite_storage(path) as storage:
        ctx = nu.Context().bind(Navigator, Navigator(storage), Store)
        for term in cloudpickle.loads(terms):
            together.wait(60)
            try:
                nu.run(term, ctx)
                raised.append(None)
            except Exception as error:
                raised.append(error)
    results.put(raised)


@nu.host
def hang(flag):
    """Say so by making the file ``flag``, then never come back."""
    Path(flag).touch()
    time.sleep(600)
