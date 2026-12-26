# nucell-std

Batteries for [nucell](https://github.com/nustackdev/nucell), a reflective system of nu programs. You take from it what you need:

| | |
| --- | --- |
| `state`, `entity`, `blob` | what a cell keeps between runs |
| `pool`, `presets` | cells in processes of their own, chosen by class |
| `capture` | what a cell prints, kept by run |
| `orchestration` | keep cells running, stop them, restart them |
| `sys` | cells that run others: when asked, at a time, or on a change |

```bash
pip install "nucell-std[all]"
```

It is imported as `nucell_std`. There are [examples](https://github.com/nustackdev/nucell/tree/main/examples) for each of these.
