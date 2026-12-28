# nucell-select

Selectors for [nucell](https://github.com/nustackdev/nucell), a reflective system of nu programs: a text that says which cells are meant.

```text
.board > .web:not(.draft)
```

**It isn't built yet.** The package is empty and holds the name. To find cells today, take a walk and a function, or the ready ones in `nucell.combiners`:

```python
team.descendants().filter(lambda c: c.cls.contains("web"))
descendants_by_class(team, ["web"])
```

nucell had selectors itself, and they were taken out to keep it small. What follows is the language as it was, what was learned from it, and where the code is.

## The language

```text
.web                        class web
draft.web                   named draft, with class web
[icon=bot]                  with this attribute and value
.board > status             a status directly inside a board
.done + *                   what comes right after a done one
.board:has(.late)           a board with a late one somewhere inside
.web:not(.draft), #h1       web but no draft, and the cell h1
```

It is a question about one cell: does it match? All else is made of that.

| From a cell | Gives |
| --- | --- |
| **matches** | whether it matches itself |
| **select** | the cells inside it that match, in tree order |
| **select one** | the first of them |
| **closest** | the first that matches of itself, its parent, and so on up |
| **filter**, **exclude**, of many cells | those that match, or that don't, in the order they came |

### The whole tree counts

A selector is always read against the whole tree the cell is in. The cell it is used from only says where to look.

```text
/
└── team   .board
    └── ideas   .web

from team     .board .web            ideas: the board may be the start, or above it
from team     :scope > .web          ideas: directly inside the start
from team     .board > .board        nothing
```

`:scope` is the cell it is used from. It is the only word whose meaning depends on the start.

### Tests

| | The cell |
| --- | --- |
| `draft` | has this name |
| `#h1` | has this id |
| `.web` | has this class |
| `[icon]` | has this attribute |
| `[icon=bot]` | has this attribute with this value |
| `[icon^=bo]` `[icon$=ot]` `[icon*=o]` | has it, and its value starts with, ends with, contains this |
| `*` | is any cell |
| `:scope` | is the one the selector is used from |
| `:root` | is the top of its tree |
| `:empty` | has no children |
| `:first-child` `:last-child` | has no sibling before it, after it |
| `:is(a, b)` | matches one of these selectors |
| `:not(a, b)` | matches none of these |
| `:has(b)` | has such a cell somewhere inside |
| `:has(> b)` `:has(+ b)` `:has(~ b)` | has one directly inside, right after it, anywhere after it |

Written together, all must hold: `draft.web[icon=bot]`. With a comma, one is enough: `.web, .service`.

### Joining

| | `b` is |
| --- | --- |
| `a b` | somewhere inside an `a` |
| `a > b` | directly inside an `a` |
| `a + b` | right after an `a`, under the same parent |
| `a ~ b` | anywhere after an `a`, under the same parent |

The last part is the cell that is meant.

### Text

```text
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
```

- Name, id, class and attribute are slugs: letters, digits, `-` and `_`. Case counts.
- Whitespace is free around `>`, `+`, `~` and `,`, inside `[ ]` and `( )`, and at both ends.
- A value needs quotes when it is empty, has a `]` in it, or starts or ends with a space or a quote. Between quotes, `\"` is a quote and `\\` a backslash, and there are no other escapes.
- A value is compared as text: `[count=3]` matches the number 3 and the text "3", `[done=true]` matches true. 3.0 is `3.0`, not `3`.
- Nothing starts with, ends with or contains an empty value.
- `[name=draft]`, `[id=h1]` and `[class=web]` are other ways to write `draft`, `#h1` and `.web`. So `[name^=note]` works too, and `[class^=we]` looks at each word of the class.

Refused with a `ValueError` that says the position, also when there is no cell to try it on:

- a line that starts with `>`, `+` or `~`, as nothing stands before it. Only in `:has` it can: there it is about the cell the `:has` is on. Elsewhere write `:scope > .web`
- `:has` inside `:has`, however deep
- more than 64 parts joined or in each other
- `@`, which is kept for Specs

No cell, or a selector that reads NULL, is no error: nothing matches and nothing is found.

## How it will be built

On the public api of nucell and nothing else: `Cell`, `Cells` and their walks. Never the store, or a module that isn't exported. nucell doesn't know it, so it comes as functions that take a cell, not as methods. If something can't be done well that way, the api of nucell is what has to get better.

## What was learned about speed

- **Reading the store costs, matching doesn't.** In 10,000 cells `.web` took 0.44 s in memory and 0.8 s in sqlite, whatever it found, and nearly all of it was reading the cells. Parsing is done once per text. So the thing to save is a read, not a comparison.
- **Read each cell once** per search, and only what a test asks for, however many parts look at it.
- **Remember what a long way passed.** `.board .web`, `.done ~ .web` and `:has(.late)` ask about all ancestors, all siblings before, or all that is inside. Done anew for each cell, that is quadratic in a long row or a deep tree. So each part remembers for every cell passed whether the way from there leads to a match. Then each cell is passed once per part, also when nothing is found.
- **Look for `:scope`.** It is the only thing that says how deep a match can be: `:scope > .web` reads one level, `.web` all of them.
- **Yield as it goes**, so the first one is found without reading the rest.

## The old code

On `main` at commit [`41f51116`](https://github.com/nustackdev/nucell/tree/41f5111697a42d7106efac70b9ab172b4aedef24), the last one that has it:

| | |
| --- | --- |
| `src/nucell/lang/selector.py` | the parser |
| `src/nucell/cell/find.py` | the search, which read the store itself |
| `tests/nucell/test_lang_selector.py`, `tests/nucell/test_select.py` | the tests |
| `tests/_lib/cell_model.py` | the same by definition, in plain Python, to test random selectors against |
| `tests/bench/` | what it cost |
