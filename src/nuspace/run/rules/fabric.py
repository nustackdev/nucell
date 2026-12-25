"""``Rules``: the fabric, and the ref that reads it."""

from __future__ import annotations

from collections.abc import Mapping

import nu
from nuspace.lang.selector import parse_selector


__all__ = ["Rules", "RulesRef"]


def _checked(selector: str, transform: nu.Transform) -> tuple[str, nu.Transform]:
    if parse_selector(selector).parts[0].direct:
        msg = f"selector {selector!r} starts with '>': a rule has no cell to start from"
        raise ValueError(msg)
    if not callable(transform):
        msg = f"the rule {selector!r} is of type {type(transform).__name__}, not a function"
        raise TypeError(msg)
    return selector, transform


class Rules(nu.Fabric):
    """The rules for every run in the body. Bound by :func:`rules`, and never changed.

    Args:
        given: Transforms by selector, the outermost first.
        around: The ones bound around these. They stay outside.
    """

    def __init__(self, given: Mapping[str, nu.Transform], around: Rules | None = None) -> None:
        if not isinstance(given, Mapping):
            msg = f"the rules are of type {type(given).__name__}, not a dict"
            raise TypeError(msg)
        own = tuple(_checked(*rule) for rule in given.items())
        #: All of them, the outermost first.
        self.pairs: tuple[tuple[str, nu.Transform], ...] = (around.pairs if around else ()) + own


class RulesRef(nu.FabricRef):
    """The bound :class:`Rules`. NULL when there are none."""

    fabric = Rules
