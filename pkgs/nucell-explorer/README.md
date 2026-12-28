# nucell-explorer

Look into the store of a [nucell](https://github.com/nustackdev/nucell) system in the browser: its cells, its runs, and what happens now. It only reads.

```bash
pip install nucell-explorer
python -m nucell_explorer system.db
```

To try it on a store full of cells and runs, some of them failed and some still going:

```bash
python -m nucell_explorer.demo
```

| View | What is there |
| --- | --- |
| Cells | the tree, opened level by level, and one cell: its class, attributes, Spec, args, runs and children |
| Runs | the newest first, by state, cell and Spec, and one run: its args, its error, what started it and what it started |
| Find | cells and runs by an id, a path, a name, a class, an attribute or a Spec |

Every view has an address, so links, back and reload work.

## What it can hear

Changes show as they happen, as far as the store tells:

- **Beside your system, in one process**, it hears what that process changes.
- **Over a store with Redis** it hears every process: `python -m nucell_explorer system.db --redis redis://localhost:6379`. Whoever writes has to use the `kv.sqlite_navigator_redis` of the same Redis.
- **Else it hears nothing**, and reads what is shown again every 5 seconds. "Look again" does it at once.

New runs never push others down: a button says how many came.

## In your own program

```python
import nu
import nustd.kv as kv
import nustd.ui as ui
from nucell.store import Store, init_store
from nucell_explorer import explorer

program = init_store() >> nu.ParallelAsync(ui.serve(explorer()), your_system)
app = nu.With(kv.sqlite_navigator("system.db", tags=(Store,)), body=program)
```

`explorer()` is the program of a tab, for the store that `Store` is bound to. There is no login, so mind who can reach the port.

## Which stores

- A sqlite store from the command line, any store in a program.
- Of the format this version of nucell writes. Another one is refused, and says which it has.
- A file that is no store, or no store of nucell, is refused too. Nothing is made in it.

## Big stores

It reads and draws a page at a time, so 100,000 cells or runs, or 10,000 cells in one, are no slower than a few. There are no totals, as counting reads everything. A list ends at 1,000 rows.

## License

GNU Affero General Public License v3.0 or later. See [LICENSE.md](LICENSE.md).
