"""Selectors: what text parses to, and what is refused."""

from __future__ import annotations

import re

import pytest
from cell_model import BLANK, random_selector, seeded, smallest, spell

from nucell.lang.selector import Group, Holds, Part, Selector, Word, parse_selector


def named(name):
    return Holds("name", "=", name)


def classed(name):
    return Holds("class", "=", name)


def line(*parts):
    """A line: parts of one test each, or none for ``None``, with their joins between them."""
    joins = ["", *parts[1::2]]
    tests = [() if test is None else (test,) for test in parts[::2]]
    return tuple(map(Part, tests, joins))


def one(*tests):
    """The selector of one part with these tests."""
    return Selector(((Part(tests),),))


A, B, C = named("a"), named("b"), named("c")

#: The grammar of the spec. First every ``[..]`` becomes a sign, then every group, the innermost first.
_S, _SLUG = f"[{BLANK}]*", "[A-Za-z0-9_-]+"
_VALUE = rf'(?:"(?:[^"\\]|\\["\\])*"|(?!["{BLANK}])[^\]]*[^\]"{BLANK}])'
HOLDS = re.compile(rf"\[{_S}{_SLUG}{_S}(?:[\^$*]?={_S}{_VALUE}{_S})?\]")
_WORD = rf":(?:scope|root|empty|first-child|last-child)(?!{_SLUG})"


def _selector(done, joined=False):
    """The pattern of a selector in which ``done`` are the signs of what was read before."""
    test = rf"(?:[#.]{_SLUG}|{_WORD}|[{done}])"
    part = rf"(?:(?:{_SLUG}|\*){test}*|{test}+)"
    start = f"(?:[>+~]{_S})?" if joined else ""
    line = rf"{_S}{start}{part}(?:(?:{_S}[>+~]{_S}|[{BLANK}]+){part})*{_S}"
    return f"{line}(?:,{line})*"


HAS = re.compile(rf":has\({_selector('§', joined=True)}\)")
WITHOUT_HAS = re.compile(rf":(?:is|not)\({_selector('§')}\)")
WITH_HAS = re.compile(rf":(?:is|not)\({_selector('§¤')}\)")
WHOLE = re.compile(_selector("§¤"))


def allowed(text):
    """Whether the grammar has ``text``. It has no ``§`` and no ``¤``."""
    text, before = HOLDS.sub("§", text), None
    while text != before:
        before = text
        text = HAS.sub("¤", WITHOUT_HAS.sub("§", text))
        text = WITH_HAS.sub("¤", text) if text == before else text
    return WHOLE.fullmatch(text) is not None


def value(text):
    """The one value in a selector like ``[a=b]``."""
    (((test,),),) = ([part.tests for part in line] for line in parse_selector(text).lines)
    return test.value if test.sign else None


@pytest.mark.parametrize(
    ("text", "parsed"),
    [
        (".web", one(classed("web"))),
        ("*", one()),
        ("#h1", one(Holds("id", "=", "h1"))),
        ("draft", one(named("draft"))),
        ("[icon]", one(Holds("icon"))),
        ("[icon=bot]", one(Holds("icon", "=", "bot"))),
        ("[icon^=bot]", one(Holds("icon", "^=", "bot"))),
        ("[icon$=bot]", one(Holds("icon", "$=", "bot"))),
        ("[icon*=bot]", one(Holds("icon", "*=", "bot"))),
        ("a b", Selector((line(A, " ", B),))),
        ("a > b", Selector((line(A, ">", B),))),
        ("a + b", Selector((line(A, "+", B),))),
        ("a ~ b", Selector((line(A, "~", B),))),
        ("a > * .c", Selector((line(A, ">", None, " ", classed("c")),))),
        ("* * > *", Selector((line(None, " ", None, ">", None),))),
        ("a ~ b + c", Selector((line(A, "~", B, "+", C),))),
        ("a, b", Selector((line(A), line(B)))),
        ("a b, *, c > a", Selector((line(A, " ", B), line(None), line(C, ">", A)))),
        ("draft.web[icon=bot]", one(named("draft"), classed("web"), Holds("icon", "=", "bot"))),
        ("[icon]#h1.web", one(Holds("icon"), Holds("id", "=", "h1"), classed("web"))),
        (".a.a", one(classed("a"), classed("a"))),
        ("1.5", one(named("1"), classed("5"))),
        ("-_-", one(named("-_-"))),
        (":scope", one(Word("scope"))),
        ("a:root", one(A, Word("root"))),
        (":empty:first-child:last-child", one(*map(Word, ("empty", "first-child", "last-child")))),
        ("empty", one(named("empty"))),
        (":is(a)", one(Group("is", one(A)))),
        ("a:is(b, c)", one(A, Group("is", Selector((line(B), line(C)))))),
        (":not(a b)", one(Group("not", Selector((line(A, " ", B),))))),
        (":not(:is(a)).a", one(Group("not", one(Group("is", one(A)))), classed("a"))),
        ("is", one(named("is"))),
    ],
)
def test_parses(text, parsed):
    assert parse_selector(text) == parsed


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        ("a", [(Part((A,), " "),)]),
        ("> a", [(Part((A,), ">"),)]),
        ("+ a > b", [(Part((A,), "+"), Part((B,), ">"))]),
        ("~ a, b", [(Part((A,), "~"),), (Part((B,), " "),)]),
        (":is(a)", [(Part((Group("is", one(A)),), " "),)]),
    ],
)
def test_a_line_in_has_is_joined_to_the_cell_it_is_on(text, lines):
    assert parse_selector(f":has({text})") == one(Group("has", Selector(tuple(lines))))


@pytest.mark.parametrize(
    ("text", "same"),
    [
        (" .board \n .web ", ".board .web"),
        (".board>status", ".board > status"),
        ("a+b~c", "a + b ~ c"),
        (".board\t>\r\n\f status", ".board > status"),
        ("a,b\n,\tc", "a, b, c"),
        ("[ icon ]", "[icon]"),
        ("[\ticon\n=\f bot\r]", "[icon=bot]"),
        ("[ icon ^= bot ]", "[icon^=bot]"),
        ('[icon= "bot" ]', "[icon=bot]"),
        (":is( a , b )", ":is(a, b)"),
        (":has(  >  a\n)", ":has(>a)"),
    ],
)
def test_whitespace_is_free_around_joins_inside_brackets_and_at_both_ends(text, same):
    assert parse_selector(text) == parse_selector(same)


@pytest.mark.parametrize(
    ("text", "tests"),
    [
        ("a.b", (A, classed("b"))),
        ("*.b", (classed("b"),)),
        ("[a].b", (Holds("a"), classed("b"))),
        (":empty.b", (Word("empty"), classed("b"))),
    ],
)
def test_tests_written_together_are_one_part_and_apart_are_two(text, tests):
    assert parse_selector(text) == one(*tests)
    assert len(parse_selector(text.replace(".b", " .b")).lines[0]) == 2


@pytest.mark.parametrize(
    "test", ["#h1", ".web", "[icon]", "#h1.web[icon=bot]", ":empty", ":not(a)"]
)
def test_a_star_before_other_tests_adds_nothing(test):
    assert parse_selector("*" + test) == parse_selector(test)


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("[icon]", None),
        ("[price=1.5]", "1.5"),
        ("[icon=lucide:bot]", "lucide:bot"),
        ("[icon=:bot]", ":bot"),
        ("[ title =  hello there ]", "hello there"),
        ("[name = a \t b]", "a \t b"),
        ('[t=5" > x \\ y]', '5" > x \\ y'),
        ("[a==b]", "=b"),
        ("[a='b']", "'b'"),
        ("[a=[b]", "[b"),
        ("[a=b), c > (]", "b), c > ("),
        ("[a=\\]", "\\"),
        ("[a=é ☃]", "é ☃"),
        ("[a=\u00a0b\u00a0]", "\u00a0b\u00a0"),
    ],
)
def test_a_value_with_no_quotes_goes_up_to_the_bracket(text, want):
    assert value(text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ('[icon=""]', ""),
        ('[icon="bot"]', "bot"),
        ('[ title = " Notes v1.2" ]', " Notes v1.2"),
        ('[t="\n"]', "\n"),
        (r'[t="a \"b\" \\ > :c]"]', r'a "b" \ > :c]'),
        (r'[t="\\"]', "\\"),
        (r'[t="\""]', '"'),
        (r'[t="\\\""]', r"\""),
        (r'[t="\\n"]', r"\n"),
        ('[t="é ☃"]', "é ☃"),
    ],
)
def test_quotes_hold_any_text_with_two_escapes(text, want):
    assert value(text) == want


@pytest.mark.parametrize(
    ("short", "long"),
    [
        ("draft", "[name=draft]"),
        ("#h1", "[id=h1]"),
        (".web", "[class=web]"),
        (".web", '[ class = "web" ]'),
        ("draft#h1.web", "[name=draft][id=h1][class=web]"),
        ("a > .b", "[name=a] > [class=b]"),
    ],
)
def test_the_short_forms_are_the_same_tests(short, long):
    assert parse_selector(short) == parse_selector(long)


PART = "expected a name, '*', '#', '.', '[' or ':'"
JOIN = "expected a space, '>', '+', '~' or ','"
FIRST = "a name or '*' goes first or after a space"
SIGN = "expected ']', '=', '^=', '$=' or '*='"
WORD = "expected one of :is, :not, :has, :scope, :root, :empty, :first-child or :last-child"
NESTED = "':has' can't be in another ':has', write ':has(a b)' for ':has(a:has(b))'"
SPECS = "'@' is kept for Specs and finds nothing yet, use a name, '.' or '['"


def start(join):
    return f"nothing stands before {join!r}, write ':scope' there for the cell to start from"


@pytest.mark.parametrize(
    ("text", "pos", "why"),
    [
        # a part is missing, or starts with something else
        ("", 0, PART),
        (" \n", 2, PART),
        (".board >", 8, PART),
        ("a > > b", 4, PART),
        ("a >> b", 3, PART),
        ("a + ~ b", 4, PART),
        ("a ]", 2, PART),
        ('"a"', 0, PART),
        ("é", 0, PART),
        ("\u00a0a", 0, PART),
        (",", 0, PART),
        ("a,", 2, PART),
        ("a,, b", 2, PART),
        ("a >, b", 3, PART),
        # nothing to start from
        (">", 0, start(">")),
        (" > .web", 1, start(">")),
        ("+ a", 0, start("+")),
        ("a, ~ b", 3, start("~")),
        (":is(> a)", 4, start(">")),
        ("a:not(b, + c)", 9, start("+")),
        (":has(:is(> a))", 9, start(">")),
        # a slug is missing
        (". web", 1, "expected a class"),
        ("a..b", 2, "expected a class"),
        (".é", 1, "expected a class"),
        ("#", 1, "expected an id"),
        ("# h1", 1, "expected an id"),
        ("[]", 1, "expected an attribute"),
        ("[ =a]", 2, "expected an attribute"),
        ("[*]", 1, "expected an attribute"),
        ("[:open]", 1, "expected an attribute"),
        # what can't come after a part
        ("draft*", 5, "unexpected '*', " + FIRST),
        ("*draft", 1, "unexpected 'd', " + FIRST),
        ("[a]b", 3, "unexpected 'b', " + FIRST),
        (":is(a)b", 6, "unexpected 'b', " + FIRST),
        ("a/b", 1, "unexpected '/', " + JOIN),
        ("a\u00a0b", 1, r"unexpected '\xa0', " + JOIN),
        ("a\vb", 1, r"unexpected '\x0b', " + JOIN),
        ("[a=b]]", 5, "unexpected ']', " + JOIN),
        ("a)", 1, "unexpected ')', " + JOIN),
        ("a (b)", 2, PART),
        (":scope(a)", 6, "unexpected '(', " + JOIN),
        # brackets and values
        ("[icon", 5, SIGN),
        ("[icon ", 6, SIGN),
        ("[icon:open]", 5, SIGN),
        ("[a b=c]", 3, SIGN),
        ("[a!=b]", 2, SIGN),
        ("[a~=b]", 2, SIGN),
        ("[a^ =b]", 2, SIGN),
        ("[icon=", 6, "expected ']'"),
        ("[icon=bot", 9, "expected ']'"),
        ('[title="Notes" v1]', 15, "expected ']'"),
        ('[t="a"', 6, "expected ']'"),
        ("[icon=]", 6, 'expected a value, write "" for an empty one'),
        ("[icon*= ]", 8, 'expected a value, write "" for an empty one'),
        ('[icon=a bot"]', 6, "a value that ends with a quote goes between quotes"),
        ('[icon= bot" ]', 7, "a value that ends with a quote goes between quotes"),
        ('[icon=:bot"]', 6, "a value that ends with a quote goes between quotes"),
        ('[t="a', 3, "the quote is never closed"),
        ('[t= "a]', 4, "the quote is never closed"),
        (r'[t="a\n"]', 5, r"only \" and \\ are escapes"),
        ('[t="a\\', 5, r"only \" and \\ are escapes"),
        # words and groups
        (":", 0, WORD),
        (":open", 0, WORD),
        (".web:open", 4, WORD),
        (".web :open", 5, WORD),
        ("a > :Empty", 4, WORD),
        ("a::root", 1, WORD),
        (":scoped", 0, WORD),
        (":not", 4, "expected '(', as in ':not(.web)'"),
        (":is (a)", 3, "expected '(', as in ':is(.web)'"),
        (":is()", 4, PART),
        (":not( )", 6, PART),
        (":has(>)", 6, PART),
        (":is(a,)", 6, PART),
        (":is(a", 5, "expected ')'"),
        (":is(a, :not(b)", 14, "expected ')'"),
        (":is(a]", 5, "unexpected ']', " + JOIN),
        (":has(a:has(b))", 6, NESTED),
        (":has(:is(a, :not(:has(b))))", 17, NESTED),
        # kept for later
        ("@std.run", 0, SPECS),
        ("a @b", 2, SPECS),
        ("a@b", 1, SPECS),
        (":is(@b)", 4, SPECS),
    ],
)
def test_refuses(text, pos, why):
    with pytest.raises(ValueError) as refused:
        parse_selector(text)
    assert str(refused.value) == f"selector {text!r}, position {pos}: {why}"


def test_has_beside_another_is_fine():
    assert parse_selector(":has(a):has(b), :is(:has(c)) :has(a)")


def test_equal_selectors_are_one_key_and_none_can_be_changed():
    assert parse_selector("a > b") != parse_selector("a b") != parse_selector("b a")
    assert parse_selector("[a]") != parse_selector('[a=""]') != parse_selector("[a=None]")
    assert len({parse_selector(text) for text in ("a>b", "a > b", "[name=a] >b")}) == 1
    with pytest.raises(AttributeError):
        parse_selector("a").lines = ()


def test_a_text_is_parsed_once_and_refused_every_time():
    assert parse_selector("parsed > once") is parse_selector("parsed > once")
    for _ in range(2):
        with pytest.raises(ValueError, match="position 1"):
            parse_selector("a/b")


def test_a_selector_may_be_very_long():
    assert len(parse_selector(".a" * 20_000).lines[0][0].tests) == 20_000
    assert len(parse_selector("a," * 20_000 + "b").lines) == 20_001
    assert value(f'[a="{chr(92) * 2 * 50_000}"]') == "\\" * 50_000


@pytest.mark.parametrize(
    ("text", "pos"),
    [
        ("a > " * 64 + "b", 0),
        ("b, " + "a > " * 64 + "b", 3),
        (":is(" * 64 + "b" + ")" * 64, 0),
        (":not(" * 20_000, 320),
        ("a " * 32 + ":has(> " + "a " * 31 + "b)", 0),
    ],
)
def test_a_selector_may_be_only_so_deep(text, pos):
    with pytest.raises(ValueError, match=f"position {pos}: more than 64 parts are joined or in "):
        parse_selector(text)


def test_as_deep_as_it_may_be():
    for text in (
        "a > " * 63 + "b",
        ":is(" * 63 + "b" + ")" * 63,
        "a " * 31 + ":has(" + "a " * 31 + "b)",
    ):
        parse_selector(f"b, {text}, {text}")


def test_a_random_selector_parses_to_what_it_was_written_from():
    seed = 2
    rng = seeded(seed)

    def text():
        return "".join(
            rng.choice('ab1 \t\n"\\][=>.#:*(),é☃\u00a0') for _ in range(rng.randrange(6))
        )

    for _ in range(5_000):
        selector = random_selector(rng, ("h1", "h-2"), values=text)
        written = spell(rng, selector)
        assert parse_selector(written) == selector, f"seed {seed}, {written!r}"


def test_random_text_parses_exactly_when_the_grammar_allows_it():
    seed = 3
    rng = seeded(seed)
    pieces = ["a", ".web", "#h1", "[a]", "[a=b]", '[a^="b"]', " ", *">+~,*)", *'.#[]"\\=:@, \n1é(']
    pieces += [":empty", ":is(", ":not(", ":has(", ":is(a)", ":has(> a)"]

    def garbage():
        if rng.random() < 0.5:
            return "".join(rng.choice(pieces) for _ in range(rng.randrange(8)))
        text = spell(rng, random_selector(rng, ("h1",)))
        for _ in range(rng.choice((1, 1, 2, 3))):
            at = rng.randrange(len(text) + 1)
            text = text[:at] + rng.choice(["", *pieces]) + text[at + rng.randrange(2) :]
        return text

    def wrong(text):
        """What is wrong with how ``text`` is taken, or ``None``."""
        try:
            selector = parse_selector(text)
        except ValueError as refused:
            said = re.match(rf"selector {re.escape(repr(text))}, position (\d+): .", str(refused))
            if not (said and int(said[1]) <= len(text)):
                return f"a bad message: {refused}"
            return "refused" if allowed(text) else None
        if not allowed(text):
            return "accepted"
        again = parse_selector(spell(seeded(0), selector))
        return None if again == selector else f"parsed as {selector}"

    parsed = 0
    for _ in range(10_000):
        text = garbage()
        parsed += allowed(text)
        if wrong(text):
            text = smallest(text, wrong)
            pytest.fail(f"seed {seed}, selector {text!r}: {wrong(text)}")
    assert 1_000 < parsed < 9_000
