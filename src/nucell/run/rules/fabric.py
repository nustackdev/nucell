"""``Rules``: the fabric, and the ref that reads it."""

from __future__ import annotations

from functools import cached_property
from inspect import iscoroutinefunction
from typing import TYPE_CHECKING, TypeAlias

import nu
from nucell.cell import Cell


if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from nu.engine import Program


__all__ = ["Asked", "Rule", "Rules", "RulesRef"]


#: Which cells it is for, and what it does to their programs.
Rule: TypeAlias = "tuple[Callable[[Cell], nu.BoolArg], nu.Transform]"


def _checked(rule: object) -> Rule:
    if not (isinstance(rule, (tuple, list)) and len(rule) == 2):
        msg = f"a rule is a function and a transform, not {rule!r}"
        raise TypeError(msg)
    for what, part in zip(("function", "transform"), rule, strict=True):
        if not callable(part):
            msg = f"the {what} of a rule is of type {type(part).__name__}, it can't be called"
            raise TypeError(msg)
    if iscoroutinefunction(rule[0]):
        msg = "the function of a rule is async, and it can't wait"
        raise TypeError(msg)
    return tuple(rule)


class Asked(nu.Shape):
    """What the functions are asked about."""

    cell = nu.StrRef.slot()


class Rules(nu.Fabric):
    """The rules for every run in the body. Bound by :func:`rules`, and never changed.

    Args:
        given: A function and a transform each, the outermost first.
        around: The ones bound around these. They stay outside.
    """

    def __init__(self, given: Sequence[Rule], around: Rules | None = None) -> None:
        if not isinstance(given, (list, tuple)):
            msg = f"the rules are of type {type(given).__name__}, not a list"
            raise TypeError(msg)
        #: All of them, the outermost first.
        self.pairs: tuple[Rule, ...] = (around.pairs if around else ()) + tuple(
            map(_checked, given)
        )

    @cached_property
    def asks(self) -> Program:
        """A program that yields what each function says of ``Asked.cell``, in their order.

        Made when a run first needs it, and the same one for all runs under these rules.
        """
        cell = Cell(Asked.cell)
        # In an ``If``, as an answer may read NULL.
        answers = [nu.If(function(cell), True, False) for function, _ in self.pairs]
        return nu.validate(nu.compile(nu.List.of(*answers)))

    def __getstate__(self) -> dict[str, object]:
        """Only the rules go to another process. It makes its own ``asks``."""
        return {"pairs": self.pairs}


class RulesRef(nu.FabricRef):
    """The bound :class:`Rules`. NULL when there are none."""

    fabric = Rules
