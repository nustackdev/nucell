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

| Case | before it runs | memory wide 1000 | memory wide 10000 | memory deep 10000 | sqlite wide 10000 | sqlite deep 10000 | found |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `new the whole tree` |  | 829 ms | 10.7 s | 10.7 s | 14.1 s | 13.6 s |  |
| `read from_id` | 110 us | 21.0 us | 27.2 us | 26.6 us | 39.4 us | 37.6 us |  |
| `read from_path` | 300 us | 53.0 us | 66.3 us | 66.9 us | 92.8 us | 90.7 us |  |
| `read name` | 290 us | 40.7 us | 50.5 us | 52.8 us | 67.1 us | 66.2 us |  |
| `read path` | 303 us | 65.7 us | 81.2 us | 540 us | 114 us | 860 us |  |
| `step parent` | 356 us | 45.6 us | 57.2 us | 57.6 us | 75.0 us | 72.9 us |  |
| `step first_child` | 715 us | 75.4 us | 93.2 us | 94.7 us | 146 us | 136 us |  |
| `step last_child` | 711 us | 75.7 us | 93.3 us | 94.9 us | 144 us | 134 us |  |
| `step next` | 837 us | 93.9 us | 116 us | 113 us | 175 us | 153 us |  |
| `step previous` | 836 us | 94.7 us | 119 us | 118 us | 174 us | 160 us |  |
| `up top` | 637 us | 96.5 us | 122 us | 1.25 ms | 148 us | 1.45 ms |  |
| `up ancestors` | 665 us | 97.1 us | 122 us | 1.26 ms | 149 us | 1.45 ms | 2 / 52 |
| `up contains` | 1.05 ms | 111 us | 138 us | 1.52 ms | 172 us | 1.76 ms |  |
| `up is_before` | 3.01 ms | 294 us | 374 us | 1.51 ms | 466 us | 1.79 ms |  |
| `inside children` | 649 us | 160 us | 1.17 ms | 100 us | 2.80 ms | 152 us | 1 000 / 10 |
| `inside descendants` | 254 us | 21.5 ms | 282 ms | 258 ms | 508 ms | 470 ms | 10 022 / 10 022 |
| `inside descendants of part` | 252 us | 273 us | 346 us | 342 us | 595 us | 599 us | 10 / 10 |
| `beside siblings` | 1.04 ms | 537 us | 5.82 ms | 125 us | 7.56 ms | 165 us | 999 / 0 |
| `beside next_all` | 1.46 ms | 231 us | 1.27 ms | 186 us | 2.93 ms | 273 us | 999 / 9 |
| `beside previous_all` | 1.46 ms | 234 us | 1.33 ms | 191 us | 2.94 ms | 274 us | 999 / 9 |
| `many first` | 286 us | 67.7 us | 86.1 us | 84.1 us | 136 us | 125 us |  |
| `many count` | 253 us | 2.10 ms | 27.7 ms | 25.6 ms | 51.1 ms | 47.1 ms |  |
| `many filter selector` | 844 us | 4.69 ms | 60.1 ms | 57.2 ms | 93.7 ms | 89.4 ms | 100 / 100 |
| `many filter function` | 818 us | 7.01 ms | 88.9 ms | 88.4 ms | 127 ms | 124 ms | 100 / 100 |
| `many filter cells` | 1.99 ms | 4.55 ms | 55.2 ms | 36.7 ms | 92.3 ms | 57.0 ms | 1 000 / 10 |
| `many union` | 1.04 ms | 10.2 ms | 104 ms | 100 ms | 170 ms | 155 ms | 2 000 / 2 000 |
| `many map name` | 777 us | 8.31 ms | 83.9 ms | 83.5 ms | 125 ms | 118 ms | 1 000 / 1 000 |
| `many map path` | 778 us | 11.4 ms | 115 ms | 594 ms | 171 ms | 946 ms | 1 000 / 1 000 |
| `many parent` | 1.22 ms | 8.79 ms | 87.3 ms | 89.0 ms | 123 ms | 116 ms | 1 / 991 |
| `many next` | 1.88 ms | 14.5 ms | 149 ms | 143 ms | 221 ms | 190 ms | 999 / 9 |
| `many children` | 1.39 ms | 10.8 ms | 107 ms | 108 ms | 161 ms | 157 ms | 0 / 990 |
| `many closest` | 1.60 ms | 8.63 ms | 85.3 ms | 163 ms | 124 ms | 203 ms | 1 / 1 |
| `many select` | 2.04 ms | 5.53 ms | 55.4 ms | 47.5 ms | 83.5 ms | 81.3 ms | 0 / 90 |
| `select .web` | 552 us | 43.8 ms | 441 ms | 417 ms | 776 ms | 739 ms | 1 000 / 1 000 |
| `select [size=7]` | 550 us | 50.2 ms | 511 ms | 489 ms | 858 ms | 819 ms | 10 / 10 |
| `select .board .card .web` | 559 us | 44.0 ms | 454 ms | 470 ms | 787 ms | 808 ms | 0 / 900 |
| `select .web + .card` | 553 us | 53.0 ms | 552 ms | 950 ms | 965 ms | 1.65 s | 1 000 / 90 |
| `select .web ~ .web` | 548 us | 50.9 ms | 519 ms | 468 ms | 916 ms | 765 ms | 990 / 90 |
| `select .none ~ .card` | 547 us | 54.0 ms | 554 ms | 937 ms | 887 ms | 1.51 s | 0 / 0 |
| `select :not(.web)` | 555 us | 46.4 ms | 470 ms | 455 ms | 749 ms | 629 ms | 9 022 / 9 022 |
| `select :has(> .web)` | 546 us | 59.4 ms | 589 ms | 745 ms | 878 ms | 1.07 s | 10 / 910 |
| `select .web:has(.web)` | 549 us | 46.3 ms | 475 ms | 725 ms | 686 ms | 1.03 s | 0 / 900 |
| `select .web:has(none)` | 549 us | 46.1 ms | 475 ms | 688 ms | 690 ms | 990 ms | 0 / 0 |
| `select :scope > .board` | 544 us | 343 us | 339 us | 309 us | 415 us | 377 us | 10 / 10 |
| `select in part *` | 550 us | 391 us | 383 us | 354 us | 549 us | 497 us | 10 / 10 |
| `select in part part > p5` | 559 us | 550 us | 551 us | 516 us | 738 us | 669 us | 1 / 1 |
| `select_one .web` | 597 us | 170 us | 165 us | 152 us | 217 us | 186 us |  |
| `matches .card` | 491 us | 85.8 us | 84.9 us | 79.1 us | 91.0 us | 81.0 us |  |
| `matches .board .card` | 478 us | 107 us | 104 us | 687 us | 112 us | 833 us |  |
| `matches :has(+ .card)` | 478 us | 330 us | 1.95 ms | 116 us | 3.99 ms | 140 us |  |
| `closest .board` | 467 us | 104 us | 102 us | 693 us | 114 us | 847 us |  |
| `new make` | 4.46 ms | 418 us | 416 us | 388 us | 516 us | 453 us |  |
| `new add` | 10.9 ms | 899 us | 929 us | 842 us | 1.05 ms | 917 us |  |
| `new add with class and attributes` | 11.7 ms | 1.08 ms | 1.10 ms | 997 us | 1.24 ms | 1.08 ms |  |
| `new add 100, one commit` | 12.2 ms | 86.8 ms | 88.8 ms | 81.3 ms | 97.6 ms | 87.3 ms |  |
| `new add 100, 100 commits` | 11.0 ms | 96.2 ms | 94.3 ms | 88.7 ms | 113 ms | 101 ms |  |
| `new clone` | 16.3 ms | 767 us | 786 us | 709 us | 891 us | 809 us |  |
| `new clone with 10 inside` | 16.4 ms | 12.5 ms | 12.4 ms | 11.4 ms | 13.4 ms | 12.4 ms |  |
| `place append leaf` | 13.3 ms | 898 us | 956 us | 862 us | 1.00 ms | 873 us |  |
| `place append board` | 13.2 ms | 917 us | 954 us | 877 us | 969 us | 874 us |  |
| `place reorder in 10` | 13.0 ms | 573 us | 612 us | 562 us | 644 us | 566 us |  |
| `place reorder in board` | 13.9 ms | 673 us | 664 us | 643 us | 759 us | 652 us |  |
| `place append 10` | 13.7 ms | 6.49 ms | 6.43 ms | 6.01 ms | 6.91 ms | 6.09 ms |  |
| `place detach leaf` | 3.37 ms | 339 us | 350 us | 325 us | 395 us | 368 us |  |
| `place detach board` | 3.35 ms | 336 us | 350 us | 322 us | 406 us | 353 us |  |
| `set name` | 5.00 ms | 338 us | 334 us | 319 us | 375 us | 333 us |  |
| `set attribute` | 1.70 ms | 136 us | 135 us | 129 us | 164 us | 143 us |  |
| `set attributes` | 952 us | 184 us | 182 us | 167 us | 233 us | 213 us |  |
| `set add_class` | 2.50 ms | 180 us | 178 us | 168 us | 203 us | 182 us |  |
| `set add_class in board` | 2.64 ms | 14.1 ms | 141 ms | 129 ms | 175 ms | 145 ms |  |
