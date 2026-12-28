r"""Selectors: text that says which cells are meant.

::

    selector  =  line ( "," line )*

    line      =  part ( join part )*

    join      =  " " / ">" / "+" / "~"

    part      =  ( name / "*" ) test*
              /  test+

    test      =  "#" id
              /  "." class
              /  "[" attribute ( ( "=" / "^=" / "$=" / "*=" ) value )? "]"
              /  ":scope" / ":root" / ":empty" / ":first-child" / ":last-child"
              /  ":is(" selector ")"
              /  ":not(" selector ")"
              /  ":has(" join? line ( "," join? line )* ")"

    value     =  '"' text '"'
              /  anything up to "]"

``draft``, ``#h1`` and ``.web`` are short for ``[name=draft]``, ``[id=h1]`` and
``[class=web]``.

``a b`` is a ``b`` somewhere inside an ``a``, ``a > b`` one directly inside,
``a + b`` one right after it and ``a ~ b`` one anywhere after it, under the same
parent. Only in ``:has`` a line can start with one of these: it is about the
cell the ``:has`` is on. ``:has`` can't be inside another ``:has``.

A value needs quotes when it is empty, has a ``]`` in it, or starts or ends
with a space or a quote. Between quotes, ``\"`` is a quote and ``\\`` a
backslash. Not more than 64 parts can be joined, those of the groups inside them
counted too. Whitespace is free around ``>``, ``+``, ``~`` and ``,``, inside
``[ ]`` and ``( )``, and at both ends.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import TypeAlias

from .slug import SLUG


__all__ = ["Group", "Holds", "Line", "Part", "Selector", "Test", "Word", "parse_selector"]


@dataclass(frozen=True, slots=True)
class Holds:
    """``[icon=bot]``: something the cell has.

    Attributes:
        name: ``id``, ``name``, ``class`` or the name of an attribute.
        sign: How its text compares with ``value``: ``=``, ``^=``, ``$=`` or
            ``*=``. ``""``: any will do.
        value: The text to compare with.
    """

    name: str
    sign: str = ""
    value: str = ""


@dataclass(frozen=True, slots=True)
class Word:
    """``:empty``: a test that is one word, one of ``WORDS``."""

    word: str


@dataclass(frozen=True, slots=True)
class Group:
    """``:not(a, b)``: a test made of other selectors. ``word`` is one of ``GROUPS``."""

    word: str
    selector: Selector


Test: TypeAlias = Holds | Word | Group


@dataclass(frozen=True, slots=True)
class Part:
    """What one cell must have: every test. No tests, as in ``*``: any cell.

    ``join`` is how it stands to the part before it: ``" "``, ``>``, ``+`` or
    ``~``. The first part of a line has ``""``, but in ``:has`` it has the join
    to the cell the ``:has`` is on.
    """

    tests: tuple[Test, ...]
    join: str = ""


#: Parts joined together. The last one is the cell that is meant.
Line: TypeAlias = tuple[Part, ...]


@dataclass(frozen=True, slots=True)
class Selector:
    """A parsed selector: its lines. One that fits is enough."""

    lines: tuple[Line, ...]


@lru_cache(maxsize=1024)
def parse_selector(text: str) -> Selector:
    """The selector written in ``text``.

    Raises:
        ValueError: The text is not a selector.
    """
    return _Parser(text).whole()


WORDS = ("scope", "root", "empty", "first-child", "last-child")
GROUPS = ("is", "not", "has")

#: How many parts a selector can go through one inside the other: joined, and in groups in them.
DEEPEST = 64

_BLANK = " \t\r\n\f"
_SPACE = re.compile(f"[{_BLANK}]*")
_SIGN = re.compile(r"[\^$*]?=")
_QUOTED = re.compile(r'"((?:[^"\\]|\\["\\])*)')
_ESCAPE = re.compile(r"\\(.)")


class _Parser:
    """Reads ``text`` from ``pos`` on. One method per rule, each moves ``pos`` behind what it read."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0
        self.in_has = False
        #: How many groups are open here.
        self.open = 0
        #: The most parts any group of the line that is read goes through.
        self.inner = 0

    def whole(self) -> Selector:
        selector = self.selector()
        if self.pos < len(self.text):
            raise self.unexpected()
        return selector

    def selector(self, *, joined: bool = False) -> Selector:
        """Lines, up to what is no part of them. ``joined``: each starts with a join."""
        lines = [self.line(joined)]
        while self.take(","):
            lines.append(self.line(joined))
        return Selector(tuple(lines))

    def line(self, joined: bool) -> Line:
        around, self.inner = self.inner, 0
        self.space()
        start = self.pos
        parts = self.parts(joined)
        deep = len(parts) + self.inner
        if deep > DEEPEST:
            raise self.too_deep(start)
        self.inner = max(around, deep)
        return parts

    def parts(self, joined: bool) -> Line:
        start, join = self.pos, self.join()
        if join and not joined:
            why = f"nothing stands before {join!r}, write ':scope' there for the cell to start from"
            raise self.refused(why, start)
        parts = [Part(self.tests(), join or " " if joined else "")]
        while True:
            apart = self.space()
            if self.pos == len(self.text) or self.at(",", ")"):
                return tuple(parts)
            join = self.join() or (" " if apart else "")
            if not join:
                raise self.unexpected()
            parts.append(Part(self.tests(), join))

    def join(self) -> str:
        """The ``>``, ``+`` or ``~`` that is here, with the space after it. ``""``: none is."""
        join = self.text[self.pos] if self.at(">", "+", "~") else ""
        if join:
            self.pos += 1
            self.space()
        return join

    def tests(self) -> tuple[Test, ...]:
        """All tests of one part."""
        start, tests = self.pos, []
        if not self.take("*") and (name := SLUG.match(self.text, self.pos)):
            self.pos = name.end()
            tests.append(Holds("name", "=", name[0]))
        while self.at("#", ".", "[", ":"):
            tests.append(self.test())
        if self.pos == start:
            raise self.refused("expected a name, '*', '#', '.', '[' or ':'")
        return tuple(tests)

    def test(self) -> Test:
        if self.take("#"):
            return Holds("id", "=", self.slug("an id"))
        if self.take("."):
            return Holds("class", "=", self.slug("a class"))
        return self.holds() if self.take("[") else self.word()

    def holds(self) -> Holds:
        self.space()
        name = self.slug("an attribute")
        self.space()
        if self.take("]"):
            return Holds(name)
        sign = _SIGN.match(self.text, self.pos)
        if sign is None:
            raise self.refused("expected ']', '=', '^=', '$=' or '*='")
        self.pos = sign.end()
        self.space()
        value = self.quoted() if self.at('"') else self.bare()
        self.close("]")
        return Holds(name, sign[0], value)

    def quoted(self) -> str:
        start, quoted = self.pos, _QUOTED.match(self.text, self.pos)
        self.pos = quoted.end()
        if self.at("\\"):
            raise self.refused(r"only \" and \\ are escapes")
        if not self.take('"'):
            raise self.refused("the quote is never closed", start)
        self.space()
        return _ESCAPE.sub(r"\1", quoted[1])

    def bare(self) -> str:
        end = self.text.find("]", self.pos)
        if end == -1:
            raise self.refused("expected ']'", len(self.text))
        value = self.text[self.pos : end].rstrip(_BLANK)
        if not value:
            raise self.refused('expected a value, write "" for an empty one')
        if value.endswith('"'):
            raise self.refused("a value that ends with a quote goes between quotes")
        self.pos = end
        return value

    def word(self) -> Word | Group:
        """What starts with ``:``."""
        start = self.pos
        self.pos += 1
        word = SLUG.match(self.text, self.pos)
        word = word[0] if word else ""
        if word not in WORDS + GROUPS:
            *most, last = (f":{known}" for known in GROUPS + WORDS)
            why = f"expected one of {', '.join(most)} or {last}"
            raise self.refused(why, start)
        self.pos += len(word)
        if word in WORDS:
            return Word(word)
        if word == "has" and self.in_has:
            why = "':has' can't be in another ':has', write ':has(a b)' for ':has(a:has(b))'"
            raise self.refused(why, start)
        if not self.take("("):
            raise self.refused(f"expected '(', as in ':{word}(.web)'")
        if self.open == DEEPEST:
            raise self.too_deep(start)
        around, self.in_has = self.in_has, self.in_has or word == "has"
        self.open += 1
        selector = self.selector(joined=word == "has")
        self.open -= 1
        self.in_has = around
        self.close(")")
        return Group(word, selector)

    # --- the small steps ---

    def at(self, *signs: str) -> bool:
        """Whether one of ``signs`` is next."""
        return self.text.startswith(signs, self.pos)

    def take(self, sign: str) -> bool:
        """Go over ``sign``, if it is next."""
        there = self.at(sign)
        self.pos += there * len(sign)
        return there

    def close(self, sign: str) -> None:
        if not self.take(sign):
            raise self.refused(f"expected {sign!r}")

    def space(self) -> bool:
        """Go over whitespace. Whether there was any."""
        start, self.pos = self.pos, _SPACE.match(self.text, self.pos).end()
        return self.pos > start

    def slug(self, what: str) -> str:
        slug = SLUG.match(self.text, self.pos)
        if slug is None:
            raise self.refused(f"expected {what}")
        self.pos = slug.end()
        return slug[0]

    # --- what is wrong ---

    def unexpected(self) -> ValueError:
        """Something else is here than what can come after a part."""
        found = self.text[self.pos]
        if found == "*" or SLUG.match(found):
            return self.refused(f"unexpected {found!r}, a name or '*' goes first or after a space")
        return self.refused(f"unexpected {found!r}, expected a space, '>', '+', '~' or ','")

    def too_deep(self, start: int) -> ValueError:
        return self.refused(f"more than {DEEPEST} parts are joined or in each other", start)

    def refused(self, why: str, pos: int | None = None) -> ValueError:
        pos = self.pos if pos is None else pos
        if self.text.startswith("@", pos):
            why = "'@' is kept for Specs and finds nothing yet, use a name, '.' or '['"
        return ValueError(f"selector {self.text!r}, position {pos}: {why}")
