"""What the tests of ``lang`` and ``cell`` share: an open system, and the spec in plain Python.

- :class:`Cells`: a system on any storage that also tells which keys were read and what a watch heard.
- :class:`Tree`: the same cells as dicts and lists, with walks and paths by definition.
  Nothing in it is fast or clever, so it can be checked by eye against the spec.
- :class:`Meaning`: what a selector means on a ``Tree``, by definition too.
- :func:`grow`: a random system and its ``Tree``.
- :func:`random_selector` and :func:`spell`: a random selector, and one of the many ways to write it.
- :func:`smallest`: what is left of a failing case when nothing more can be taken out.
"""

from __future__ import annotations

import random
import re
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import combinations, pairwise
from typing import TYPE_CHECKING, Any

from virtuals import Navigator
from virtuals.codecs import BinaryCodec, NoOpCodec
from virtuals.observers.mem import InMemoryObserver
from virtuals.publishers.mem import InMemoryPublisher
from virtuals.storages.mem import InMemoryStorage
from virtuals.storages.sqlite import SQLiteStorage
from virtuals.tkv.transport import InMemoryTransport

import nu
from nu.core.reactive import ObserverProtocol
from nu.lang import is_null
from nucell.cell import Cell, add, make
from nucell.lang.selector import WORDS, Group, Holds, Part, Selector, Word
from nucell.store import ROOT, Store, init_store


if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator
    from pathlib import Path


__all__ = [
    "ATTRIBUTES",
    "BLANK",
    "CLASSES",
    "TO_MANY",
    "TO_ONE",
    "VALUES",
    "Cells",
    "Held",
    "Meaning",
    "Tree",
    "grow",
    "none",
    "open_cells",
    "random_selector",
    "seeded",
    "smallest",
    "spell",
]


#: Seconds a notice may take on a very busy machine. Reached only when something is broken.
PATIENCE = 30

#: The walks from one, by where they lead.
TO_ONE = ("parent", "first_child", "last_child", "next", "previous", "top")
TO_MANY = ("children", "descendants", "ancestors", "siblings", "next_all", "previous_all")


class Held(nu.Shape):
    """What a program under test keeps outside the system."""

    id = nu.StrRef.slot()
    text = nu.StrRef.slot()
    log = nu.ListRef.slot(object)


# --- an open system ---


@dataclass
class Cells:
    """A system to run terms against."""

    ctx: nu.Context
    publisher: InMemoryPublisher
    observer: InMemoryObserver
    #: What ``Held`` is bound to.
    held: dict
    #: Every key asked for, in order. Clear it before what is measured.
    keys: list[tuple]
    #: Every key a scan came by, in order. Stays empty on memory, which has nothing to decode.
    scanned: list[tuple]

    async def run(self, term: nu.Nu) -> Any:
        """Evaluate ``term`` on the event loop."""
        return (await nu.arun(term, self.ctx))[0]

    def run_sync(self, term: nu.Nu) -> Any:
        """Evaluate ``term`` with no event loop."""
        return nu.run(term, self.ctx)[0]

    def made(self, op: Callable, *args: object, **kwargs: object) -> str:
        """Run an op that takes ``into=`` and return the new id. For making ready, so not validated."""
        nu.run(op(*args, into=Held.id, **kwargs), self.ctx, skip_validation=True)
        return self.held["id"]

    def read(self, *at: str) -> list[str]:
        """The cells asked for under ``at``, eg ``"cells"`` or ``"indexes", "cells", "parent"``, each once."""
        rows = [key[1:] for key in self.keys if key[1 : len(at) + 1] == at]
        return list(dict.fromkeys(row[len(at)] for row in rows if len(row) > len(at)))

    async def listen(self, watch: nu.Nu, told: Callable[[str], object]) -> None:
        """Open ``watch`` and hand every notice from now on to ``told``, on another thread."""
        self.settle()
        (await self.run(watch)).bind(told)

    def settle(self) -> None:
        """Return once every notice of what was committed so far is delivered."""
        self.publisher.flush(PATIENCE)
        self.observer.flush(PATIENCE)


@contextmanager
def open_cells(kind: str, tmp_path: Path) -> Iterator[Cells]:
    """An empty system on ``memory`` or ``sqlite``."""
    keys: list[tuple] = []
    scanned: list[tuple] = []
    codec = (NoOpCodec if kind == "memory" else BinaryCodec)()
    encode, decode = codec.encode_key, codec.decode_key

    def encode_key(key: tuple) -> object:
        keys.append(key)
        return encode(key)

    def decode_key(encoded: object) -> tuple:
        scanned.append(decode(encoded))
        return scanned[-1]

    codec.encode_key, codec.decode_key = encode_key, decode_key
    transport = InMemoryTransport()
    with InMemoryPublisher(transport=transport) as pub, InMemoryObserver(transport) as obs:
        stack = {"codec": codec, "publisher": pub}
        if kind == "sqlite":
            storage = SQLiteStorage(path=str(tmp_path / "store.db"), **stack)
        else:
            storage = InMemoryStorage(**stack)
        with storage:
            ctx = nu.Context().bind(Navigator, Navigator(storage), Store)
            ctx = ctx.bind(ObserverProtocol, obs).bind(dict, held := {}, Held)
            cells = Cells(ctx, pub, obs, held, keys, scanned)
            cells.run_sync(init_store())
            yield cells


# --- the spec, by brute force ---


@dataclass
class Tree:
    """Cells and their children as plain data."""

    #: By id: its name or ``None``, its class, its attributes.
    cells: dict[str, tuple[str | None, list, dict]]
    #: By id: the ids of its children, in order.
    kids: dict[str, list[str]]

    def parent(self, id: str) -> str | None:
        return next((above for above, kids in self.kids.items() if id in kids), None)

    def ancestors(self, id: str) -> list[str]:
        above = self.parent(id)
        return [] if above is None else [above, *self.ancestors(above)]

    def descendants(self, id: str, depth: int | None = None) -> list[str]:
        """``depth`` levels of them. A child has as many above it as ``id`` and one more."""
        most = len(self.ancestors(id)) + (len(self.cells) if depth is None else depth)
        return [found for found in self.below(id) if len(self.ancestors(found)) <= most]

    def below(self, id: str) -> list[str]:
        return [found for kid in self.kids[id] for found in (kid, *self.below(kid))]

    def siblings(self, id: str) -> list[str]:
        above = self.parent(id)
        return [] if above is None else [kid for kid in self.kids[above] if kid != id]

    def children(self, id: str) -> list[str]:
        return self.kids[id]

    def first_child(self, id: str) -> str | None:
        return _first(self.kids[id])

    def last_child(self, id: str) -> str | None:
        return _first(self.kids[id][::-1])

    def _row(self, id: str) -> list[str]:
        """The children of its parent, it too. It alone when it has no parent."""
        above = self.parent(id)
        return [id] if above is None else self.kids[above]

    def next_all(self, id: str) -> list[str]:
        row = self._row(id)
        return row[row.index(id) + 1 :]

    def previous_all(self, id: str) -> list[str]:
        row = self._row(id)
        return row[: row.index(id)][::-1]

    def next(self, id: str) -> str | None:
        return _first(self.next_all(id))

    def previous(self, id: str) -> str | None:
        return _first(self.previous_all(id))

    def top(self, id: str) -> str:
        return [id, *self.ancestors(id)][-1]

    def is_top(self, id: str) -> bool:
        return self.parent(id) is None

    def contains(self, id: str, other: str) -> bool:
        return other in (id, *self.below(id))

    def is_before(self, id: str, other: str) -> bool:
        whole = [self.top(id), *self.below(self.top(id))]
        return other in whole and whole.index(id) < whole.index(other)

    def of_many(self, step: str, ids: list[str], *args: object) -> list[str]:
        """What ``step``, the name of a walk above, finds from each of ``ids``, each once."""
        found = [getattr(self, step)(id, *args) for id in ids]
        many = [one if isinstance(one, list) else [one] for one in found]
        return list(dict.fromkeys(id for some in many for id in some if id is not None))

    def with_class(self, ids: list[str], classes: list[str]) -> list[str]:
        return [id for id in ids if all(word in self.cells[id][1] for word in classes)]

    def with_attribute(self, ids: list[str], name: str, *value: object) -> list[str]:
        """Those that have it, or have it as ``value``."""
        having = [id for id in ids if name in self.cells[id][2]]
        return [id for id in having if not value or self.cells[id][2][name] == value[0]]

    def path(self, id: str) -> str | None:
        *line, top = [id, *self.ancestors(id)]
        return "/" + "/".join(self.cells[at][0] for at in line[::-1]) if top == ROOT else None

    def follow(self, start: str, path: str) -> str | None:
        """Where a valid ``path`` leads to from ``start``."""
        at: str | None = ROOT if path.startswith("/") else start
        for step in path.removeprefix("/").split("/"):
            if at is not None and step == "..":
                at = self.parent(at)
            elif at is not None and step not in (".", ""):
                at = next((kid for kid in self.kids[at] if self.cells[kid][0] == step), None)
        return at

    def __str__(self) -> str:
        def line(id: str, depth: int) -> list[str]:
            name, cls, attributes = self.cells[id]
            own = f"{'  ' * depth}{name or '(no name)'} #{id} {cls or ''} {attributes or ''}"
            return [own, *(row for kid in self.kids[id] for row in line(kid, depth + 1))]

        tops = [id for id in self.cells if self.parent(id) is None]
        return "\n".join(row for top in tops for row in line(top, 0))


class Meaning:
    """What selectors mean on ``tree`` as it is now: every rule as the spec says it."""

    def __init__(self, tree: Tree) -> None:
        self.tree = tree
        #: By join: every two cells that stand to each other like that.
        self.pairs = {
            " ": {(above, id) for id in tree.cells for above in tree.ancestors(id)},
            ">": {(above, id) for above, kids in tree.kids.items() for id in kids},
            "+": {two for kids in tree.kids.values() for two in pairwise(kids)},
            "~": {two for kids in tree.kids.values() for two in combinations(kids, 2)},
        }

    def select(self, start: str, selector: Selector) -> list[str]:
        fitting = self.fitting(selector, start)
        return [id for id in self.tree.below(start) if id in fitting]

    def matches(self, id: str, selector: Selector) -> bool:
        return id in self.fitting(selector, id)

    def closest(self, id: str, selector: Selector) -> str | None:
        fitting = self.fitting(selector, id)
        return next((at for at in [id, *self.tree.ancestors(id)] if at in fitting), None)

    def fitting(self, selector: Selector, scope: str) -> set[str]:
        """All cells of the system that ``selector`` describes, when ``scope`` is ``:scope``."""
        found = set()
        for first, *others in selector.lines:
            found |= self._last(self._having(first, scope), others, scope)
        return found

    def _last(self, found: set[str], parts: Iterable[Part], scope: str) -> set[str]:
        """The cells the last of ``parts`` can be, when they go on from one of ``found``."""
        for part in parts:
            joined = {right for left, right in self.pairs[part.join] if left in found}
            found = joined & self._having(part, scope)
        return found

    def _having(self, part: Part, scope: str) -> set[str]:
        """The cells with every test of ``part``."""
        having = set(self.tree.cells)
        for test in part.tests:
            having &= self._passing(test, scope)
        return having

    def _passing(self, test: Holds | Word | Group, scope: str) -> set[str]:
        every, pairs = set(self.tree.cells), self.pairs
        if isinstance(test, Holds):
            return {id for id in every if self._holds(id, test)}
        if isinstance(test, Word):
            return {
                "scope": lambda: {scope},
                "root": lambda: every - {inside for _, inside in pairs[">"]},
                "empty": lambda: every - {above for above, _ in pairs[">"]},
                "first-child": lambda: every - {right for _, right in pairs["+"]},
                "last-child": lambda: every - {left for left, _ in pairs["+"]},
            }[test.word]()
        if test.word == "has":
            lines = test.selector.lines
            return {id for id in every if any(self._last({id}, line, scope) for line in lines)}
        inside = self.fitting(test.selector, scope)
        return inside if test.word == "is" else every - inside

    def _holds(self, id: str, test: Holds) -> bool:
        name, cls, attributes = self.tree.cells[id]
        what = {k: [_text(v)] for k, v in attributes.items()}
        what |= {"id": [id], "class": cls, "name": [] if name is None else [name]}
        texts, value = what.get(test.name, []), test.value
        if test.sign in ("", "="):
            return value in texts if test.sign else bool(texts)
        size = len(value)
        cuts = {
            "^=": lambda text: [text[:size]],
            "$=": lambda text: [text[-size:]],
            "*=": lambda text: [text[n : n + size] for n in range(len(text))],
        }
        return size > 0 and any(value in cuts[test.sign](text) for text in texts)


def _first(ids: list[str]) -> str | None:
    return ids[0] if ids else None


def _text(value: object) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


# --- random cases ---


#: What counts as whitespace in a selector.
BLANK = " \t\r\n\f"

SLUG = re.compile("[A-Za-z0-9_-]+")

NAMES = ("a", "b", "c", "cls")
CLASSES = ("web", "a", "x-1")
ATTRIBUTES = ("n", "a", "cls", "Id")
VALUES = ("a", "3", 3, 3.0, True, False, "true", "", 'a "b" \\', "x > .y", " pad ", "a]b", "é", -1)


def seeded(seed: int) -> random.Random:
    """The same rolls on every run."""
    return random.Random(seed)  # noqa: S311


def grow(cells: Cells, rng: random.Random, size: int) -> Tree:
    """Make about ``size`` random cells, some moved, some taken out, and return them as a ``Tree``."""
    tree = Tree({ROOT: (None, [], {})}, {ROOT: []})

    def free(parent: str, id: str | None = None) -> list[str]:
        taken = {tree.cells[kid][0] for kid in tree.kids[parent] if kid != id}
        return [name for name in NAMES if name not in taken]

    for _ in range(size):
        parent, first = rng.choice(list(tree.cells)), rng.random() < 0.3
        if rng.random() < 0.05 or not free(parent):
            id, cell = cells.made(make), (None, [], {})
        else:
            name = rng.choice(free(parent))
            cls = [c for c in CLASSES if rng.random() < 0.4]
            attributes = {a: rng.choice(VALUES) for a in ATTRIBUTES if rng.random() < 0.4}
            cell = (name, cls, attributes)
            id = cells.made(add, parent, name, cls=cls, attributes=attributes, first=first)
            tree.kids[parent].insert(0 if first else len(tree.kids[parent]), id)
        tree.cells[id], tree.kids[id] = cell, []
    for _ in range(size // 3):
        id, parent = rng.choice(list(tree.cells)), rng.choice(list(tree.cells))
        name, away = tree.cells[id][0], rng.random() < 0.3
        if id == ROOT or name is None:
            continue
        if not away and (name not in free(parent, id) or id in (parent, *tree.ancestors(parent))):
            continue
        cells.run_sync(Cell.from_id(id).detach() if away else Cell.from_id(parent).append(id))
        for kids in tree.kids.values():
            if id in kids:
                kids.remove(id)
        if not away:
            tree.kids[parent].append(id)
    return tree


def random_selector(
    rng: random.Random,
    ids: tuple[str, ...],
    values: Callable[[], str] | None = None,
    *,
    deep: int = 2,
    lines: tuple[int, ...] = (1, 1, 1, 2, 3),
) -> Selector:
    """A random selector, with ``deep`` groups in each other at most.

    ``values`` makes the value of an attribute.
    """

    def holds() -> Holds:
        kind = rng.choice(("name", "name", "class", "class", "id", "", ""))
        slugs = {"name": NAMES, "class": CLASSES, "id": ids}
        name = kind or rng.choice(ATTRIBUTES)
        if rng.random() < 0.25:
            return Holds(name)
        value = _text(rng.choice(VALUES))
        if kind:
            value = rng.choice(slugs[kind])
        elif values:
            value = values()
        if rng.random() < 0.7:
            return Holds(name, "=", value)
        start = rng.randrange(len(value) + 1)
        return Holds(name, rng.choice(("^=", "$=", "*=")), value[start : start + rng.randrange(4)])

    def test(deep: int, in_has: bool) -> Holds | Word | Group:
        roll = rng.random()
        if roll < 0.15:
            return Word(rng.choice(WORDS))
        if roll < 0.4 and deep:
            word = rng.choice(("is", "not") if in_has else ("is", "not", "has"))
            return Group(word, selector(deep - 1, in_has or word == "has", joined=word == "has"))
        return holds()

    def part(join: str, deep: int, in_has: bool) -> Part:
        count = rng.choice((0, 0, 1, 1, 1, 1, 2, 3))
        return Part(tuple(test(deep, in_has) for _ in range(count)), join)

    def selector(deep: int, in_has: bool, joined: bool) -> Selector:
        def line() -> tuple[Part, ...]:
            count = rng.choice((1, 1, 1, 2, 2, 3, 4))
            joins = [rng.choice("  >+~") if n or joined else "" for n in range(count)]
            return tuple(part(join, deep, in_has) for join in joins)

        return Selector(tuple(line() for _ in range(rng.choice(lines))))

    return selector(deep, in_has=False, joined=False)


def spell(rng: random.Random, selector: Selector) -> str:
    """One of the ways to write ``selector``, picked at random."""

    def blanks(least: int = 0) -> str:
        return "".join(rng.choice(BLANK) for _ in range(max(least, rng.choice((0, 0, 1, 2)))))

    def value(text: str) -> str:
        edges = BLANK + '"'
        bare = text and "]" not in text and text[0] not in edges and text[-1] not in edges
        if bare and rng.random() < 0.6:
            return text
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'

    def test(test: Holds | Word | Group, first: bool) -> str:
        if isinstance(test, Word):
            return f":{test.word}"
        if isinstance(test, Group):
            return f":{test.word}({lines(test.selector)})"
        short = {"name": "", "class": ".", "id": "#"}.get(test.name)
        if short is not None and (short or first) and SLUG.fullmatch(test.value):
            if test.sign == "=" and rng.random() < 0.6:
                return short + test.value
        rest = f"{test.sign}{blanks()}{value(test.value)}{blanks()}" if test.sign else ""
        return f"[{blanks()}{test.name}{blanks()}{rest}]"

    def line(parts: tuple[Part, ...]) -> str:
        text = ""
        for n, part in enumerate(parts):
            if part.join == " ":
                # At the start of a line in ``:has`` it goes without saying.
                text += blanks(least=1 if n else 0)
            elif part.join:
                text += blanks() + part.join + blanks()
            tests = "".join(test(one, not i) for i, one in enumerate(part.tests))
            # ``*`` may stand before any tests but a name, and has to when there are none.
            star = not SLUG.match(tests) and (not tests or rng.random() < 0.2)
            text += "*" * star + tests
        return text

    def lines(selector: Selector) -> str:
        return ",".join(blanks() + line(parts) + blanks() for parts in selector.lines)

    return lines(selector)


def smallest(case: Any, fails: Callable[[Any], bool]) -> Any:
    """``case``, a text or a tuple, with one item after another left out for as long as it fails."""
    n = 0
    while n < len(case):
        less = case[:n] + case[n + 1 :]
        if less and fails(less):
            case, n = less, 0
        else:
            n += 1
    return case


def none(value: object) -> object:
    """``value``, with ``None`` for a NULL."""
    return None if is_null(value) else value
