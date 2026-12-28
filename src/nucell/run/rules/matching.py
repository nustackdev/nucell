"""Which of the bound rules are for a cell."""

from __future__ import annotations

from typing import TYPE_CHECKING

import nu

from .fabric import Asked, Rules, RulesRef


if TYPE_CHECKING:
    from nu.engine import Program


__all__ = ["transforms_for"]


@nu.host
def _Asks(rules: Rules) -> Program:  # noqa: N802
    return rules.asks


@nu.host
def _Chosen(rules: Rules, answers: list[bool]) -> list[nu.Transform]:  # noqa: N802
    """The transforms of the rules that said yes. The first rule is the outermost, so it comes last."""
    said = zip(rules.pairs, answers, strict=True)
    return [transform for (_, transform), yes in said if yes][::-1]


def transforms_for(cell: nu.StrArg) -> nu.Nu:
    """The transforms of the bound rules that are for ``cell``, in the order to apply them."""
    # The functions are values here, so what they ask is a program only now. It runs right here.
    asked = nu.let(Asked, nu.MProgram(_Asks(RulesRef())).eval(), cell=cell)
    return nu.If(RulesRef().exists(), _Chosen(RulesRef(), asked), nu.Literal(factory=list))
