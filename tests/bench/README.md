# What the tree costs

These measure what reading and changing a tree costs, to see what is worth making faster, and whether it became so. They are not part of the tests. Only `test_bench.py` is: it checks that every case runs, and puts the tree back.

## Run

```bash
make bench                      # all, a minute and a half
make bench ONLY=select          # the cases with this in their name
.venv/bin/python -m tests.bench.run --only "new add" --storage sqlite --shape wide --size 1000
.venv/bin/python -m tests.bench.run --json after.json
.venv/bin/python -m tests.bench.run --compare before.json after.json
```

`make bench` writes `last.json` here. Git ignores the json files here: they are about one machine. To compare, keep one from before a change and run again after it.

`bench_parse.py` is apart: what it costs to parse a path or a selector.

## What is measured

The cases are a list in `cases.py`, the trees are in `tree.py`. Each case runs on eight trees: in memory and in sqlite, with about 1,000 and 10,000 cells, wide and deep.

- **wide**: 10 boards with 100 or 1,000 cells directly inside each
- **deep**: 10 boards, the cells in lines of 100, each inside the one before it

`many` cases start from all cells inside one board, 100 or 1,000. The card that steps start from is in the middle of a board: in a deep tree 52 levels down.

Running a term is measured on its own. What comes before it doesn't depend on the tree, and is measured once: **build** makes the term, **compile** makes a program of it, **check** holds that against the laws of nu. `nu.run` does compile, check and run each time.

A stream is read to its end, and how many cells it had is shown beside its time. A change is put back after each call, which isn't counted. Every number has the best and the median of 5 to 1,000 calls, or of 3 when a call takes over 0.1 s. Growing the whole tree is done once.

## How far to trust it

- The four kinds of tree run side by side, each in a process of its own. So compare only runs with the same options
- The clock of the machine goes up and down, here by a quarter within one run. Next to each number is the time of a plain Python loop at that moment, and `--compare` takes that out. The tables show plain times, so **don't read a difference of a quarter between two columns**
- Two runs of the same code differ by up to 10 percent for most cases after that, a few by more. Less than 15 percent says nothing

## The numbers

Of 2026-12-28, Python 3.12, i9-11900, with nothing else running. The best times. **Found** is how many cells there were in the trees of 10,000, wide / deep: a search that finds nothing is not the same as one that does.

Setting a name, a class or attributes also writes the index it is found by. That makes it take 1.3 to 2.1 times as long as before there were such indexes, and adding a cell 1.1 to 1.6 times. Reading and moving cost what they did.

| Case | before it runs | memory wide 1000 | memory wide 10000 | memory deep 10000 | sqlite wide 10000 | sqlite deep 10000 | found |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `new the whole tree` |  | 1.11 s | 14.7 s | 14.5 s | 19.0 s | 18.6 s |  |
| `read from_id` | 110 us | 21.5 us | 26.8 us | 26.4 us | 38.8 us | 38.3 us |  |
| `read from_path` | 375 us | 55.7 us | 72.5 us | 72.5 us | 95.1 us | 96.7 us |  |
| `read name` | 296 us | 40.1 us | 53.0 us | 51.6 us | 68.1 us | 67.5 us |  |
| `read path` | 341 us | 67.2 us | 86.9 us | 541 us | 114 us | 876 us |  |
| `step parent` | 277 us | 41.3 us | 50.8 us | 51.8 us | 67.2 us | 65.4 us |  |
| `step first_child` | 695 us | 75.5 us | 95.5 us | 96.4 us | 146 us | 135 us |  |
| `step last_child` | 690 us | 75.6 us | 95.6 us | 96.3 us | 142 us | 133 us |  |
| `step next` | 870 us | 98.9 us | 123 us | 116 us | 175 us | 156 us |  |
| `step previous` | 868 us | 98.2 us | 123 us | 119 us | 176 us | 163 us |  |
| `up top` | 645 us | 103 us | 127 us | 1.35 ms | 153 us | 1.51 ms |  |
| `up ancestors` | 676 us | 104 us | 130 us | 1.36 ms | 156 us | 1.54 ms | 2 / 52 |
| `up contains` | 1.05 ms | 116 us | 145 us | 1.61 ms | 169 us | 1.78 ms |  |
| `up is_before` | 2.98 ms | 309 us | 406 us | 1.64 ms | 460 us | 1.88 ms |  |
| `inside children` | 624 us | 160 us | 1.16 ms | 102 us | 2.84 ms | 156 us | 1 000 / 10 |
| `inside descendants` | 246 us | 21.4 ms | 281 ms | 267 ms | 524 ms | 492 ms | 10 022 / 10 022 |
| `inside descendants of part` | 245 us | 271 us | 339 us | 347 us | 591 us | 594 us | 10 / 10 |
| `beside siblings` | 1.07 ms | 536 us | 5.88 ms | 127 us | 7.50 ms | 166 us | 999 / 0 |
| `beside next_all` | 1.45 ms | 233 us | 1.32 ms | 191 us | 2.97 ms | 274 us | 999 / 9 |
| `beside previous_all` | 1.45 ms | 241 us | 1.39 ms | 194 us | 2.97 ms | 279 us | 999 / 9 |
| `many first` | 276 us | 68.6 us | 87.3 us | 83.5 us | 135 us | 129 us |  |
| `many count` | 245 us | 2.09 ms | 27.6 ms | 26.2 ms | 52.0 ms | 48.8 ms |  |
| `many filter selector` | 874 us | 4.71 ms | 60.3 ms | 58.3 ms | 95.9 ms | 92.5 ms | 100 / 100 |
| `many filter function` | 642 us | 7.09 ms | 90.0 ms | 89.7 ms | 131 ms | 124 ms | 100 / 100 |
| `many filter cells` | 1.52 ms | 4.39 ms | 55.3 ms | 36.9 ms | 92.9 ms | 60.9 ms | 1 000 / 10 |
| `many union` | 765 us | 8.20 ms | 104 ms | 102 ms | 170 ms | 158 ms | 2 000 / 2 000 |
| `many map name` | 597 us | 6.76 ms | 84.7 ms | 84.7 ms | 127 ms | 119 ms | 1 000 / 1 000 |
| `many map path` | 642 us | 9.41 ms | 118 ms | 602 ms | 175 ms | 944 ms | 1 000 / 1 000 |
| `many parent` | 860 us | 6.46 ms | 80.2 ms | 80.3 ms | 116 ms | 109 ms | 1 / 991 |
| `many next` | 1.82 ms | 12.1 ms | 153 ms | 146 ms | 227 ms | 196 ms | 999 / 9 |
| `many children` | 1.37 ms | 9.00 ms | 112 ms | 112 ms | 162 ms | 156 ms | 0 / 990 |
| `many closest` | 1.66 ms | 6.65 ms | 83.6 ms | 163 ms | 130 ms | 205 ms | 1 / 1 |
| `many select` | 2.05 ms | 4.32 ms | 54.3 ms | 47.2 ms | 85.3 ms | 81.4 ms | 0 / 90 |
| `select .web` | 600 us | 34.8 ms | 434 ms | 425 ms | 797 ms | 739 ms | 1 000 / 1 000 |
| `select [size=7]` | 595 us | 50.7 ms | 515 ms | 502 ms | 856 ms | 828 ms | 10 / 10 |
| `select .board .card .web` | 596 us | 44.2 ms | 457 ms | 476 ms | 798 ms | 827 ms | 0 / 900 |
| `select .web + .card` | 813 us | 54.6 ms | 564 ms | 955 ms | 978 ms | 1.65 s | 1 000 / 90 |
| `select .web ~ .web` | 606 us | 50.7 ms | 519 ms | 475 ms | 934 ms | 767 ms | 990 / 90 |
| `select .none ~ .card` | 608 us | 54.7 ms | 553 ms | 949 ms | 893 ms | 1.43 s | 0 / 0 |
| `select :not(.web)` | 598 us | 46.2 ms | 467 ms | 460 ms | 750 ms | 639 ms | 9 022 / 9 022 |
| `select :has(> .web)` | 603 us | 58.1 ms | 599 ms | 757 ms | 884 ms | 1.08 s | 10 / 910 |
| `select .web:has(.web)` | 599 us | 46.3 ms | 475 ms | 732 ms | 695 ms | 1.05 s | 0 / 900 |
| `select .web:has(none)` | 606 us | 45.6 ms | 471 ms | 702 ms | 696 ms | 1.00 s | 0 / 0 |
| `select :scope > .board` | 595 us | 353 us | 349 us | 318 us | 426 us | 380 us | 10 / 10 |
| `select in part *` | 603 us | 388 us | 385 us | 360 us | 556 us | 503 us | 10 / 10 |
| `select in part part > p5` | 602 us | 553 us | 546 us | 505 us | 748 us | 679 us | 1 / 1 |
| `select_one .web` | 652 us | 169 us | 169 us | 153 us | 218 us | 190 us |  |
| `matches .card` | 537 us | 89.8 us | 87.9 us | 80.3 us | 93.6 us | 83.2 us |  |
| `matches .board .card` | 533 us | 109 us | 107 us | 711 us | 115 us | 844 us |  |
| `matches :has(+ .card)` | 538 us | 330 us | 2.00 ms | 121 us | 4.06 ms | 141 us |  |
| `closest .board` | 540 us | 106 us | 107 us | 696 us | 112 us | 844 us |  |
| `new make` | 4.74 ms | 425 us | 435 us | 405 us | 523 us | 484 us |  |
| `new add` | 12.2 ms | 1.00 ms | 1.01 ms | 924 us | 1.17 ms | 1.04 ms |  |
| `new add with class and attributes` | 18.0 ms | 1.52 ms | 1.53 ms | 1.40 ms | 1.74 ms | 1.52 ms |  |
| `new add 100, one commit` | 13.7 ms | 97.7 ms | 97.0 ms | 90.5 ms | 108 ms | 97.4 ms |  |
| `new add 100, 100 commits` | 12.2 ms | 104 ms | 103 ms | 96.0 ms | 124 ms | 111 ms |  |
| `new clone` | 23.2 ms | 838 us | 845 us | 791 us | 978 us | 884 us |  |
| `new clone with 10 inside` | 23.2 ms | 13.2 ms | 13.2 ms | 12.1 ms | 14.0 ms | 12.9 ms |  |
| `place append leaf` | 13.6 ms | 944 us | 973 us | 869 us | 1.01 ms | 915 us |  |
| `place append board` | 13.4 ms | 939 us | 963 us | 830 us | 989 us | 902 us |  |
| `place reorder in 10` | 13.1 ms | 599 us | 594 us | 529 us | 660 us | 581 us |  |
| `place reorder in board` | 13.9 ms | 684 us | 727 us | 628 us | 759 us | 681 us |  |
| `place append 10` | 14.2 ms | 6.62 ms | 6.68 ms | 6.01 ms | 6.93 ms | 6.22 ms |  |
| `place detach leaf` | 3.59 ms | 355 us | 366 us | 341 us | 419 us | 369 us |  |
| `place detach board` | 3.60 ms | 356 us | 361 us | 333 us | 417 us | 363 us |  |
| `set name` | 7.22 ms | 464 us | 477 us | 438 us | 530 us | 465 us |  |
| `set attribute` | 2.81 ms | 224 us | 224 us | 212 us | 262 us | 224 us |  |
| `set attributes` | 4.31 ms | 354 us | 358 us | 341 us | 438 us | 394 us |  |
| `set add_class` | 4.65 ms | 274 us | 275 us | 259 us | 311 us | 262 us |  |
| `set add_class in board` | 4.81 ms | 24.8 ms | 246 ms | 223 ms | 269 ms | 241 ms |  |
