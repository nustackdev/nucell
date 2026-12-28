"""What parsing a path costs, the first time and from the cache.

Run: .venv/bin/python tests/bench/bench_parse.py
"""

from __future__ import annotations

from timeit import repeat

from nucell.lang.path import parse_path


PATHS = ["/", "/team/ideas", "../../team/ideas/2026/drafts/first"]
CALLS = 20_000


def ns(parse, text):
    """The best of five runs, in nanoseconds per call."""
    return min(repeat(lambda: parse(text), number=CALLS, repeat=5)) / CALLS * 1e9


def main():
    print(f"{'first':>9} {'cached':>9}")
    for text in PATHS:
        print(f"{ns(parse_path.__wrapped__, text):6.0f} ns {ns(parse_path, text):6.0f} ns  {text}")


if __name__ == "__main__":
    main()
