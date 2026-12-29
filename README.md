<div align="center">
  <img width="112" alt="nucell" src="https://nustack.dev/brand/logo-square-512@2x.png" />
  <h1>nucell</h1>
  <p>A reflective system of nu programs.</p>

  [![Python](https://img.shields.io/badge/python-%3E%3D%203.10-blue)](https://pypi.org/project/nucell/)
  [![PyPI](https://img.shields.io/pypi/v/nucell?color=yellow)](https://pypi.org/project/nucell/)
  [![Downloads](https://img.shields.io/pypi/dw/nucell?color=green)](https://pypi.org/project/nucell/)
  [![License](https://img.shields.io/badge/license-AGPL%20v3-orange.svg)](LICENSE.md)

  [![Discord](https://img.shields.io/badge/discord-join-5865F2?logo=discord&logoColor=white)](https://discord.gg/tCa8YE7XVr)
  [![X](https://img.shields.io/twitter/follow/nustackdev?style=social)](https://x.com/nustackdev)

  [About](#about) · [Example](#example) · [Community](#community)

</div>

nucell is a reflective system of [nu](https://github.com/nustackdev/nu) programs.

## About

nucell is made of one thing: the Cell. nu gives programs, and nucell adds one primitive on top: a Cell, one nu program as one piece of the system. nucell is closed on Cells: everything is a Cell.

All nucell provides is operations on that one primitive. Cells can be:

1. **inspected**: read, queried, selected
2. **manipulated**: created, edited, removed
3. **run**: a given Cell is evaluated

These operations are nu, the same tissue Cells are made of. So Cells both compose the system and edit it. This is what makes nucell reflective: it changes itself while it runs.

## Example

Two cells that run at the same time, and one hears the other:

```python
import nu
import nustd.kv as kv
from nucell.cell import Cell, add
from nucell.run import Here, run
from nucell.spec import Spec
from nucell.store import ROOT, Store, init_store

me = Cell.from_id(Here.cell)


# Two Specs: functions that give a program.


def speaker(text):
    return nu.Delay(0.5) >> me.set_attribute("says", text)


def listener(to):
    other = me / to
    heard = nu.WaitUntil(other.on_change(), other.attributes.fallback({}).contains("says"))
    return heard >> nu.print(me.name, "hears", other.name, "say:", other.attributes["says"])


SPECS = (Spec("speaker", "0.1.0", speaker), Spec("listener", "0.1.0", listener))


# Two cells that use them.

program = (
    init_store()
    >> add(
        ROOT, "alice", spec="hello.speaker", version="0.1.0", args='args = {"text": "hello world"}'
    )
    >> add(ROOT, "bob", spec="hello.listener", version="0.1.0", args='args = {"to": "../alice"}')
    >> nu.ParallelAsync(run(Cell.from_path("/alice")), run(Cell.from_path("/bob")))
)

if __name__ == "__main__":
    nu.run_in_loop(nu.With(kv.memory_navigator(tags=(Store,)), body=program))
```

```text
bob hears alice say: hello world
```

A package lists its Specs as an entry point, so a cell can name them from anywhere. For the [examples](examples) that is already done.

## What comes with it

[`nucell-std`](pkgs/nucell-std) is a package of its own, and you take from it what you need:

| | |
| --- | --- |
| `state`, `entity`, `blob` | what a cell keeps between runs |
| `pool`, `presets` | cells in processes of their own, chosen by class |
| `capture` | what a cell prints, kept by run |
| `orchestration` | keep cells running, stop them, restart them |
| `sys` | cells that run others: when asked, at a time, or on a change |

[`nucell-explorer`](pkgs/nucell-explorer) shows what is inside a store, in the browser: its cells, its runs, and what happens now.

## Community

[Discord](https://discord.gg/tCa8YE7XVr) · [X @nustackdev](https://x.com/nustackdev) · [Issues](https://github.com/nustackdev/nucell/issues)

## License

GNU Affero General Public License v3.0 or later. See [LICENSE.md](LICENSE.md).
